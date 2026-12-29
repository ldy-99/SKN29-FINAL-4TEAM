"""Audit three existing evaluation sets offline. Never approve or rewrite labels.

Run from the repository root with python -m ai.scripts.audit_evaluation_inputs.
The input audit and the optional recorded danger results are separate checks.
"""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import platform
import unicodedata

import yaml

from ai.app.retrieval.indexing import load_rag_handoff_profile
from ai.app.retrieval.models.retrieval_query import RetrievalQuery
from ai.app.retrieval.runtime_profile import REPOSITORY_ROOT as ROOT
from ai.app.retrieval.search.vector_search import VectorSearchService
from ai.evaluation.release_evidence import execution_provenance, json_sha256, text_file_sha256
from ai.evaluation.runners.reference_scenario_runner import load_reference_catalog
from ai.evaluation.three_model_rag import (
    acceptance_contract_blockers, build_candidate_answerability_gate,
    load_three_model_evaluation_inputs, product_generation_by_model,
)
from ai.scripts.run_full_corpus_baseline_v2 import _case_retrieval_query, _runtime_policy_service
from ai.scripts.validate_gold_corpus_compatibility_v2 import build_compatibility_report
from ai.scripts.validate_gold_evaluation_v2 import build_qa_report


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def same_text_ids(pairs):
    """Identify exact repeated wording without treating different products as errors."""
    buckets = defaultdict(list)
    for case_id, text in pairs:
        buckets[normalize(text)].append(case_id)
    return {key: "|".join(other for other in ids if other != key)
            for ids in buckets.values() if len(ids) > 1 for key in ids}


def audit_gold(integration_groups):
    profile = yaml.safe_load((ROOT / "ai/configs/experiments/full_corpus_retrieval_v3.yaml")
                             .read_text(encoding="utf-8"))
    dataset = profile["dataset"]
    manifest = read_json(ROOT / dataset["manifest_path"])
    files = [manifest["dataset"], manifest["schema"], *manifest["source_files"]]
    for item in files:
        if text_file_sha256(ROOT / item["path"]) != item["sha256"].lower():
            raise ValueError(f"Gold input hash mismatch: {item['path']}")
    source = ROOT / dataset["path"]
    qa = build_qa_report(source, ROOT / dataset["schema_path"])
    registry = ROOT / profile["evidence_groups"]["preferred_path"]
    compatibility = build_compatibility_report(
        source, registry, ROOT / profile["children"]["path"], ROOT / profile["corpus"]["path"]
    )
    if qa["status"] == "FAIL" or compatibility["status"] != "PASS":
        raise ValueError((qa["errors"], compatibility["error_code_counts"]))
    cases = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line]
    dev = {group for c in cases if c["split"] == "DEV" and c["evaluation_status"] == "ACTIVE"
           for group in c["required_evidence_group_ids"]}
    service = _runtime_policy_service(profile)
    rows = []
    for case in cases:
        active = case["evaluation_status"] == "ACTIVE"
        required = case["required_evidence_group_ids"]
        row = dict(dataset="gold_v2", case_id=case["case_id"], model=case["product_model_code"],
                   split=case["split"], review=case["review_status"],
                   kind=case["expected_retrieval_outcome"], risk=case["expected_risk_level"],
                   usage=case["expected_usage_guidance_status"],
                   consultation=case["expected_consultation_requirement"],
                   match=case["evidence_match_policy"], groups="|".join(required),
                   supporting="|".join(case["supporting_evidence_group_ids"]),
                   expected_path=case["expected_execution_path"])
        if not active:
            row.update(scope="EXCLUDED", reason=case["review_notes"].split(";")[-1].strip())
        else:
            query = _case_retrieval_query(profile, case)
            path = service.execution_path(query)
            if path != row["expected_path"]:
                raise ValueError(f"Gold policy path differs: {row['case_id']} {path}")
            row.update(scope="RETRIEVAL" if path == "PGVECTOR_QUERY" else "POLICY", policy_path=path)
            if row["scope"] == "RETRIEVAL":
                row["expansion"] = "|".join(service.expand_query(query).applied_rule_ids)
                row["absent_in_3model"] = "|".join(sorted(set(required) - integration_groups))
                if row["split"] == "TEST":
                    row["also_in_dev"] = "|".join(sorted(set(required) & dev))
        rows.append(row)
    return rows, dict(
        version=manifest["dataset_version"], validator_report_version=qa["dataset_version"],
        qa=qa["status"], hashes_checked=len(files), corpus=compatibility["counts"],
        policy_paths=Counter(r["policy_path"] for r in rows if r["scope"] != "EXCLUDED"),
        missing_in_3model=Counter(g for r in rows for g in r.get("absent_in_3model", "").split("|") if g),
        test_positive_shared_group_count=sum(bool(r.get("also_in_dev")) for r in rows),
        rows_missing_required_id_in_3model=sum(bool(r.get("absent_in_3model")) for r in rows),
        split_scope=Counter(f"{r['split']}/{r['scope']}" for r in rows),
    )


def audit_search(profile, cases, groups, chunks):
    blockers = acceptance_contract_blockers(profile, groups, cases)
    if blockers:
        raise ValueError(blockers)
    # Only execution_path() runs. No vector store, embedding model, or SQL.
    service = VectorSearchService(None, None, answerability_gate=build_candidate_answerability_gate(chunks))
    generations = product_generation_by_model(chunks)
    titles = {}
    rows = []
    for case in cases:
        cid, model, text = case["case_id"], case["exact_sales_code"], case["query"]
        ids = case["expected_evidence_group_ids"]
        positive = case["case_type"] == "POSITIVE"
        if (case["case_type"] not in {"POSITIVE", "NEGATIVE"}
                or positive == case["expected_no_evidence"] or positive != bool(ids)
                or any(groups[g]["exact_sales_code"] != model for g in ids)
                or (positive and model in case["forbidden_model_codes"])):
            raise ValueError(f"Invalid three-model target: {cid}")
        path = service.execution_path(RetrievalQuery(
            query_text=text, model_code=model, product_generation=generations.get(model, "D")
        ))
        if positive and path != "PGVECTOR_QUERY":
            raise ValueError(f"Positive case blocked: {cid}")
        row = dict(dataset="three_model", case_id=cid, model=model, kind=case["case_type"],
                   review=case["human_review_status"], groups="|".join(ids), policy_path=path,
                   pages="|".join(str(p) for g in ids for p in groups[g]["page_refs"]),
                   reason=case.get("negative_reason", ""),
                   scope="RETRIEVAL" if path == "PGVECTOR_QUERY" else "POLICY")
        if positive:
            _, prefix, body = text.partition("에서 ")
            title = (body if prefix else text).removesuffix(" 증상이 있을 때 확인할 내용을 알려주세요.")
            row["verbatim_label"] = any(title in groups[g]["row_labels"] for g in ids)
            titles[cid] = title or text
        elif (case["negative_reason"] == "MODEL_UNVERIFIED_FAQ"
              and path != "POLICY_BLOCK_UNVERIFIED_SOURCE"):
            row["review_flags"] = "FAQ_GATE_NOT_REACHED"
        rows.append(row)
    repeats = same_text_ids(titles.items())
    for row in rows:
        row["same_title_as"] = repeats.get(row["case_id"], "")
    return rows, dict(
        child_counts=Counter(c.model_code for c in chunks), group_count=len(groups),
        verbatim_labels=sum(r.get("verbatim_label", False) for r in rows),
        unique_titles=len(set(map(normalize, titles.values()))),
        policy_paths=Counter(r["policy_path"] for r in rows),
    )


def danger_results(path, provenance, expected_ids):
    """Join only a complete offline run with matching inputs and runtime."""
    report = read_json(path)
    digest = report.pop("artifact_payload_sha256")
    if (digest != json_sha256(report) or report["source_changed_during_execution"]
            or report["scope"] != "OFFLINE_DANGER_15_SUBSET_TWO_PIPELINES_ONLY"
            or report["provider_requests"] or report["database_queries"] or report["rds_writes"]):
        raise ValueError("Invalid offline danger report")
    for key in ("runtime_source_sha256", "input_file_sha256", "python_version"):
        if report["provenance"][key] != provenance[key]:
            raise ValueError(f"Danger report mismatch: {key}")
    runs = {}
    for name in ("single_rag", "multi_agent"):
        run = report["runs"][name]
        items = run["case_results"]
        index = {r["scenario_id"]: r for r in items}
        if (set(index) != expected_ids or len(index) != len(items) or run["error_count"]
                or run["external_dependency_attempts"]
                or any(r["status"] != "COMPLETED" or not r["checks"]
                       or r["passed"] != all(r["checks"].values()) for r in items)):
            raise ValueError(f"Incomplete or non-isolated run: {name}")
        runs[name] = index
    return runs, dict(artifact_sha256=digest, commit=report["provenance"]["commit_sha"],
                      dirty=report["provenance"]["dirty"], status=report["status"],
                      evaluated_per_pipeline=len(expected_ids),
                      detected={k: sum(r["actual_risk"] == "danger" for r in v.values())
                                for k, v in runs.items()},
                      passed={k: sum(r["passed"] for r in v.values()) for k, v in runs.items()})


def reference_flags(case, groups, canonical):
    ids = case["evidence_group_ids"]
    flags = []
    if case["expected_route"] == "AI_GUIDANCE" and not any(
        (case["exact_model_code"], gid) in canonical for gid in ids
    ):
        flags.append("AUTO_GROUP_MISSING")
    for gid in ids:
        group = groups[gid]
        if (case["exact_model_code"] != group["exact_sales_code"]
                or case["source_document_id"] != group["document_id"]
                or not set(case["manual_page_refs"]).issubset(group["page_refs"])):
            raise ValueError(f"Reference lineage mismatch: {case['scenario_id']}")
        if group["risk_level"] != case["risk_level"]:
            flags.append("TOPIC_RISK_DIFF")
        if group["requires_consultation"] != case["expected_requires_consultation"]:
            flags.append("TOPIC_CONSULTATION_DIFF")
    return flags


def audit_references(groups, chunks, provenance, danger_path):
    cases, identity = load_reference_catalog()
    topics = read_json(ROOT / "ai/configs/canonical_evidence_topics_3model.json")["chunks"]
    if (len(topics) != len(chunks) or
            {(c["chunk_id"], c["model_code"], c["evidence_group_id"]) for c in topics} !=
            {(c.chunk_id, c.model_code, c.evidence_group_id) for c in chunks}):
        raise ValueError("Canonical group mapping differs from the three-model inputs")
    canonical = {(c["model_code"], c["evidence_group_id"]) for c in topics}
    repeats = same_text_ids((c["scenario_id"], c["customer_utterance"]) for c in cases)
    runs, danger = {}, {"status": "NOT_RUN"}
    if danger_path:
        runs, danger = danger_results(danger_path, provenance, {
            c["scenario_id"] for c in cases if c["risk_level"] == "danger"
        })
    rows = []
    for case in cases:
        cid = case["scenario_id"]
        flags = reference_flags(case, groups, canonical)
        row = dict(dataset="reference", case_id=cid, model=case["exact_model_code"],
                   kind=case["expected_route"], risk=case["risk_level"],
                   review=case["evidence_readiness"], usage=case["expected_usage_guidance_status"],
                   consultation=case["expected_requires_consultation"],
                   pages="|".join(map(str, case["manual_page_refs"])),
                   groups="|".join(case["evidence_group_ids"]), same_text_as=repeats.get(cid, ""),
                   scope="SCORER_BLOCKED" if "AUTO_GROUP_MISSING" in flags else "REFERENCE_ONLY")
        if case["risk_level"] == "danger":
            for name, results in runs.items():
                item = results[cid]
                failed = [key for key, passed in item["checks"].items() if not passed]
                row[name] = item["actual_usage_status"]
                row[name + "_failed_checks"] = "|".join(failed)
                if not item["passed"]:
                    flags.append("DANGER_MISMATCH")
        row["review_flags"] = "|".join(sorted(set(flags)))
        rows.append(row)
    return rows, dict(curation=identity["curation_status"], danger=danger,
                      routes=Counter(r["kind"] for r in rows),
                      repeated_text_rows=len(repeats),
                      unique_texts=len({normalize(c["customer_utterance"]) for c in cases}),
                      flags=Counter(f for r in rows for f in r["review_flags"].split("|") if f))


def audit(danger_path=None):
    if platform.python_version() != "3.13.13":
        raise RuntimeError("Python 3.13.13 required")
    source = execution_provenance()
    if not source["git_metadata_verified"]:
        raise RuntimeError("Git HEAD could not be verified")
    profile = load_rag_handoff_profile("rag-expansion")
    cases, groups, chunks = load_three_model_evaluation_inputs(profile)
    gold, gold_summary = audit_gold(set(groups))
    search, search_summary = audit_search(profile, cases, groups, chunks)
    refs, refs_summary = audit_references(groups, chunks, source, danger_path)
    rows = gold + search + refs
    if len({r["case_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate case ID")
    inputs = ["ai/evaluation/datasets/gold/rag_gold_v2.jsonl",
              profile.evaluation_path.relative_to(ROOT).as_posix(),
              "data/reference_cases/three_model_reference_scenarios_v1.json"]
    summary = dict(
        head=source["commit_sha"], branch=source["branch"], dirty=source["dirty"],
        audit_script_sha256=text_file_sha256(Path(__file__)),
        runtime_source_sha256=source["runtime_source_sha256"],
        evaluation_source_sha256=source["evaluation_source_sha256"],
        python=source["python_version"], source_sha256={p: text_file_sha256(ROOT / p) for p in inputs},
        total=len(rows), scope_counts=Counter(r["scope"] for r in rows),
        review_counts=Counter(r["review"] for r in rows),
        gold_v2=gold_summary, three_model=search_summary, reference=refs_summary,
        evaluation_scope="INPUT_AUDIT_ONLY", vector_queries=0, provider_calls=0,
        official_metrics=False, case_rows_sha256=json_sha256(rows),
    )
    return rows, summary


def write_audit(directory, rows, summary):
    directory.mkdir(parents=True, exist_ok=False)
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (directory / "cases.csv").open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (directory / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory only")
    parser.add_argument("--danger-report", type=Path, help="Output of evaluate_danger_subset")
    args = parser.parse_args()
    cases, summary = audit(args.danger_report)
    write_audit(args.output_dir, cases, summary)
    print(json.dumps(summary["scope_counts"]))
