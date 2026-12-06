---
slug: langfuse-rag-context
title: "검색 1위의 인증서 표가 정말 모델에 전달됐을까?"
description: "같은 인증서 질문으로 RAG를 두 번 실행했다. Langfuse에 남은 검색 결과와 Ollama에 보낸 메시지를 대조해, 근거가 빠진 답변과 근거를 받고도 틀린 답변을 구분한다."
authors:
  - haeyoung
tags:
  - Langfuse
  - RAG
  - Ollama
  - Python
---

**Langfuse로 읽는 LLM 아키텍처 · 2편**

인증서에 `*.example.com`만 적혀 있으면 `example.com`에도 쓸 수 있을까? [1편](/blog/langfuse-first-llm-trace/)에서 로컬 모델은 첫 문장에서 기본 도메인과 이름이 일치하지 않는다는 결론을 냈다. 그 이유를 설명하면서는 `example.com`에 유효한 인증서 자체가 일반적으로 불가능하다고 했다. 내 블로그에는 이 질문의 정답을 한 칸으로 보여 주는 표가 있다. 이번에는 Python이 그 표를 찾아서 모델에 건네게 했다.

두 번 실행했다. 한 번은 검색한 표를 질문 뒤에 붙였고, 한 번은 같은 표를 찾고도 빈 자료 배열을 보냈다. **빈 배열을 받은 모델도 출처를 달았다. “자료 ID: 1”.** 그 숫자가 어디서 왔는지 알아보려면 답변 옆 출처 표시에서 한 단계 더 들어가야 한다.

## 검색 1위와 모델 입력 사이

RAG(Retrieval-Augmented Generation)는 질문에 관련된 외부 자료를 검색하고 그 자료를 입력에 넣어 답을 생성하는 방식이다. 이 실험에서 검색기는 블로그 파일을 열 수 있다. Ollama로 보낸 것은 메시지 배열 하나다. 어느 문단을 골랐든 Python이 그 내용을 배열에 써 넣어야 모델 요청에 들어간다.

![같은 인증서 표를 찾은 뒤 A에서는 질문에 표를 붙이고 B에서는 질문에 빈 자료 배열을 붙이는 두 경로](./context-split.png)

*A와 B 모두 검색과 모델 호출을 한 번씩 수행했다. B는 검색 이후 자료가 누락되는 상황을 재현하려고 의도적으로 만든 조건이다.*

Langfuse에서는 실행 한 번이 트레이스 하나다. 부모인 `certificate-rag-include` 또는 `certificate-rag-omit` 아래에 자식 두 개를 차례대로 기록했다. `search-blog`의 **OUTPUT**을 열면 검색기가 반환한 블록이 나온다. 바로 다음 `ollama-chat`의 **INPUT**을 열면 그중 어떤 글자가 실제 요청에 들어갔는지 확인할 수 있다. **OUTPUT**에는 모델의 답변이 있다. 세 칸은 각각 다른 질문에 답한다. [Langfuse 관측 항목 유형](https://langfuse.com/docs/observability/features/observation-types)

## 블로그 글에서 표 하나를 찾는 법

검색 대상은 직접 쓴 [HTTPS·TLS 글](/blog/https-tls-certificates/) 한 편이다. 코드 블록과 글 머리 속성을 걷어 내고 빈 줄 단위로 나눴다. 제목과 이미지로 시작하는 블록은 건너뛴다. 덕분에 Markdown 표는 열 이름과 데이터 행이 붙은 한 덩어리로 남는다. 여기서 `불가 | 가능 | 불가`라는 행만 잘라 왔다면 어떤 도메인이 가능한지 열 순서를 알 수 없었을 것이다.

[이전 로컬 RAG 실험](/blog/local-rag-ollama/)에서는 임베딩 벡터를 비교했다. 이번에는 검색 조건을 쉽게 재현할 수 있도록 문자 세 개씩 겹쳐 자르는 방법을 썼다. 질문과 각 블록에서 공백과 백틱을 지우고 소문자로 바꾼 뒤, 서로 다른 세 글자 조각의 집합을 만든다. 두 집합의 교집합 크기를 합집합 크기로 나눈 값이 자카드 유사도다. 같은 도메인 문자열이 반복되는 이 질문에 쓰기 간단하다. 표현이 전혀 다른 동의어까지 찾아 주지는 않는다.

두 실행의 1위는 모두 점수 `0.153846…`, ID `569056b02fa1`인 아래 표였다. ID는 블록 원문 SHA-256의 앞 12자리다. 같은 글자가 전달됐는지는 뒤에서 원문 전체도 대조한다. 점수는 이 검색기의 문자열 겹침 정도이며 정답 확률로 해석할 수 없다.

| 인증서 SAN | `example.com` | `www.example.com` | `a.b.example.com` |
| --- | --- | --- | --- |
| `example.com` | 가능 | 불가 | 불가 |
| `*.example.com` | 불가 | 가능 | 불가 |
| `example.com`, `*.example.com` | 가능 | 가능 | 불가 |

질문의 답은 둘째 데이터 행, 첫 번째 도메인 열의 **불가**다. 와일드카드는 맨 왼쪽 레이블 하나와 일치하므로 `www.example.com`은 매칭되지만 `example.com`은 매칭되지 않는다. 마지막 행처럼 기본 도메인을 인증서에 따로 넣으면 결과가 바뀐다. 여기서 판정하는 범위는 인증서의 DNS 이름 일치 여부다. [RFC 9525 §6.3](https://www.rfc-editor.org/rfc/rfc9525.html#section-6.3)

## HTTP로 보낼 메시지를 그대로 기록한다

검색 결과는 `[{id, text, score}]` 모양이다. 모델에는 ID와 원문만 넘긴다. 아래는 전체 실행 코드에서 검색과 HTTP 호출 사이를 발췌해 줄인 것이다. 관찰용으로 프롬프트를 다시 조립하면 실제 요청과 기록이 달라질 수 있어서, 두 곳에 같은 `messages`를 넣었다. [전체 Python 예제](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/rag_trace.py) · [Ollama Chat API](https://docs.ollama.com/api/chat)

```python
selected = hits if mode == "include" else []
passages = [{"id": hit["id"], "text": hit["text"]} for hit in selected]
messages = [
    {"role": "system", "content": SYSTEM},
    {"role": "user", "content": f"질문\n{QUESTION}\n\n자료\n" + json.dumps(passages, ensure_ascii=False)},
]
payload = {"model": MODEL, "messages": messages, "stream": False, "think": False, "options": options}

with client.start_as_current_observation(
    name="ollama-chat", as_type="generation", model=MODEL, input=messages,
) as generation:
    # 이 범위에서 payload를 직렬화해 Ollama의 POST /api/chat으로 보낸다.
    ...
```

시스템 지시는 두 조건에 똑같이 넣었다. 제공한 자료만 사용하고, 자료 ID를 인용하고, 자료가 없으면 **‘근거 부족’이라고만** 답하라는 내용이다. 질문, 모델(`qwen3:1.7b`), 온도(0), 출력 상한(128토큰), CPU 스레드 수(2)도 고정했다. A와 B에서 달라진 모델 입력은 사용자 메시지 끝의 자료 배열이었다.

## 두 트레이스를 열어 보니

Langfuse Lite에 저장된 트리 두 건을 JSON으로 내보냈다. 비교 스크립트는 각 트리에서 같은 부모에 속한 검색과 생성 항목을 찾고, 사용자 메시지 안의 자료 배열을 다시 파싱한다. A에서는 검색 결과의 ID와 표 **전체 문자열**이 일치했고, B의 자료는 정확히 `[]`였다. 두 모델 호출 모두 `stop`으로 끝났다. [실제 메시지·답변·토큰 기록](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/rag-traces.json)

| 저장된 값 | A · 표 포함 | B · 표 생략 |
| --- | --- | --- |
| 검색 1위 | `569056b02fa1` | `569056b02fa1` |
| 모델 요청의 자료 | 해당 ID와 표 원문 | `[]` |
| 입력 / 출력 토큰 | 213 / 82 | 108 / 81 |
| 모델이 인용한 ID | `569056b02fa1` | `1` |
| 답변 판정 | ‘예’로 시작해 ‘유효하지 않습니다’라고 답한 뒤 ‘근거 부족’을 덧붙임 | ‘유효합니다’라고 오답. 빈 자료에서 출처까지 제시 |

A의 답에는 “`*.example.com`만을 사용할 경우 `example.com`은 유효하지 않습니다”라는 올바른 문구가 있다. 그런데 같은 결론을 “예”로 시작했고, 근거 설명 자리에는 자료 ID만 적은 뒤 “근거 부족”이라고 끝냈다. **존재하는 출처를 인용했는지**만 검사하면 통과하지만, 독자가 예·아니오 중 하나를 믿고 인증서를 설정할 만큼 일관된 설명은 아니다.

B는 더 분명하다. “예, example.com에도 유효합니다”라고 했고 “자료 ID: 1”을 붙였다. 검색에는 성공했고 인용된 1은 검색 ID에도, 모델 입력에도 없다. 여기서 검색기를 바꿔 다시 돌려도 Python이 빈 배열을 보내는 동작은 그대로다. 서비스 요구가 ‘근거가 없으면 보류’라면, 빈 자료에서 모델 호출을 생략하고 앱이 정해진 보류 응답을 반환할 수 있다.

이번에 확인한 것은 **표의 전달 여부와 두 응답의 내용**이다. 같은 ID를 출력했다는 사실만으로 모델이 표의 어느 셀을 이용해 결론을 냈는지는 알 수 없다. 질문 하나를 조건별로 한 번씩 실행했으므로 이 결과에서 RAG의 정확도 향상률을 계산할 수도 없다.

## 직접 재현하기

저장소 루트에서 시작한다. 로컬 Ollama 서버에 `ollama pull qwen3:1.7b`로 모델을 준비한다. Python 3.12와 1편의 고정 의존성을 그대로 사용했다. Lite의 SQLite 파일은 실행 디렉터리에 생기므로 두 터미널 모두 저장소 루트에서 연다. [예제와 의존성](https://github.com/hae02y/hae02y-blog/tree/main/examples/langfuse) · [Langfuse Lite 실행 방법](https://langfuse.com/docs/langfuse-lite)

```sh
# 터미널 1
python3.12 -m venv .venv
.venv/bin/python -m pip install -r examples/langfuse/requirements.txt
DO_NOT_TRACK=1 .venv/bin/langfuse-lite serve --host 127.0.0.1 --port 3307
```

```sh
# 터미널 2
.venv/bin/python examples/langfuse/rag_trace.py include
.venv/bin/python examples/langfuse/rag_trace.py omit
# 실행별로 출력된 trace_id 값을 위에서부터 한 줄씩 입력한다.
read -r INCLUDE_ID
read -r OMIT_ID
.venv/bin/langfuse-lite tree "$INCLUDE_ID" --io --json > include.json
.venv/bin/langfuse-lite tree "$OMIT_ID" --io --json > omit.json
.venv/bin/python examples/langfuse/compare_rag_traces.py include.json omit.json
```

마지막 명령은 질문·검색 결과·모델 설정이 동일한지, A에는 원문이 들어갔고 B에는 빠졌는지 검사한다. 조건이 맞으면 두 답을 포함한 JSON을 출력한다. 생성 문구가 이번 글과 달라져도 전달 경로를 검증할 수 있다. 모델 답의 정확성은 위 표와 대조해서 판정한다. 뷰어에서 직접 보려면 `http://127.0.0.1:3307`에서 실행 이름을 열고 `search-blog`와 `ollama-chat`을 차례로 선택한다. [비교 스크립트](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/compare_rag_traces.py)

## 오답을 만났을 때 처음 볼 곳

| 트레이스에서 확인한 상황 | 다음에 점검할 것 |
| --- | --- |
| 검색 OUTPUT에 필요한 문단이 없다 | 원문에 답이 있는지 확인한다. 표 머리와 행이 서로 다른 블록으로 잘렸는지, 검색 점수와 순위는 어떤지 본다. |
| 검색에는 있는데 생성 INPUT에 없다 | 문단 선택, 길이 제한, 메시지 직렬화를 따라간다. 저장한 검색 결과로 입력 조립만 다시 실행하면 모델 호출 없이 누락을 재현할 수 있다. |
| 생성 INPUT에는 있는데 답이 틀리다 | 인용 ID가 전달된 집합에 속하는지 검사한 뒤 실제 결론과 이유를 원문에 대조한다. |
| 호출이 타임아웃됐다 | 같은 trace에서 어디까지 끝났는지 확인한다. 재시도할 때 사용한 문서 버전과 모델 입력을 보존해야 검색 결과까지 바뀌는 일을 구분할 수 있다. |

이번처럼 공개 글 한 편을 로컬에서 실험할 때는 원문 전체를 남겨 두면 줄바꿈까지 비교할 수 있다. 사내 문서로 옮기면 검색 결과와 모델 입력이 각각 기록에 복제된다. 사용자가 볼 수 있는 문서로 검색 범위를 제한하고, 관측 서버로 전송할 필드를 별도로 고르는 이유다. 원문 기록을 제한하는 환경에서는 문서 버전과 **실제로 전송한 문자열**의 해시를 남겨 승인된 원본과 대조할 수 있다.

내가 이 실험에서 가장 먼저 보고 싶었던 값은 모델 출력의 출처 번호였다. 두 실행을 비교하고 보니, 오답을 받았을 때 먼저 펼쳐야 할 곳은 바로 앞 모델 호출의 INPUT이었다. 다음 편에서는 질문을 한 발 더 옮긴다. **“그 규칙은 알겠는데, 지금 이 서버가 제공하는 인증서에는 어떤 이름이 들어 있을까?”** 3편에서는 같은 블로그 서버에 직접 TLS 연결을 열고, 인증서 조회가 실패한 요청에 모델 호출이 남는지도 확인했다. [3편에서 인증서 조회 워크플로 따라가기](/blog/langfuse-certificate-workflow/)
