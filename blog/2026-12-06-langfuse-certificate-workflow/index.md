---
slug: langfuse-certificate-workflow
title: "지금 서버가 보낸 인증서에는 어떤 이름이 있을까?"
description: "Python이 블로그 서버의 TLS 인증서를 확인하고 Ollama가 조회값을 설명하도록 연결했다. Langfuse에서 정상 요청과 검증 실패 요청을 열어, 어느 단계가 사실을 제공하고 어느 단계가 멈추는지 살펴본다."
authors:
  - haeyoung
tags:
  - Langfuse
  - LLM
  - Python
  - TLS
  - Ollama
---

**Langfuse로 읽는 LLM 아키텍처 · 3편**

내 블로그의 인증서에는 `blog.hae02y.me`가 그대로 들어 있을까, 아니면 `*.hae02y.me`가 들어 있을까? 두 이름 모두 이 호스트와 일치할 수 있다. [1편](/blog/langfuse-first-llm-trace/)에서 물었던 와일드카드 규칙을 정확히 알고, [2편](/blog/langfuse-rag-context/)에서처럼 그 규칙이 적힌 표를 찾아도, 서버가 **지금 어느 인증서를 보냈는지**는 여전히 모른다.

그래서 이번에는 Python이 블로그에 TLS 연결을 한 번 열고, 서버가 제시한 인증서의 DNS 이름을 읽었다. 실제로 돌아온 이름은 `blog.hae02y.me` 하나였다. 같은 서버를 상대로 클라이언트의 신뢰 설정만 바꾸자 인증서 검증이 실패했다. 이 두 번째 트레이스에서는 모델 호출 자체가 사라졌다.

## 모델을 부를지 누가 결정하는가

2편에서는 자료를 뺀 조건에서도 모델을 불렀다. 빈 배열을 받은 모델은 없는 출처를 인용했다. 이번에는 “확인할 수 없으면 멈춘다”는 결정을 Python의 분기로 옮겼다. 앱이 먼저 정해진 도구를 실행하고, 검증한 인증서에서 DNS 이름을 얻었을 때만 Ollama를 부른다. 모델에는 도구 목록이나 접속 권한을 주지 않았다.

![인증서 조회 후 DNS 이름을 확인하면 모델이 설명하고, TLS 검증이 실패하면 앱이 오류를 반환하는 두 경로](./workflow-branches.png)

*두 실험에서 실제로 지난 경로다. 대상 호스트, 조회 순서, 실패 때의 동작은 앱 코드에 들어 있다.*

Langfuse에서 부모는 질문 하나를 처리하는 전체 작업이다. 그 아래 `read-certificate`는 실제 TLS 조회를 감싼 **tool**, `explain-certificate`는 Ollama에 메시지를 보낸 **generation**이다. 여기서 `tool`은 관측 항목의 유형이다. 함수를 호출하고 결과를 다음 단계로 건네는 쪽은 Python이다. 이 구분 덕분에 “도구가 동작했는가”와 “모델이 호출됐는가”를 따로 셀 수 있다. [Langfuse 관측 항목 유형](https://langfuse.com/docs/observability/features/observation-types)

## 도구가 책임지는 세 가지 값

대상은 코드에 고정한 `blog.hae02y.me:443`이다. 아래는 정상 조건의 조회 코드다. `create_default_context()`로 신뢰 저장소를 불러오고, `server_hostname`에 접속할 이름을 넘긴다. 이 이름은 TLS 연결에서 서버에 원하는 호스트를 알리는 SNI와 인증서 호스트명 검증에 쓰인다. 핸드셰이크에 성공하면 상대 인증서의 SAN(Subject Alternative Name)에서 유형이 `DNS`인 항목만 읽는다. [Python 3.12 ssl 문서](https://docs.python.org/3.12/library/ssl.html#ssl.SSLContext.wrap_socket) · [RFC 9525의 DNS 이름 일치 규칙](https://www.rfc-editor.org/rfc/rfc9525.html#section-6.3)

```python
context = ssl.create_default_context()
with socket.create_connection((HOST, 443), timeout=8) as tcp:
    with context.wrap_socket(tcp, server_hostname=HOST) as tls:
        names = [value for kind, value in tls.getpeercert().get("subjectAltName", ())
                 if kind == "DNS"]
```

도구가 반환한 값은 세 개였다. `host`는 물어본 대상, `observed_at`은 클라이언트가 인증서를 읽은 시각, `dns_names`는 서버가 제시한 최종 인증서에서 읽은 이름이다. 인증서 만료 시각과 관측 시각은 의미가 다르다. 여기서는 관측 시각만 기록했다.

```json
{
  "host": "blog.hae02y.me",
  "observed_at": "2026-12-06T08:53:09.865756+00:00",
  "dns_names": ["blog.hae02y.me"]
}
```

이 JSON이 답하는 범위는 한국 시간 12월 6일 17시 53분에 **이 클라이언트가 맺은 연결 한 건**이다. 인증서가 갱신되거나 다른 접속 지점에서 다른 인증서를 제시하면 결과가 달라질 수 있다. 조회 대상이 코드에 고정돼 있어 모델 응답이나 사용자 질문이 네트워크 목적지를 바꾸지 않는다. 공개 기록에도 전체 인증서 대신 이 질문에 필요한 필드만 남겼다.

## 성공한 요청에서 모델이 보탠 것

도구가 반환한 JSON을 질문 뒤에 붙여 Ollama에 보냈다. 메시지 배열 하나를 HTTP 요청 본문과 Langfuse generation의 INPUT에 함께 사용했다. 질문에는 이미 호스트 이름이 들어 있다. 따라서 모델이 같은 이름을 답했다는 사실만 보면 실제 조회와 추측을 구분할 수 없다. **tool의 OUTPUT에 있던 시각과 이름 배열이 generation의 INPUT에도 그대로 있는지**가 이번 실험의 확인점이다.

| 정상 실행에서 연 항목 | 저장된 값 |
| --- | --- |
| `read-certificate` OUTPUT | 위의 세 필드. 조회 구간 0.033초 |
| `explain-certificate` INPUT | 시스템 지시 한 개, 질문과 도구 JSON이 들어간 사용자 메시지 한 개 |
| `explain-certificate` OUTPUT | `blog.hae02y.me`. 입력 129토큰, 출력 8토큰, 종료 사유 `stop`. 호출 구간 23.439초 |
| 부모 OUTPUT | `status: observed`, 조회 원본 `certificate`, 모델 문구 `explanation` |

시스템 지시에는 “한국어 한 문장으로 답하세요”라고 썼다. 모델은 도메인만 돌려줬다. 조회값과는 일치하지만 요청한 문장 형식은 지키지 않았다. 더 흥미로운 건 **이 질문은 모델을 부르기 전 이미 답할 수 있었다**는 점이다. 이름 목록이 필요한 화면이라면 `dns_names`를 그대로 표시하면 된다. 이 실행에서는 한 줄 설명을 만들기 위해 약 23초가 더 걸렸다. 단일 실행에서 잰 구간이므로 다른 모델이나 환경의 지연 시간까지 추정할 수는 없다. [실제 두 트레이스의 입력과 출력](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/workflow-traces.json)

## 실패한 요청에는 왜 모델 기록이 없을까?

두 번째 실행에서도 주소와 질문은 같았다. 이번에는 `ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)`로 검증을 켠 클라이언트 컨텍스트를 만들고 신뢰할 CA를 하나도 로드하지 않았다. 그 결과 `read-certificate`는 `SSLCertVerificationError`를 냈다. 이 실험에서 의도적으로 바꾼 것은 클라이언트의 신뢰 저장소다. 이 오류를 블로그 인증서 장애로 해석할 근거는 없다. [Python 클라이언트 컨텍스트와 기본 신뢰 설정](https://docs.python.org/3.12/library/ssl.html#ssl.create_default_context)

| 확인할 곳 | 정상 신뢰 저장소 | 빈 신뢰 저장소 |
| --- | --- | --- |
| 도구 관측 | 성공, DNS 이름 1개 | `ERROR`, 출력 `null` |
| 모델 관측 개수 | 1 | 0 |
| 앱의 결과 | `observed`, 인증서와 설명 | `lookup_failed`, 오류 유형 |

도구 관측 구간 밖에서 Python이 예외를 처리해 부모의 OUTPUT에 `{"status":"lookup_failed","error_type":"SSLCertVerificationError"}`를 남겼다. 1편에서는 처리되지 않은 모델 타임아웃이 부모까지 전파됐다. 여기서는 **자식에 오류가 있어도 부모는 예정된 실패 응답을 반환했다.** 검증 실패 시 앱이 설명 단계를 건너뛰므로 모델 관측이 0개인 것도 예상한 결과다.

실패를 다룰 때는 어떤 일을 다시 해야 하는지가 중요하다. 빈 신뢰 저장소로 같은 요청을 반복해도 신뢰 기준은 생기지 않는다. CA 설정을 바로잡은 뒤 새 연결에서 다시 확인해야 한다. 반대로 인증서를 이미 읽은 뒤 로컬 모델과의 통신만 실패했다면, 예제는 `explanation_failed`와 관측 원본을 함께 반환하도록 작성했다. 같은 관측에 대한 설명만 재시도할 수 있고, **지금 상태를 다시 묻는다면** 새로 조회해 시각도 갱신해야 한다. 이번에 실제로 실행한 실패 조건은 빈 신뢰 저장소 한 가지다.

## 내 환경에서 두 트레이스 비교하기

Python 3.12, 로컬 Ollama의 `qwen3:1.7b`, 인터넷을 통해 블로그의 443 포트에 연결할 수 있는 환경이 필요하다. Ollama를 실행하고 `ollama pull qwen3:1.7b`로 모델을 준비한다. 아래 두 터미널은 저장소 루트에서 연다. 1·2편의 가상환경이 있다면 그대로 써도 된다. [전체 Python 예제](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/certificate_workflow.py) · [고정 의존성](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/requirements.txt)

```sh
# 터미널 1
python3.12 -m venv .venv
.venv/bin/python -m pip install -r examples/langfuse/requirements.txt
DO_NOT_TRACK=1 .venv/bin/langfuse-lite serve --host 127.0.0.1 --port 3307
```

```sh
# 터미널 2
.venv/bin/python examples/langfuse/certificate_workflow.py normal
.venv/bin/python examples/langfuse/certificate_workflow.py empty-trust
# 각 실행이 출력한 trace_id를 normal, empty-trust 순서로 한 줄씩 입력
read -r NORMAL_ID
read -r FAILED_ID
.venv/bin/langfuse-lite tree "$NORMAL_ID" --io --json > normal.json
.venv/bin/langfuse-lite tree "$FAILED_ID" --io --json > empty-trust.json
.venv/bin/python examples/langfuse/check_workflow.py normal.json empty-trust.json
```

비교 스크립트는 부모·자식 관계를 확인하고, 정상 실행에서 도구의 JSON이 모델 메시지와 부모 응답에 그대로 남았는지 대조한다. 실패 실행에서는 도구의 오류와 빈 출력, 모델 관측 0개, 부모의 실패 응답을 확인한다. 모델을 다시 부르지 않고 저장된 트리만으로 검사할 수 있다. [비교 스크립트](https://github.com/hae02y/hae02y-blog/blob/main/examples/langfuse/check_workflow.py)

이제 트레이스에 도구가 등장했지만, “다음에 무엇을 할까?”라는 질문에 답한 쪽은 여전히 앱이다. [마지막 4편에서는 같은 모델에 두 도구를 주고, 질문에 따라 어떤 호출을 제안했는지 확인한다.](/blog/langfuse-agent-tool-choice/)
