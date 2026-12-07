---
slug: langfuse-agent-tool-choice
title: "같은 모델은 언제 문서를 찾고 언제 인증서를 열어 볼까?"
description: "Qwen에 TLS 문서 검색과 현재 인증서 조회를 함께 제시했다. Langfuse 트레이스 다섯 건에서 모델의 제안, 앱이 실행한 함수, 근거가 최종 답변에 반영된 결과를 대조한다."
authors:
  - haeyoung
tags:
  - Langfuse
  - LLM
  - Python
  - Ollama
  - AI Agent
---

**Langfuse로 읽는 LLM 아키텍처 · 4편 (마지막 편)**

“인증서에 `*.example.com` 하나만 있으면 `example.com`에도 유효한가요?” 이 질문의 답은 내 TLS 글에 표로 정리돼 있다. 그런데 두 도구 중 하나를 고르게 했더니 모델은 **지금 이 블로그가 보내는 인증서**를 열어 봤다. 조회는 성공했다. 모델은 실재하는 DNS 이름 하나를 받아 보고도, 전혀 다른 도메인의 와일드카드 질문에 “예”라고 답했다.

[3편](/blog/langfuse-certificate-workflow/)까지는 호출 순서를 내가 코드에 썼다. 이번에는 모델에게 다음 행동 하나를 맡겼다. 모델이 어떤 도구를 **제안했는지**, 앱이 무엇을 **실행했는지**, 그 결과로 **질문에 답할 수 있었는지**를 나누어 보면 이 오답이 어디서 시작됐는지 알 수 있다.

## 도구를 고르는 응답과 실행하는 코드

후보는 앞선 실험에 썼던 함수 두 개다. 모델에는 이름과 설명을 주고, 입력값은 앱이 정한다. `search_tls_article`은 사용자의 원래 질문으로 [2편](/blog/langfuse-rag-context/)의 TLS 글에서 블록 하나를 찾는다. `read_blog_certificate`는 [3편](/blog/langfuse-certificate-workflow/)과 같은 `blog.hae02y.me:443`에 접속해 인증서를 검증하고 DNS 이름과 관측 시각을 반환한다. 따라서 모델이 두 함수에 지정할 인자는 없다.

![모델이 도구를 제안하면 앱이 이름과 인자를 확인한 뒤 등록된 함수를 실행한다](./tool-dispatch.png)

*모델 응답에 함수 이름이 있다는 것과 실제 TLS 연결이 열렸다는 것은 서로 다른 사건이다. Langfuse에는 각각 별도의 관측 항목으로 남겼다.*

처음에는 Ollama의 기본 도구 호출 방식(`native`)을 썼다. 앱이 `POST /api/chat`의 `tools`에 함수 명세 두 개를 싣는다. 모델이 내놓은 `message.tool_calls`에 **허용한 이름 하나와 빈 인자 객체**가 있을 때만 앱이 실행한다. 설명문만 오거나, 여러 호출을 요구하거나, 임의 인자가 붙으면 `invalid_choice`로 끝낸다. 도구 호출은 한 번, 모델 호출은 선택과 최종 답변을 합쳐 최대 두 번이다. [Ollama 도구 호출 문서](https://docs.ollama.com/capabilities/tool-calling)

## 트레이스에서 세 항목을 맞춰 보는 법

정상 경로에서는 한 질문의 부모 관측 아래에 세 항목이 순서대로 생긴다.

| 순서 | Langfuse에서 열 항목 | 확인할 값 |
| --- | --- | --- |
| 1 | `choose-tool` · generation | 보낸 질문·도구 명세, 모델이 실제로 돌려준 메시지 |
| 2 | 선택된 함수 이름 · tool | 앱이 정한 실제 입력, 검색 블록 또는 인증서 조회 결과 |
| 3 | `answer-from-tool` · generation | 두 번째 요청에 들어간 근거 원문, 모델의 최종 문구 |

예를 들어 현재값을 물은 첫 실행에서 모델은 다음과 같이 요청했다. 실제 응답에서 함수 부분만 발췌했다.

```json
{"name":"read_blog_certificate","arguments":{"blog_url":"blog.hae02y.me"}}
```

호스트 문자열까지 맞아서 얼핏 정상으로 보인다. 하지만 함수 명세에는 `blog_url`이 없다. 앱은 이 인자를 버리고 대신 실행해 주지도 않는다. 트리를 열어 보면 `choose-tool`에서 끝난다. **도구 실행 0회, 답변 생성 0회**다. 규칙을 물은 첫 실행은 도구를 호출해 확인할 수 있다고 글로 답했지만, `tool_calls` 자체가 없어서 같은 곳에서 멈췄다. [실행 코드와 검사 조건](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/tool_choice.py)

## 규칙을 물었을 때와 현재 값을 물었을 때

두 제안이 모두 거절된 뒤, 선택을 더 작은 문제로 바꿨다. 별도 실행인 `schema` 모드에서는 첫 요청의 `format`을 JSON Schema로 지정한다. 모델이 내놓을 값은 `{"tool":"search_tls_article"}` 혹은 `{"tool":"read_blog_certificate"}`다. 앱이 이 JSON을 파싱해 등록된 함수를 호출하고, 두 번째 모델 요청에는 원래 질문과 함수 결과만 전달한다. 이때 함수 선택은 여전히 모델이 한다. `native`의 호출을 재시도한 것이 아니라 **이름 하나를 출력하는 별도 라우터**를 실험한 것이다. 두 모드는 시스템 지시와 메시지 형식도 다르다. [Ollama 구조화 출력 문서](https://docs.ollama.com/capabilities/structured-outputs)

같은 `qwen3:1.7b`에서 온도 0, `think=false`, 출력 상한 128토큰으로 실행했다. 처음 두 질문을 두 모드에 한 번씩 넣고, 마지막으로 출처를 명시한 질문을 한 번 더 넣었다.

| 선택 방식과 질문 | 모델의 제안 | 실제 실행과 최종 답 |
| --- | --- | --- |
| 기본 호출 · 와일드카드 규칙 | 조회하겠다는 설명문 | 호출 0회. 앱이 응답 보류 |
| 기본 호출 · 현재 DNS 이름 | 인증서 조회 + 미등록 인자 `blog_url` | 호출 0회. 앱이 응답 보류 |
| 이름 선택 · 와일드카드 규칙 | 인증서 조회 | 블로그 인증서를 읽고 기본 도메인에도 유효하다고 오답 |
| 이름 선택 · 현재 DNS 이름 | 인증서 조회 | 조회된 DNS 이름 `blog.hae02y.me`와 같은 문자열을 답함 |
| 이름 선택 · “블로그의 TLS 글에서 근거를 찾아” + 같은 규칙 질문 | 문서 검색 | 맞는 표를 받았으나 한 문장 안에서 결론이 뒤집힘 |

셋째 줄에서 모델은 형식 검사를 통과했다. 실제 도구도 정상 동작했다. 다만 `blog.hae02y.me`가 적힌 인증서 한 장은 `*.example.com`의 일치 규칙을 설명할 근거가 될 수 없다. 이 경우에는 최종 문장을 손보기 전에 **도구를 고른 첫 번째 generation**부터 봐야 한다.

마지막 실행에서는 질문 앞에 “블로그의 TLS 글에서 근거를 찾아 답해 주세요”를 붙였다. 모델이 문서 검색을 골랐고, 검색기는 2편과 같은 표(`569056b02fa1`)를 돌려줬다. `*.example.com` 행에서 `example.com` 열은 ‘불가’였다. 같은 표 전체가 마지막 모델 요청에 들어갔는데도 답변은 “유효한 것은 아니며”로 시작해 “유효할 수 있습니다”로 끝났다. 이번에는 **도구 선택과 근거 전달은 맞고, 근거를 해석한 답이 모순**이었다. 와일드카드는 가장 왼쪽 레이블 하나와 일치하므로 기본 도메인 자체에는 매칭되지 않는다. [다섯 실행의 요청·도구 결과·응답 원문](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/tool-choice-traces.json) · [RFC 9525 §6.3](https://www.rfc-editor.org/rfc/rfc9525.html#section-6.3)

## 잘못된 요청은 어디에서 멈추나

앱이 확실히 보장할 수 있었던 것은 허용할 함수와 실행 횟수였다. 예를 들어 첫 두 실행은 검사를 통과하지 못했으므로 네트워크 조회나 검색이 발생하지 않았다. 반면 허용 목록 안에서 질문과 무관한 도구를 고르면 이름 검사는 그대로 통과한다. 답변에 `answered`가 붙는 조건도 모델이 비어 있지 않은 최종 문구를 반환했다는 뜻이다. 사실 검증 결과를 나타내지는 않는다.

| 운영에서 만난 신호 | 다시 볼 곳과 대응 |
| --- | --- |
| 모델이 “조회하겠다”고 썼지만 tool이 없다 | 첫 응답의 `tool_calls`와 인자 명세를 비교한다. 실행 근거가 생기기 전에는 조회 완료로 표시하지 않는다. |
| tool은 성공했는데 질문과 자료가 맞지 않는다 | 질문에 필요한 출처와 선택된 도구를 대조한다. 출처가 불명확한 요청은 사용자에게 문서 규칙과 현재 상태 중 어느 쪽을 묻는지 확인할 수 있다. |
| 올바른 표를 받았는데 답이 모순이다 | 최종 generation의 입력을 도구 출력과 대조한다. 표 자체로 답할 수 있는 화면은 판정 셀과 원문을 직접 보여 줄 수 있다. |
| 실행 뒤 답변 생성에서 연결이 끊겼다 | 동일한 관측을 설명하려면 저장된 근거로 답변 단계만 재시도한다. 시점이 달라진 인증서를 확인하려면 새로 조회하고 관측 시각을 구분한다. |

이 실험은 고정된 읽기 전용 도구 두 개에서 **한 번의 선택**만 허용했다. 여러 단계를 스스로 계획하고 반복하는 에이전트까지 실험한 범위는 아니다. 질문에 출처를 명시한 뒤 선택이 바뀐 것도 이 질문 한 쌍에서 관찰한 결과다. 다섯 건에서 일반적인 도구 선택 정확도를 추정할 수는 없다.

## 같은 실험을 다시 열기

저장소 루트에서 실행한다. Python 3.12, 로컬 Ollama의 `qwen3:1.7b` 모델, 블로그 443 포트에 연결할 수 있는 환경을 사용했다. 모델은 `ollama pull qwen3:1.7b`로 준비하고, 두 터미널의 작업 디렉터리를 같게 둔다. 이미 1~3편 환경이 있다면 가상환경을 재사용할 수 있다.

```sh
# 터미널 1
python3.12 -m venv .venv
.venv/bin/python -m pip install -r examples/langfuse/requirements.txt
DO_NOT_TRACK=1 .venv/bin/langfuse-lite serve --host 127.0.0.1 --port 3307
```

```sh
# 터미널 2
.venv/bin/python examples/langfuse/tool_choice.py rule
.venv/bin/python examples/langfuse/tool_choice.py live
.venv/bin/python examples/langfuse/tool_choice.py rule --selection schema
.venv/bin/python examples/langfuse/tool_choice.py live --selection schema
.venv/bin/python examples/langfuse/tool_choice.py article --selection schema
```

각 명령은 시작할 때 trace ID를, 끝날 때 부모의 결과를 출력한다. 브라우저에서 `http://127.0.0.1:3307`을 열면 같은 질문으로 실행한 두 모드를 첫 generation의 INPUT에서 구분할 수 있다. 기본 호출에는 `tools`, 이름 선택에는 `format`이 들어 있다. 아래 명령은 한 건을 내보내 검사하는 예다. 비교기에 여러 파일을 넘기면 순서대로 검사한다. [트레이스 비교 스크립트](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/check_tool_choice.py)

```sh
# 확인하려는 실행의 ID를 한 줄 입력한다.
read -r TRACE_ID
.venv/bin/langfuse-lite tree "$TRACE_ID" --io --json > choice.json
.venv/bin/python examples/langfuse/check_tool_choice.py choice.json
```

이 검사기는 거절된 제안 뒤에 하위 호출이 없었는지, 답변까지 간 실행에서는 제안한 이름과 실행된 함수가 일치하고 그 출력이 마지막 메시지에 전달됐는지 확인한다. 답변이 맞았는지는 별도 판정이다. 이번 글에서는 와일드카드 표의 셀과 관측된 DNS 이름 배열을 기준으로 답을 읽었다.

## 네 번의 실험에서 달라진 결정

| 편 | 질문에 답하기 전에 내려야 했던 결정 | 트레이스에서 볼 곳 |
| --- | --- | --- |
| [1편 · 단일 호출](/blog/langfuse-first-llm-trace/) | 모델에 어떤 질문과 지시를 보낼까? | generation의 INPUT과 OUTPUT |
| [2편 · RAG](/blog/langfuse-rag-context/) | 찾은 자료 중 무엇을 보낼까? | 검색 OUTPUT과 모델 INPUT |
| [3편 · 고정 워크플로](/blog/langfuse-certificate-workflow/) | 실제 값을 확인하지 못하면 멈출까? | tool의 오류와 후속 generation 개수 |
| 4편 · 도구 선택 | 무엇을 조회할지 모델에 맡겼을 때 앱이 어떤 제안을 실행할까? | 첫 generation의 제안, 실제 tool, 마지막 답변 |

내게 가장 큰 차이는 오답이 났을 때 처음 열어야 할 칸이 바뀐다는 점이었다. 같은 와일드카드 오답이어도 한 번은 모델이 블로그 인증서를 골랐을 때부터 근거가 어긋났고, 다른 한 번은 올바른 표를 전달한 뒤에 답이 틀어졌다. 두 실행을 최종 답변만 보고 분류했다면 같은 문제로 기록했을 것이다.
