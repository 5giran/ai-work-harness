# AI Work Harness

[![CI](https://github.com/5giran/ai-work-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/5giran/ai-work-harness/actions/workflows/ci.yml)

[한국어](README.md) · [English](README.en.md)

**사람이 확정한 문제·후보·기준과 출처가 있는 근거 안에서 AI가 평가와 추천을 만들도록
통제하는 로컬 의사결정 하네스**

AI Work Harness는 AI가 결정을 대신하게 하지 않는다. AI는 초안을 만들고, 사람은 문제를
확인하고 평가를 검토하며 최종 결정과 승인을 기록한다. 입력이나 기준이 바뀌면 이전 결정은
조용히 재사용되지 않고 정확한 사유와 함께 stale 처리된다.

[한눈에 보기](#한눈에-보기) · [프로젝트 소개](#프로젝트-소개) · [빠른 시작](#빠른-시작) ·
[작동 방식](#작동-방식) · [REST API와 Docker](#rest-api와-docker) · [검증](#검증) ·
[프로젝트 이야기](docs/project-story.md)

> 현재 버전은 `0.5.0` alpha다. 로컬 단일 운영자용 도구이며 사용자 인증, 서명 원장,
> 악의적 로컬 재작성 방지 또는 production-ready 원격 서비스를 주장하지 않는다.

## 한눈에 보기

**한 줄 요약.** LLM이 후보를 평가하고 추천하게 하되, 문제 정의·기준 확정·최종 결정·승인은
사람만 할 수 있게 코드로 막고, 기준이나 근거가 바뀌면 이전 승인을 자동으로 무효화한다.

**30초 실행** (Docker, API 키 불필요)

```bash
docker build -t ai-work-harness-http .
docker run --rm -p 127.0.0.1:8000:8000 ai-work-harness-http
curl -s -X POST localhost:8000/v1/sessions -H 'content-type: application/json' \
  -d '{"session_id":"demo","idempotency_key":"k1"}'
# 전체 흐름 데모: python scripts/run_synthetic_decision_demo.py --test-operator --lang ko
```

**구조**

```mermaid
flowchart LR
    CLI["CLI / guided TTY<br/>(사람 전용 gate 포함)"] --> SVC
    REST["FastAPI REST<br/>(draft·read만)"] --> GATE
    MCP["MCP stdio<br/>(draft·read만)"] --> GATE
    GATE["허용 목록 +<br/>closed JSON Schema"] --> SVC
    SVC["DecisionService<br/>상태 전이·stale 판정"] --> STORE["불변 snapshot 저장소<br/>SHA-256 · writer lock"]
    SVC --> PROV["Provider port<br/>Fixture · OpenAI"]
```

**설계 결정과 이유**

| 결정 | 이유 | 기록 |
|---|---|---|
| 사람의 확인·승인은 CLI에만 두고 REST·MCP·provider에서 제외 | AI나 원격 호출자가 승인을 만들 수 있으면 초안과 책임 있는 결정의 구분이 무너진다 | [ADR 0002](docs/adr/0002-human-gates-outside-agent-authority.md) |
| DB 대신 내용 주소 기반 불변 snapshot | 승인이 정확히 어떤 근거·기준 bytes에 묶였는지 증명하고, 동시 쓰기와 중단에도 이전 상태를 보존한다 | [ADR 0001](docs/adr/0001-immutable-content-addressed-snapshots.md) |
| 가중치 점수 대신 정성 비교 | 임의 가중합은 Must 기준 실패를 가리고 근거 없는 "수학적 우승자"를 만든다 | [ADR 0003](docs/adr/0003-qualitative-comparison.md) |
| REST는 새 로직 없이 MCP와 같은 허용 목록·스키마를 재사용 | 진입점이 늘어도 권한 경계는 한 곳에서만 정의한다 | [`http_api.py`](src/ai_work_harness/decision/http_api.py) |
| LLM 프레임워크(LangChain 등) 미사용 | 핵심 가치가 "모델 호출을 얼마나 좁게 통제하는가"라서, provider를 직접 구현해 입력·출력·외부 전송을 모두 검증 경계 안에 둔다 | [Provider policy](docs/provider-policy.md) |

**검증.** PR마다 ruff, mypy, pytest(커버리지 90% 이상), wheel 설치 smoke, Docker 컨테이너
상태 확인을 실행한다. live OpenAI 호출은 수동 workflow에서만 합성 데이터로 한다.

**현재 상태와 한계.** `0.5.0` alpha, 로컬 단일 운영자용 개념 검증 단계다. 실제 조직의 업무 결정에
적용한 사례는 아직 없고, REST API에는 인증이 없으며, 저장소는 로컬 파일 시스템만 지원한다.

## 프로젝트 소개

### 해결하는 문제

AI가 분석과 추천을 빠르게 만들어도 실제 결정에서는 다음 질문이 남는다.

- 무엇을 해결하려 했고 누가 그 문제 정의를 확인했는가?
- 어떤 후보를 어떤 기준과 출처가 있는 근거로 비교했는가?
- AI 추천과 사람이 선택한 결과가 왜 달랐는가?
- 입력·기준·평가가 바뀐 뒤에도 이전 결정을 승인된 상태로 볼 수 있는가?

AI Work Harness는 이 질문을 문서 작성 관례가 아니라 schema, 불변 snapshot, state transition과
verifier로 강제한다. 고객지원 운영 방식, 모델 도입, 내부 도구 선택처럼 **AI의 도움은
필요하지만 결정 책임은 사람이 가져야 하는 비교·검토 업무**가 대상이다.

운영자는 하나의 단계형 명령으로 현재 결정부터 이어서 작업한다.

```bash
ai-work-harness --root /path/to/project decision guide triage-ops
```

guide는 현재 상태에서 필요한 다음 행동만 안내하고 snapshot SHA, artifact digest, challenge
ID와 nonce를 내부 전달한다. 복잡한 raw protocol은 없애지 않고 자동화와 정밀 운영용으로
분리했다.

### 핵심 보장

| 경계 | 구현된 통제 |
|---|---|
| 인간 권한 | frame·후보·기준 확인, Must/High 검토, 최종 결정과 승인을 별도 event로 기록 |
| AI 권한 | provider와 MCP는 평가·추천 draft만 생성하고 인간 gate에는 접근하지 못함 |
| 근거 | source bytes와 line locator를 SHA-256으로 묶고 추론·사용자 주장을 사실 근거와 구분 |
| 추천과 결정 | 추천은 비구속적이며 인간 결정과의 관계를 `same|different|no_recommendation`으로 기록 |
| 변경 감지 | upstream 변경 시 downstream 활성 참조를 제거하고 구체적인 stale reason을 기록 |
| 동시 쓰기 | full expected-parent, 5초 writer lock과 atomic pointer replace로 자동 재적용 금지 |
| 승인 | bundle digest, snapshot, nonce와 만료 시각을 challenge에 binding |
| 의미 검증 | pinned snapshot의 단계별 gate·근거·평가·review를 검사하고 comparison·최종 결정 규칙을 재검증 |
| readiness | 승인된 `select`와 동일 pinned snapshot의 전체 검증이 성공할 때만 `ready=true` |

### 배경

이 프로젝트는 [2026 Cofathon](https://cofathon.getcofa.com/)에서 낯선 과제를 안전하게
시작하기 위한 하네스로 출발했다. 원문을 먼저 보존하고, 문제를 확인한 뒤, 승인된 경로에서만
구현하게 한 것이 v1의 역할이었다.

행사 뒤에도 같은 문제가 남았다. AI에게 분석을 맡길수록 “무엇을 근거로 추천했는가”, “사람은
왜 다른 선택을 했는가”, “기준이 바뀐 뒤 이전 승인은 아직 유효한가”를 다시 설명하기
어려웠다. 그래서 실행 경로 선택기를 다음 의사결정을 위한 control plane으로 확장했다.

이 저장소의 근거는 행사 결과가 아니라, 실제 사용에서 드러난 두 문제를 코드로
해결한 과정에 있다.

- 안전한 raw 프로토콜이 사람에게 너무 복잡했던 문제는 resumable guided CLI로 해결했다.
- AI의 추천과 사람의 책임이 섞이던 문제는 별도 artifact, 인간 gate와 verifier로 분리했다.

긴 배경과 주장 범위는 [프로젝트 이야기](docs/project-story.md)에 정리했다.

### 기술 구성

- Python 3.11/3.12, frozen dataclass, JSON Schema Draft 2020-12
- RFC 8785 JCS, SHA-256 content-addressed object와 immutable snapshot 저장소
- 선택적 OpenAI Responses API adapter와 공식 Python SDK 기반 stdio MCP
- 선택적 FastAPI REST API와 Docker 이미지 (MCP와 같은 allowlist·schema 재사용)
- Vite, Vanilla TypeScript, Ajv, Playwright 기반 read-only 오프라인 viewer

## 빠른 시작

### 설치

Python 3.11 또는 3.12가 필요하다.

```bash
git clone https://github.com/5giran/ai-work-harness.git
cd ai-work-harness
python -m venv .venv
.venv/bin/pip install -e '.[dev]'
```

### 첫 의사결정 시작

```bash
.venv/bin/ai-work-harness \
  --root /absolute/path/to/local-project \
  decision guide triage-ops
```

- 한국어 화면이 기본이며 `--lang en`으로 영어를 선택한다.
- session이 없으면 root와 ID를 보여준 뒤 생성 여부를 묻는다.
- 중간에 종료해도 같은 명령을 실행하면 검증된 현재 단계부터 재개한다.
- snapshot SHA, artifact digest, challenge ID와 nonce는 guide가 내부에서 전달한다.
- 의미 확인, Must/High 검토, OpenAI 전송 동의, 최종 결정과 승인은 자동화하지 않는다.

guide는 line-oriented TTY이며 full-screen UI나 전역 active session을 만들지 않는다. 따라서
어느 project root와 session을 다루는지 항상 화면에 드러난다.

### 10분 합성 데모

```bash
.venv/bin/python scripts/run_synthetic_decision_demo.py \
  --test-operator \
  --lang ko
```

자동 입력을 빼고 직접 진행하려면 `--test-operator`를 제거한다. 자동 test operator는 CI용
결정 입력일 뿐 실제 인간 신원이나 인간 검토의 증거가 아니다.

데모는 하나의 guide invocation으로 다음을 재현한다.

- 후보 `rules`, `classical-ml`, `llm-assisted` 비교
- Must privacy·auditability와 High classification quality의 인간 검토
- Fixture 추천 `classical-ml`과 인간 선택 `rules`의 정상적인 불일치
- 선택 후보의 High·미검토 Medium 위험 확인
- 정확 문구 승인과 `ready=true` viewer export
- criteria 변경 뒤 승인 제거, `ready=false`, `criteria_set_changed`

사용자가 복사해 붙여넣는 cryptographic value는 없다.

## 작동 방식

```mermaid
flowchart TD
    A["Source capture"] --> B["Frame confirmation"]
    B --> C["Candidates confirmation"]
    C --> D["Criteria confirmation"]
    D --> E["Evidence and evaluations"]
    E --> F["Must / High human review"]
    F --> G["Deterministic comparison"]
    G --> H["Optional AI recommendation"]
    G --> I["Human final decision"]
    H --> I
    I --> J["Exact-phrase approval"]
    J --> K["Pinned verify and ready"]
    L["Upstream change"] --> M["Downstream refs removed + stale reason"]
```

artifact와 snapshot은 RFC 8785 JCS bytes의 SHA-256으로 주소화된다.

```text
.ai-work-harness/v2/
├── objects/sha256/<prefix>/<digest>
└── sessions/<session-id>/
    ├── snapshots/<prefix>/<snapshot-digest>.json
    ├── current.json
    └── writer.lock
```

`current.json`만 활성 snapshot을 가리킨다. mutation은 object와 snapshot을 먼저 fsync하고
pointer를 atomic replace한다. crash로 남은 미참조 object는 활성 상태를 바꾸지 않으며
`decision doctor`가 보고만 한다. 남은 writer lock은 저장 무결성과 별도로 진단하며 자동으로
삭제하지 않는다. 복구 절차는 [Operator runbook](docs/operator-runbook.md#5-충돌과-실패-복구)에 있다.

## OpenAI, MCP와 Viewer

선택적 integration은 필요한 것만 설치한다.

```bash
.venv/bin/pip install -e '.[openai,mcp]'
```

- `FixtureProvider`는 네트워크 없이 같은 입력에 결정적인 평가·추천을 만든다.
- OpenAI는 provider, model, prompt/input fingerprint, source byte 수와 evidence 수를 먼저
  보여준다. `SEND OPENAI <fingerprint>`가 정확히 입력되기 전에는 외부 호출이 없다.
- OpenAI 목적지는 `https://api.openai.com/v1`로 고정한다. 다른 `OPENAI_BASE_URL`은 동의 전부터
  거부하며, 실제 client 주소도 매 요청 전에 검사한다. custom endpoint는 지원하지 않는다.
- timeout·refusal 뒤에는 같은 consented manifest 재시도 또는 local/agent import를 고른다.
  manifest가 달라지면 다시 동의해야 하며 자동 fallback은 없다.
- stdio MCP allowlist에는 confirm, review, final decision, challenge와 approval tool이 없다.
- viewer는 export된 `decision-view.v1.json`만 오프라인에서 읽는다. schema나 digest가 틀리면
  결정 내용을 숨기고 corruption 상태를 표시한다.

정책 세부사항은 [Provider policy](docs/provider-policy.md)에 있다. PR CI는 live provider를
호출하지 않으며, 수동 protected workflow만 합성 데이터로 한 번의 호출을 허용한다.

## REST API와 Docker

MCP와 같은 draft·read allowlist와 closed input schema를 HTTP로 노출한다. 사람의 확인·검토·최종
결정·승인 endpoint는 없다. 이 단계는 로컬 CLI에서만 수행한다([ADR 0002](docs/adr/0002-human-gates-outside-agent-authority.md)).

```bash
.venv/bin/pip install -e '.[http]'
AI_WORK_HARNESS_ROOT=/path/to/project .venv/bin/ai-work-harness-http   # 127.0.0.1:8000
```

| Method | Path | 동작 |
|---|---|---|
| `POST` | `/v1/sessions` | session 생성 (`session_id`, `idempotency_key`) |
| `GET` | `/v1/sessions/{id}` | 현재 snapshot과 상태 |
| `GET` | `/v1/sessions/{id}/sources` | 캡처된 근거 목록 |
| `GET` | `/v1/sessions/{id}/sources/{source_id}?start_line=&end_line=` | 근거 일부 조회 |
| `POST` | `/v1/sessions/{id}/{frame,candidates,criteria,evaluations,comparison,recommendation}` | draft 기록 (`expected_parent`, `idempotency_key` 필수) |
| `GET` | `/v1/sessions/{id}/snapshots/{sha256}/verification` | snapshot 무결성 검증 |

- 같은 `idempotency_key`의 같은 요청은 첫 결과를 그대로 반환하고, 다른 내용이면 `409`다.
- `expected_parent`가 현재 snapshot과 다르면 `409`, 없는 session은 `404`, schema 위반은 `422`다.
- OpenAPI 문서는 `/docs`에서 본다.

```bash
docker build -t ai-work-harness-http .
docker run --rm -p 127.0.0.1:8000:8000 -v "$PWD/harness-data:/data" ai-work-harness-http
```

REST API에는 인증이 없다. 로컬 또는 신뢰된 내부망에서만 열고, 외부 공개 시에는 앞단에
인증 proxy를 둔다. CI는 이미지를 빌드하고 `/healthz` 응답을 확인한다.

### OpenAI 호환 endpoint(로컬·온프레미스 모델) 추가 방법

현재 OpenAI adapter는 데이터 유출 경계를 위해 `https://api.openai.com/v1`만 허용한다. vLLM, Ollama
같은 OpenAI 호환 서버의 Qwen·Gemma 등을 쓰려면 기존 검사를 완화하지 말고 **별도 provider**로 추가한다.

1. `decision/providers.py`의 `EvaluationProvider`·`RecommendationProvider` Protocol을 구현하는
   adapter를 만든다. 입력은 `FrozenDecisionContext`, 출력은 `EvaluationDraft`·`RecommendationDraft`다.
   prompt는 `decision/prompts/`의 기존 버전을 재사용한다.
2. 목적지는 설정값(예: `AI_WORK_HARNESS_COMPAT_BASE_URL`)으로 받되, 허용 host 목록과 비교해
   동의 manifest에 그대로 표시한다. 목적지가 바뀌면 기존 동의는 stale 처리돼야 한다.
3. `cli.py`의 `_provider_for`에 provider 이름(예: `openai-compatible`)을 등록하고, OpenAI와 같은
   preview → `SEND <PROVIDER> <fingerprint>` 동의 흐름을 거치게 한다.
4. 응답은 기존 closed schema와 candidate/criterion/evidence binding 검증을 그대로 통과해야
   snapshot으로 commit된다. 모델이 달라도 검증 경계는 바뀌지 않는다.
5. 테스트는 fake HTTP client로 목적지 검사, 동의 stale, schema 위반 응답 거부를 확인한다.

## Advanced / Automation

guided UX는 기존 raw 계약 위에 놓인 adapter다. raw v2 CLI, JSON envelope, MCP와 v1은
자동화·정밀 운영을 위해 그대로 유지된다.

현재 단계를 읽는 read-only 인터페이스:

```bash
ai-work-harness --root "$ROOT" decision next --session-id "$SESSION"
```

`operator-plan.v1`은 recommended/available action, pending review, final constraint와 sanitized
challenge 상태를 반환한다. nonce, full challenge binding, raw source와 excerpt는 포함하지
않는다.

raw mutation은 계속 full parent를 요구한다.

```bash
ai-work-harness --root "$ROOT" decision source capture \
  --session-id "$SESSION" \
  --expected-parent <full-snapshot-sha256> \
  ...
```

정상 domain 결과와 예상 오류는 stable JSON envelope와 exit code를 사용한다. approval raw
commit도 challenge ID, nonce와 full bundle digest를 계속 요구한다. 전체 명령은
[Operator runbook](docs/operator-runbook.md)의 Advanced 절을 참고한다.

검증된 current snapshot을 viewer로 내보낼 때 `--snapshot`은 생략할 수 있다.

```bash
ai-work-harness --root "$ROOT" decision export-view \
  --session-id "$SESSION" \
  --output /absolute/path/decision-view.v1.json
```

과거 snapshot을 forensic export할 때만 `--snapshot <full-sha256>`를 지정한다.

### legacy v1

기존 `init`, `capture`, `frame`, `route`, `approve`, `status`, `verify`는 v1 의미 그대로
유지된다. v2는 자동 감지하지 않는다. `decision migrate-v1`도 v1의 boolean confirmation이나
자유 문자열 approval을 v2 인간 gate로 승격하지 않는다.

## 검증

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy src/ai_work_harness
.venv/bin/pytest --cov=ai_work_harness --cov-report=term-missing --cov-fail-under=90
.venv/bin/python -m build

cd viewer
npm ci
npm test
npm run build
npm run test:e2e
```

CI는 Python 3.11/3.12의 lint·type·coverage 90%·wheel/sdist를 검사하고, Python 3.12의
Ubuntu/macOS/Windows clean-wheel smoke와 one-invocation guided demo를 실행한다. viewer는
Node 22에서 unit, production build와 Playwright Chromium E2E를 검증한다.

[Portfolio evidence map](docs/evidence-map.md)은 다음 주장들을 직접 재현하는 테스트로 연결한다.

- prompt와 mutation 사이 writer 경쟁에서도 cursor 불변·자동 retry 없음
- raw/guided artifact payload와 활성 ref graph 동등성
- request revision 불변 기록과 새 evaluation 요구
- OpenAI exact consent 전 network 0회, 실패 뒤 pointer·consent 불변
- `ready=true`인 terminal snapshot의 동일 snapshot verify 성공
- viewer one-byte 변조, 중복 key와 network 요청 거부

## 문서

- [프로젝트 이야기](docs/project-story.md): Cofathon용 v1에서 범용 control plane으로 확장한 이유
- [Architecture](docs/architecture.md): component, pinned read, write protocol과 stale graph
- [Data contract](docs/data-contract.md): artifact schema, evidence, review와 confirmation method
- [Operator runbook](docs/operator-runbook.md): guided 운영, 복구 절차와 raw protocol
- [Provider policy](docs/provider-policy.md): Fixture/OpenAI/MCP 권한과 outbound consent
- [Threat model](docs/threat-model.md): 보장하는 것과 주장하지 않는 것
- [ADR](docs/adr/README.md): 주요 설계 결정과 대안

## 범위와 제한

현재 범위는 로컬 단일 운영자, UTF-8 text/Markdown 근거와 정성 비교다. SHA-256과 JCS는
drift와 손상을 탐지하지만 작성자 신원이나 악의적인 전체 로컬 재작성을 증명하지 않는다.

remote MCP, REST API 인증, 서명, DB/cloud backend, hosted viewer, RAG, multimodal, numeric scoring,
optimization, 자동 GC와 PyPI 배포는 범위 밖이다.

## License

[MIT](LICENSE)
