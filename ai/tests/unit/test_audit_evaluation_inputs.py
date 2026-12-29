"""Offline audit must separate eligibility, policy coverage and recorded outcomes."""
import csv
import json

import pytest

from ai.evaluation.release_evidence import json_sha256
from ai.scripts.audit_evaluation_inputs import (
    audit, danger_results, reference_flags, same_text_ids, write_audit,
)


def test_auto_requires_a_same_model_target_but_danger_can_be_page_only():
    case = {"exact_model_code": "A", "evidence_group_ids": [], "expected_route": "AI_GUIDANCE"}
    assert reference_flags(case, {}, set()) == ["AUTO_GROUP_MISSING"]
    case["expected_route"] = "EMERGENCY_ESCALATION"
    assert reference_flags(case, {}, set()) == []


def test_topic_metadata_is_not_a_scenario_oracle():
    case = dict(scenario_id="a", exact_model_code="A", source_document_id="manual",
                manual_page_refs=[1], expected_route="AI_GUIDANCE", evidence_group_ids=["g"],
                expected_requires_consultation=False, risk_level="general")
    group = dict(exact_sales_code="A", document_id="manual", page_refs=[1, 2],
                 requires_consultation=True, risk_level="caution")
    flags = reference_flags(case, {"g": group}, {("A", "g")})
    assert flags == ["TOPIC_RISK_DIFF", "TOPIC_CONSULTATION_DIFF"]
    assert "AUTO_GROUP_MISSING" in reference_flags(case, {"g": group}, {("B", "g")})
    with pytest.raises(ValueError, match="lineage"):
        reference_flags(case, {"g": {**group, "exact_sales_code": "B"}}, {("B", "g")})


def test_repeated_text_is_linked_without_collapsing_product_cases():
    assert same_text_ids([("a", "냉수  잠금"), ("b", "냉수 잠금"), ("c", "냉수")]) == {
        "a": "b", "b": "a",
    }


def test_incomplete_or_changed_danger_report_is_rejected(tmp_path):
    path = tmp_path / "danger.json"
    source = dict(runtime_source_sha256="runtime", input_file_sha256={}, python_version="3.13.13")
    run = dict(case_results=[], error_count=0, external_dependency_attempts={})
    report = dict(scope="OFFLINE_DANGER_15_SUBSET_TWO_PIPELINES_ONLY",
                  provenance=source, source_changed_during_execution=False,
                  provider_requests=0, database_queries=0, rds_writes=0,
                  runs={"single_rag": run, "multi_agent": run})
    path.write_text(json.dumps(dict(report, artifact_payload_sha256=json_sha256(report))),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="Incomplete"):
        danger_results(path, source, {"missing"})
    with pytest.raises(ValueError, match="mismatch"):
        danger_results(path, dict(source, runtime_source_sha256="changed"), {"missing"})


def test_offline_inventory_preserves_exclusions_and_does_not_claim_quality(tmp_path):
    rows, summary = audit()
    assert len(rows) == len({r["case_id"] for r in rows}) == 155
    assert summary["official_metrics"] is False
    assert summary["provider_calls"] == summary["vector_queries"] == 0
    assert summary["reference"]["danger"] == {"status": "NOT_RUN"}
    assert all("query" not in r and "customer_utterance" not in r for r in rows)
    assert all("policy_path" not in r for r in rows if r["scope"] == "EXCLUDED")
    assert sum(r["scope"] == "EXCLUDED" for r in rows) == 5
    assert all(r["policy_path"].startswith("POLICY_BLOCK") for r in rows if r["scope"] == "POLICY")
    folder = tmp_path / "audit"
    write_audit(folder, rows, summary)
    with (folder / "cases.csv").open(encoding="utf-8-sig", newline="") as file:
        assert [r["case_id"] for r in csv.DictReader(file)] == [r["case_id"] for r in rows]
    with pytest.raises(FileExistsError):
        write_audit(folder, rows, summary)
