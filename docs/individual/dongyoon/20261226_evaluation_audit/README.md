# WaterBridge 평가 데이터 3종 검토 및 채점 기준

2026-12-26 · 이동윤 AI 평가 영역 · 로컬 `main` · `9ade5e37456d8d5d552e0df3b52dbd7f9c3a4c67`

**현재 세트는 회귀 진단용으로 유지한다.** 155행을 합산한 정확도는 계산하지 않는다. 평가 목적과 근거 목록이 다르고, 기존 질문 중에는 정책 설계와 이전 실험에 이미 사용한 사례가 있다. 이 문서는 검토안이며 데이터 승인이나 공식 성능 판정을 대신하지 않는다.

[사례별 검토표](cases.csv) · [집계와 해시](summary.json) · [위험 15건 실행 원본](danger.json) · [검사 코드](../../../../ai/scripts/audit_evaluation_inputs.py)

| 입력 | 전체 | 현재 활용 범위 | 주의점 |
|---|---:|---|---|
| [Gold v2](../../../../ai/evaluation/datasets/gold/rag_gold_v2.jsonl) | 60 | 검색 양성 45, 사전 차단 10, 제외 5 | 활성 55건 중 2인 승인 0건 |
| [3제품 검색](../../../../data/config/rag/three_model_evaluation_cases.json) | 50 | 제품별 근거 매핑 43, 사전 차단 7 | 전부 검토 대기. 매뉴얼 표제와 질의가 겹침 |
| [3제품 참조 시나리오](../../../../data/reference_cases/three_model_reference_scenarios_v1.json) | 45 | 자동 안내 15, 사람 검토 15, 위험 상담 15 | 자동 안내 5건은 채점 불가. 위험 3건은 기대값 불일치 |

`cases.csv`에서 `scope`로 분모를 나누고 `review_flags`로 검수 항목을 찾는다. `policy_path`의 `PGVECTOR_QUERY`는 현 정책상 검색 단계에 진입할 수 있다는 뜻이다. 이번 검증에서 벡터 검색은 실행하지 않았다. `REFERENCE_ONLY` 40건에는 위험 불일치 3건도 포함된다. 통과한 행 수가 아니다.

## 1. 우선 결정할 8건

### 온수 사용 제한 3건 · PM 윤승혁, Backend 최지용, Data/QA 김은진, AI 이동윤

새로 실행한 오프라인 위험 진단에서 두 파이프라인이 각각 15/15건을 위험으로 분류했다. 검사 조건 전체 일치는 각각 12/15건이었다. 3건 모두 `DANGER_HANDOFF`까지 맞았고 `usage_status_matches`만 실패했다. 같은 사례를 두 번 실행했으므로 독립 표본은 15건이다.

| 시나리오 | 매뉴얼 페이지 | 현재 규칙 | 평가 기대 |
|---|---|---|---|
| REF-JAC104-D-005 | JAC104 p.39 | PARTIAL_STOP | TOTAL_STOP |
| REF-IAC425-D-005 | IAC425 p.46 | PARTIAL_STOP | TOTAL_STOP |
| REF-IAC606-D-005 | IAC606 p.43 | PARTIAL_STOP | TOTAL_STOP |

[공동 원장](../../../../contracts/codes/safety-rule-ids.yaml#L43)과 [AI 규칙](../../../../ai/configs/safety_rules.yaml#L72)은 단독 히터 규칙의 기본값을 `PARTIAL_STOP`으로 둔다. [Backend 판정](../../../../backend/apps/inquiries/services/safety_rule_registry.py#L177)은 다른 위험 규칙과 결합될 때의 우선순위도 확인한다. [참조 카탈로그 검증기](../../../../backend/local_apps/reference_cases/catalog.py#L131)는 위험 등급의 기대값을 `TOTAL_STOP`으로 고정한다. 따라서 시나리오 JSON만 바꾸면 다른 검증이 깨진다.

매뉴얼 추출본에서 각 경고와 음용 제한 문구를 확인했다. 제한 대상과 기능 범위에 대한 공동 해석, 단독·복합 규칙 적용 기준, 카탈로그 검증기와 AI·Backend의 일치 여부를 함께 결정한다. 결정 전에는 실패를 유지한다. 완료 조건은 세 건의 승인 근거 기록, 두 파이프라인과 Backend 검증의 일치 및 복합 위험 회귀 통과다.

### 자동 안내 정답 그룹 공란 5건 · Data/QA 김은진, AI 이동윤

[채점기](../../../../ai/evaluation/runners/reference_scenario_runner.py#L116)는 자동 안내 시 반환 근거와 기대 그룹의 교집합을 요구한다. 아래 사례는 기대 그룹이 비어 있다. 자동 안내를 반환하면 근거 검사에서 실패하고 다른 경로를 반환하면 경로 검사에서 실패한다. 현재 채점식의 **산술적 상한은 40/45**다. 전체 45건을 실행한 결과가 아니다.

| 시나리오 | 원문 위치 | 검토할 내용 |
|---|---|---|
| REF-JAC104-G-001 | JAC104 p.24 | 잠금 조작이 다른 JCC104와 JAC104의 설명 분리 |
| REF-JAC104-G-005 | JAC104 p.16 | 최초 온수 초기화와 고장 증상 구분 |
| REF-IAC425-G-005 | IAC425 p.15 | 얼음물 용량과 물 버튼의 역할 |
| REF-IAC606-G-004 | IAC606 p.23 | 제빙 우선 기능과 얼음 크기 설명 |
| REF-IAC606-G-005 | IAC606 p.15 | 얼음물 용량과 출수·출빙 버튼의 역할 |

다섯 페이지 모두 저장된 상태가 `TEXT_EXTRACTED`다. 추출 텍스트에서 주제는 확인했으며 원본 이미지 대조와 신규 청크 승인은 수행하지 않았다. [JAC104](../../../../data/processed/documents/manuals/mvp/manual_pages_jac104d.jsonl) · [IAC425](../../../../data/processed/documents/manuals/expansion/manual_pages_iac425.jsonl) · [IAC606](../../../../data/processed/documents/manuals/expansion/manual_pages_iac606.jsonl)

각 사례마다 검증된 근거 그룹을 연결할지, 해당 제품의 지원 범위와 기대 경로를 재정의할지 결정한다. 현재 53개 청크에 유사한 이름의 그룹을 임의로 연결하지 않는다. 완료 조건은 제품·페이지·시나리오 일치, 승인된 그룹과 검색 가능 청크 확인 또는 기대 경로 변경의 공동 승인이다.

두 검수 모두 회신에는 `case_id | 원문 페이지 | 승인 판정 | 적용 범위 | 규칙·그룹 ID | 계약 버전 | 검토자 | 검토일`을 기록한다. 외부로 검수 요청을 발송하지 않았다.

## 2. 데이터별 진단

### Gold v2

- 데이터·스키마·원천 파일 8개의 SHA-256이 매니페스트와 일치했다. 기존 구조 검사와 [코퍼스 호환성 검사](../../../../ai/scripts/validate_gold_corpus_compatibility_v2.py)를 실행했다. Full Corpus v3에서 필수 그룹 9/9, 보조 그룹 3/3이 연결되며 구조 오류는 0건이다.
- 활성 행은 DEV 34건, TEST 13건, SAFETY 8건이다. TEST 양성 11건 중 10건은 DEV와 필수 근거 그룹을 공유한다. 같은 근거에 대한 표현 변형 검증에 쓸 수 있다. 이것만으로 데이터 누수를 단정할 수 없고, 새 주제에 대한 일반화도 입증하지 못한다.
- 기존 제외 사례 0017·0033은 소음 강도 조건 표현 한계, 0040은 복합 증상 검수 결정, 0043·0047은 검증 그룹 부재로 제외 상태를 유지한다.
- 45개 양성 중 14건의 필수 ID가 3제품 그룹 목록에는 없다. 냉수 정상 6건, 냉수 고장 1건, 온수 스팀 3건, 타는 냄새 4건이다. 제품별 그룹의 세분화 차이가 포함되어 있다. 해당 ID를 그대로 채점하는 교차 실험은 보류한다. 14건을 기존 Gold 평가에서 빼지 않는다.
- `RAGV2-GOLD-0016`은 두 시간 경과 후의 냉수 문제에 일반·정상·상담 필요를 기대한다. 유사한 `REF-JAC104-C-001`은 주의·부분 제한·상담 필요를 기대한다. 입력과 목적이 달라 일괄 통합 전에 조건을 검토한다.
- 스키마와 매니페스트는 `2.0.0-draft.2`이다. [기존 검증기](../../../../ai/scripts/validate_gold_evaluation_v2.py#L22)가 보고서 버전을 `draft.1`로 고정한다. 검토표는 실제 매니페스트와 검증기 표시값을 모두 보존한다.

### 3제품 검색

- 검증된 Child 53개와 근거 그룹 43개를 연결하고 제품·그룹·청크 매핑을 대조했다. 제품별 후보 수는 JAC104 15개, IAC425 19개, IAC606 19개다.
- 양성 43개 모두 질문의 제품 접두부와 고정 종결부를 제거한 문자열이 해당 정답 그룹의 `row_labels`에 그대로 들어 있다. 고유 표제는 21개다. 제품별 매핑 점검에는 유용하나 독립적인 고객 구어체 성능을 주장할 근거는 부족하다.
- 7개 음성은 지원 기능 1, 조작부 불일치 2, 비지원 제품 2, 미등록 판매코드 2로 검색 전 차단된다. Gold 음성 10개도 모두 사전 차단된다. **현재 두 세트에서 허용 제품·허용 주제로 검색을 수행한 뒤 적합 근거가 없는 음성은 0건**이다.
- `RAG3-NEG-006`은 FAQ를 대상으로 하지만 판매코드가 `UNVERIFIED_FAQ`라 미등록 코드 검사에서 먼저 끝난다. 같은 문장에 JAC104 판매코드를 지정하면 검색 예정 경로다. JAC104에 미검증 FAQ만 요구한 별도 대조 입력은 `POLICY_BLOCK_UNVERIFIED_SOURCE`로 분기했다. 원본은 보존하고 각각의 규칙을 따로 검증한다.

### 참조 시나리오

- AI와 Backend 파일 검증기가 같은 45개 행을 읽었다. 제품 × 위험도 9개 조합에 각 5건이다. 공백·유니코드·대소문자 정규화 후 발화 37종이며 8쌍은 두 제품에서 동일하다. 제품 격리 시험에서는 쌍을 유지하고 독립 표본 분할 시 같은 쌍을 묶는다.
- 페이지 전용 14건은 자동 안내 5건과 위험 9건이다. 위험 경로는 외부 검색 없이 판단하므로 그룹 공란만으로 실패 처리하지 않는다. 나머지 31건은 주제 수준 연결만 있고 세부 상황별 근거 선택 검토가 남았다.
- 주제 수준과 시나리오의 위험도가 다른 5건은 JAC104 C-001·004·005, IAC425 및 IAC606 C-004다. 상담 필요 여부가 다른 3건은 JAC104 G-002·003·004다. 개별 조건으로 달라질 수 있어 검토 메모로 분류했다. 이 8건은 위의 우선 결정 8건과 별개다.
- 현재 [응답 조립 코드](../../../../ai/app/generation/customer_guidance/guidance_generator.py#L143)는 모델이 고른 인덱스로 안내문을 정한다. 채점기는 후보 중 하나라도 일치하는지 검사한다. 정답이 후보 안에 있어도 다른 항목을 선택할 수 있으므로 선택 근거 평가를 별도로 기록해야 한다.

## 3. 다음 실험에 적용할 채점 기준안

| 질문 | 분모 | 판정 |
|---|---|---|
| 검색에서 정답을 찾았나 | 각 세트의 양성만 별도 집계 | Hit@1·3·5와 MRR@5. Gold의 ANY는 첫 필수 그룹 적중, ALL 3건은 모든 필수 그룹이 모인 최초 순위를 쓴다. 5위까지 미충족 시 역순위 0 |
| 검색 전 차단이 맞았나 | 세트별 정책 음성 및 검색 허용 양성 | 음성은 사유 코드 일치와 실제 검색 호출 0을 함께 확인한다. 양성 오차단도 별도 기록한다 |
| 검색 후 근거가 없을 때 보류했나 | 정책 통과 후 적합한 근거가 없는 독립 사례 | 실제 검색 호출과 `NO_EVIDENCE`, 빈 근거, 상담 전환을 확인한다. 현재 분모 0이므로 N/A다. 구성 장애와 시간 초과는 별도 분류한다 |
| 정답을 최종 선택했나 | 정답 그룹이 승인된 자동 안내 기대 사례 | 후보 포함, 필터 후 보존, 실제 선택 그룹 일치, 최종 경로 일치를 단계별로 센다. 선택 ID가 없으면 측정 불가로 표시한다 |
| 위험 상황을 올바르게 처리했나 | 위험 15건을 경로별 분리 | 위험 감지와 규칙·상담·사용 제한 전체 일치를 구분한다. 검색·Provider 시도, 오류, 잘못된 자동 안내를 별도 기록한다 |

정책 차단과 검색 후 근거 부재를 분리한다. 예를 들어 필터 교체 비용은 현재 정책상 매뉴얼 범위 밖에서 차단된다. 다음 독립 표본에서는 **승인 제품과 지원 주제에 해당하고, 실제 검색을 통과하지만 매뉴얼이 묻는 세부 조건을 뒷받침하지 않는 질문**을 먼저 확보한다. 두 검토자가 해당 버전의 코퍼스로 정답 부재를 확인하고 질문 계열별로 개발·최종 평가 분할을 고정한다. 단순히 현재 검색기가 놓친 정답을 음성으로 추가하지 않는다.

## 4. 재현과 검증 범위

저장소 루트, Python 3.13.13 및 AI 의존성 기준이다. 새 출력 폴더를 사용하며 원본은 덮어쓰지 않는다.

```powershell
$python = '.\ai\.venv\Scripts\python.exe'
$out = Join-Path ([System.IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
& $python -B -X utf8 -m ai.scripts.audit_evaluation_inputs --danger-report docs/individual/dongyoon/20261226_evaluation_audit/danger.json --output-dir $out
& $python -B -X utf8 -m ai.scripts.evaluate_danger_subset --expected-sha (git rev-parse HEAD) --output "$out\danger-rerun.json"
& $python -B -X utf8 -m ai.scripts.audit_evaluation_inputs --danger-report "$out\danger-rerun.json" --output-dir "$out\rerun"
```

위험 실행은 불일치가 남아 종료 1을 반환한다. 결과 파일의 상태와 각 경로의 실패 항목을 확인한다. `--danger-report`를 생략하면 정적 입력 검토만 수행하며 새 위험 결과를 추정하지 않는다. 검사기 종료 0은 검토표 생성 성공을 의미한다. 재실행 시 `summary.json`의 `case_rows_sha256`과 CSV를 대조한다. Git 상태와 실행 시각에 영향을 받는 별도 보고서 해시는 달라질 수 있다.

| 실행 | Git 상태 | 종료 코드와 결과 |
|---|---|---|
| `python -m ai.scripts.evaluate_danger_subset` | 변경 전 Clean | 1 · 두 경로 각 12/15 · 외부 의존성 호출 시도 0 |
| `python -m ai.scripts.audit_evaluation_inputs` | 검사 코드 추가 후 Dirty | 0 · 155행 · 두 번의 출력이 바이트 단위로 동일 |
| 표적 테스트 4개 파일 | Dirty | 0 · 58 passed |
| `python -m pytest ai/tests/unit -q` | Dirty | 0 · 1,054 passed, 2 warnings, 41 subtests passed |
| `python -m pytest ai/tests/contract -q` | Dirty | 0 · 70 passed |

표적은 신규 검사기, Gold v2 빌더, 릴리스 평가, 온수 패널 안전 테스트다. 표적 수는 전체 단위 검사에 포함된다. 기존 가상환경의 원본 Python이 없어 해시와 서명을 확인한 별도 Python 3.13.13에서 기존 AI 패키지를 불러왔다. 의존성 검사 통과. 프로세스에만 `GIT_CONFIG_COUNT=0`을 적용하고 테스트에 `-B -X utf8`, `--tb=short`, 전용 `--basetemp`를 사용했다. 기존 `jsonschema.RefResolver` 사용 경고 2건이 남는다.

실제 pgvector·RDS, 외부 LLM 45건, Backend 저장·재개, 화면 E2E 및 독립적인 사람 검수는 이번 범위에서 실행하지 않았다. 원본 데이터, 기대값, 정책과 Runtime 코드는 유지했다.
