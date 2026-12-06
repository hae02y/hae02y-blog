---
slug: langfuse-first-llm-trace
title: "LLM에 질문 하나를 보내면 무슨 일이 일어날까? Langfuse로 첫 요청 따라가기"
description: Python에서 로컬 Ollama에 와일드카드 인증서 질문을 보내고 Langfuse Lite에서 같은 요청을 다시 연다. 모델에 전달한 메시지, 생성 토큰, 호출 시간과 답변의 정확성을 각각 어떻게 확인하는지 살펴본다.
authors:
  - haeyoung
tags:
  - Langfuse
  - LLM
  - Python
  - Ollama
  - Observability
---

**Langfuse로 읽는 LLM 아키텍처 · 1편**

“인증서에 `*.example.com`만 적혀 있어도 `example.com`에 접속할 수 있나요?” 지난 로컬 RAG 실험에서 작은 모델은 이 질문의 근거가 담긴 문단을 받아 보고도 반대로 답했다. 이번에는 검색을 떼고 질문만 보내 봤다. 이렇게 하면 한 가지를 분명하게 볼 수 있다. **내 프로그램이 모델에 실제로 보여 준 것은 무엇인가?** [지난 글의 와일드카드 질문과 실행 결과](/blog/local-rag-ollama/)

이 연재에서는 같은 인증서 질문을 조금씩 바꿔 본다. 오늘은 모델이 아는 범위에서 답하게 한다. 다음에는 내 문서를 찾아 근거를 붙이고, 그다음에는 실제 서버의 인증서를 조회한다. 마지막에는 무엇을 더 조회할지 모델이 고르게 한다. 각 편에서 요청 하나를 끝까지 따라가며 새 구성 요소가 무슨 일을 맡았는지 확인할 예정이다.

## 답변이 오가는 길과 기록이 남는 길

Python 프로그램에는 목적지가 두 곳 있다. 첫 번째는 Ollama의 `POST /api/chat`이다. 질문을 포함한 메시지를 보내면 로컬 모델이 답변을 생성해 돌려준다. 두 번째는 같은 컴퓨터에서 실행한 Langfuse Lite다. Python의 Langfuse SDK가 관찰한 입력·출력·시간을 이쪽으로 전송한다. 모델을 호출하는 주체는 Python이고, 답변이 생성되는 동안의 일을 나중에 다시 볼 수 있게 해 주는 쪽이 Langfuse다.

![Python 앱이 모델 호출은 Ollama로, 실행 기록은 Langfuse Lite로 보내는 두 경로](./two-paths.png)

*모델 응답은 첫 번째 경로로 Python에 돌아온다. 두 번째 경로에서 확인할 것은 그 호출의 기록이 저장됐는지다.*

여기서 **트레이스(trace)**는 한 요청에 속한 작업들을 같은 ID로 묶어 놓은 기록이다. 그 안에서 시간을 잴 작업 하나를 **관측 항목(observation)**으로 남긴다. 이 예제에는 부모와 자식이 하나씩 있다.

| 이름 | 범위 | 이 항목을 열어 확인할 것 |
| --- | --- | --- |
| `certificate-question` | 사용자 질문을 처리하는 전체 작업 | 받은 질문과 사용자에게 돌려준 최종 답변 |
| `ollama-chat` | 부모 안에서 실행한 모델 호출 한 번 | 시스템·사용자 메시지, 모델 이름, 응답, 입출력 토큰 수 |

두 항목에 같은 답변이 보이는 건 의도한 결과다. 이번 앱은 모델 응답을 그대로 반환한다. 훗날 출처를 붙이거나 답변을 보류하는 단계가 생기면, 자식의 생성 결과와 부모의 최종 답변이 달라질 수 있다. [Langfuse의 트레이싱 모델](https://langfuse.com/docs/observability/overview)

## 로컬에서 첫 요청 보내기

실습에는 Ollama, Python 3.12, 공식 Python SDK와 로컬 개발용 **Langfuse Lite**를 사용한다. Lite는 SQLite 파일 하나와 간단한 뷰어를 제공한다. 계정 없이 같은 컴퓨터에서 트레이스를 열어 볼 수 있다. 인증 기능이 없으므로 아래에서는 루프백 주소에만 바인딩하고, 입력에는 공개 예시 도메인만 쓴다. [Langfuse Lite 사용법과 지원 범위](https://langfuse.com/docs/langfuse-lite)

먼저 Ollama 서버를 실행하고 `ollama pull qwen3:1.7b`로 모델을 준비한다. 아래 명령은 이 블로그 저장소의 루트에서 실행한다. 첫 터미널의 뷰어를 켜 둔 뒤, 두 번째 터미널을 **같은 디렉터리**에서 연다. Lite의 기본 데이터 파일 위치가 현재 디렉터리를 기준으로 정해지기 때문이다. [예제 코드와 의존성](https://github.com/hae02y/hae02y-blog/tree/main/examples/langfuse)

```sh
# 터미널 1 — 로컬 뷰어
python3.12 -m venv .venv
.venv/bin/python -m pip install -r examples/langfuse/requirements.txt
DO_NOT_TRACK=1 .venv/bin/langfuse-lite serve --host 127.0.0.1 --port 3307
```

```sh
# 터미널 2 — 질문 한 건 실행
.venv/bin/python examples/langfuse/first_trace.py
# 다음 줄을 실행한 뒤, 출력된 trace_id 값만 붙여 넣고 Enter
read -r TRACE_ID
.venv/bin/langfuse-lite tree "$TRACE_ID" --io
```

모델 요청에는 `system`과 `user` 메시지 두 개만 들어간다. `stream: false`로 완성된 응답 하나를 받고, `think: false`로 설정했다. 입력과 출력 토큰 수는 Ollama가 응답에 넣은 `prompt_eval_count`와 `eval_count`를 사용한다. 아래는 실행 파일에서 HTTP 요청 생성을 생략하고 **무엇을 어느 범위에 기록하는지** 드러낸 발췌다. [전체 Python 파일](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/first_trace.py) · [Ollama Chat API](https://docs.ollama.com/api/chat)

```python
with client.start_as_current_observation(name="certificate-question", input=QUESTION) as root:
    with client.start_as_current_observation(
        name="ollama-chat", as_type="generation", model=MODEL,
        input=messages, model_parameters={**options, "think": False},
    ) as generation:
        # 앞에서 만든 Ollama POST 요청을 이 구간에서 딱 한 번 보낸다.
        with urlopen(request, timeout=600) as response:
            result = json.load(response)
        answer = result["message"]["content"]
        usage = {"input": result["prompt_eval_count"], "output": result["eval_count"]}
        generation.update(output=answer, usage_details=usage)
    root.update(output=answer)
```

자식 관측 구간을 부모의 `with` 블록 안에서 열면 같은 트레이스에 부모·자식 관계가 생긴다. `as_type="generation"`은 이 구간이 모델 호출임을 표시한다. 임의의 HTTP 요청 본문을 SDK가 알아서 해석하는 구성은 아니므로, 보낸 메시지와 받은 답변·토큰 수를 코드에서 직접 기록한다. 짧게 실행되고 종료되는 CLI라 마지막에는 `finally`에서 `client.flush()`를 호출해 대기 중인 기록을 전송한다.

## 트레이스 한 건을 읽는 순서

2026년 12월 3일, Python 3.12.13과 Langfuse SDK 5.3.0, Lite 0.1.1을 사용했다. 모델은 Docker 안의 Ollama 0.40.16에서 CPU로 실행한 `qwen3:1.7b`다. 아래는 두 번째 실행을 마친 뒤 로컬 뷰어에서 직접 연 화면이다.

![Langfuse Lite에서 성공한 요청을 열고 ollama-chat을 선택한 화면. 같은 트레이스에 부모와 자식이 있으며 입력 61토큰, 출력 94토큰이 기록돼 있다.](./trace-viewer.png)

*왼쪽의 두 행은 별개의 실행이다. 오른쪽의 두 막대는 선택한 실행 하나에 속한다. 실패 횟수와 모델 호출 횟수를 읽을 때 이 차이가 중요하다.*

1. **질문과 모델 입력을 대조한다.** 브라우저에서 `http://127.0.0.1:3307`을 열고 **Observations → certificate-question → ollama-chat** 순서로 들어간다. 부모의 입력은 사용자 질문 한 줄이다. 자식의 INPUT에는 그 질문 앞에 “TLS 인증서 질문에 한국어 두 문장으로 답하세요.”라는 시스템 지시가 한 줄 더 있다. 블로그 본문이나 검색 결과는 어디에도 없다.
2. **막대가 겹치는지 본다.** 성공한 실행의 부모는 54.213초, 자식은 54.205초였다. 부모 시간 안에 자식 시간이 포함되므로 두 숫자를 더하면 같은 시간을 중복 계산한다. 이 예제에서는 거의 전부가 Ollama에 HTTP 요청을 보내고 응답을 읽는 구간에서 흘렀다. 그 안의 순수 추론 시간이나 첫 토큰까지의 시간은 이 측정만으로 나눌 수 없다.
3. **모델이 돌려준 값을 확인한다.** 자식의 usage는 입력 61토큰, 출력 94토큰, 합계 155토큰이다. 출력 상한은 128이었고 종료 사유는 `stop`이었다. 따라서 아래 답변이 이상한 이유를 출력 길이 제한에서 찾을 근거는 없다. 이 로컬 실행에는 가격 정보를 넣지 않아 비용도 계산되지 않았다. [두 트레이스에서 추출한 실제 필드](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/sample-traces.json)

## 답이 맞았는지는 따로 확인한다

모델은 “example.com에도 유효한 인증서는 될 수 없습니다”라고 답했다. 여기까지는 질문의 조건과 맞는다. 그런데 그 이유로 “\*.example.com은 예외적으로 예상하지 않는 DNS 이름을 의미하기 때문입니다”라고 설명했다. 이어서 “example.com에 유효한 인증서는 일반적으로 불가능합니다”라고 범위를 넓혔다. 시스템 메시지에서 요구한 두 문장도 넘겼다.

판정 기준을 적어 보면 어디가 틀렸는지 분명해진다. TLS에서 DNS 이름을 대조할 때 `*`는 맨 왼쪽 레이블 하나와 일치할 수 있다. 따라서 `*.example.com`은 `www.example.com`과 이름이 일치하고, `example.com`이나 `a.b.example.com`과는 일치하지 않는다. 인증서에 `example.com`이라는 DNS 이름도 별도로 들어 있다면 루트 도메인과 일치할 수 있다. 이 질문에 대한 판정은 **첫 결론은 맞고, 이유와 마지막 일반화는 틀렸다**다. [RFC 9525 §6.3, DNS 이름 일치 규칙](https://www.rfc-editor.org/rfc/rfc9525.html#section-6.3)

이 차이가 이 실험에서 가장 흥미로웠다. 뷰어에 찍힌 정상 종료는 앱이 답변을 받았다는 증거다. 답변이 TLS 규칙을 정확히 설명했다는 평가는 원문 규칙과 사람이 대조해 내렸다. 그리고 INPUT을 펼쳐 봤기 때문에, 이번 오답을 분석할 때 검색기나 잘못된 검색 문서를 의심할 필요가 없었다.

## 어디까지 성공했는지 확인하기

첫 번째 실행에서는 답변 한 줄도 받지 못했다. HTTP 읽기 제한 180초를 넘겨 Python에서 `TimeoutError`가 발생했다. 그런데 뷰어에는 트레이스가 남았고, 그 옆에는 **2 errors**가 표시됐다. 트리를 열자 모델 호출 한 건에서 난 예외가 부모 작업까지 전달돼 두 관측 항목 모두에 같은 오류가 기록된 것이 보였다. 실패한 자식의 출력은 `null`, 토큰 사용량은 빈 객체였다. 이를 “0토큰을 사용했다”로 집계하면 응답을 받기 전까지 모델이 한 일을 놓친다.

두 번째에는 HTTP 제한을 600초로 늘리고, 출력 상한을 256에서 128로 낮췄으며 CPU 스레드를 2개로 지정했다. 새 요청은 약 54초 만에 정상 종료됐다. 같은 모델로 설정을 여러 개 바꾼 두 번의 실행이라, 어느 설정이 시간을 얼마나 줄였는지는 판단할 수 없다.

| 실행 중 마주친 상황 | 먼저 확인할 곳 |
| --- | --- |
| CLI에 trace ID가 출력됐지만 뷰어가 비어 있다 | ID는 요청 시작 시점에 만들어진다. 관측 구간이 끝났는지, 종료 시 `flush()`가 실행됐는지, 앱과 뷰어가 같은 포트를 쓰는지 확인한다. |
| 뷰어에는 보이는데 `tree`에서 찾을 수 없다 | 실습 CLI가 읽는 `.langfuse/lite.db`가 서버가 시작될 때 표시한 데이터 파일과 같은지 확인한다. |
| 하위 모델 호출과 부모가 함께 오류로 표시된다 | 자식의 오류 메시지를 먼저 읽고 실제 generation 개수를 센다. 재실행하면 새 trace ID가 생기므로 이전 실행과 구분할 수 있다. |
| 호출은 성공했는데 답이 이상하다 | 자식 INPUT에 무엇을 보냈는지 확인하고 OUTPUT을 검증 기준과 대조한다. 기록 전송만 실패했다면 같은 모델 요청을 반복하기 전에 관측 서버 연결부터 확인한다. |

실습을 마치면 첫 터미널에서 `Ctrl+C`로 뷰어를 닫는다. 입력과 답변은 로컬 DB에 남는다. Cloud나 자체 호스팅으로 옮길 때는 대상 프로젝트의 주소와 키를 설정하고, 전송할 메시지에서 개인정보와 비밀값을 걸러야 한다. 이 글에서 실행하고 화면을 확인한 대상은 로컬 Lite다.

## 다음 질문은 근거가 어디서 왔느냐다

첫 편에서 확인한 것은 한 번의 모델 호출이 받은 메시지와 돌려준 답변이다. 다음 편에서는 질문을 조금 바꿔 보려고 한다. **“내 블로그에서 이 규칙을 설명하는 문장을 찾아서 답해 줄래?”** 그러면 트레이스에서 처음으로 모델 호출 앞에 검색 단계가 생긴다. 검색 결과의 원문이 모델 요청에도 들어갔는지, 같은 트레이스의 INPUT에서 대조할 수 있다. [2편에서 검색 결과와 실제 모델 입력 비교하기](/blog/langfuse-rag-context/)
