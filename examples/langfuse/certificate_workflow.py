"""Inspect the blog's verified TLS certificate, then explain its DNS SANs locally."""

import argparse
import json
import socket
import ssl
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from langfuse import Langfuse

from first_trace import MODEL


HOST = "blog.hae02y.me"
QUESTION = f"지금 {HOST} 서버 인증서의 DNS 이름은 무엇인가요?"


def inspect_certificate(mode):
    # An empty trust store makes the negative control fail certificate verification.
    context = (ssl.create_default_context() if mode == "normal"
               else ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    with socket.create_connection((HOST, 443), timeout=8) as tcp:
        with context.wrap_socket(tcp, server_hostname=HOST) as tls:
            names = [value for kind, value in tls.getpeercert().get("subjectAltName", ())
                     if kind == "DNS"]
            return {"host": HOST, "observed_at": datetime.now(timezone.utc).isoformat(),
                    "dns_names": names}


def explain(client, certificate):
    messages = [
        {"role": "system", "content": "인증서 조회 결과에 있는 DNS 이름만 사용해 한국어 한 문장으로 답하세요."},
        {"role": "user", "content": QUESTION + "\n" + json.dumps(certificate, ensure_ascii=False)},
    ]
    options = {"temperature": 0, "num_predict": 128, "num_thread": 2}
    payload = {"model": MODEL, "messages": messages, "options": options,
               "think": False, "stream": False}
    with client.start_as_current_observation(
        name="explain-certificate", as_type="generation", input=messages, model=MODEL,
        model_parameters={**options, "think": False},
    ) as generation:
        request = Request("http://127.0.0.1:11434/api/chat", data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=600) as response:
            result = json.load(response)
        answer = result["message"]["content"]
        generation.update(output=answer, metadata={"done_reason": result.get("done_reason")},
                          usage_details={"input": result["prompt_eval_count"], "output": result["eval_count"]})
        return answer


def run(client, mode):
    with client.start_as_current_observation(name=f"certificate-workflow-{mode}", input=QUESTION) as root:
        print("trace_id:", client.get_current_trace_id(), flush=True)
        try:
            with client.start_as_current_observation(
                name="read-certificate", as_type="tool", input={"host": HOST, "port": 443, "mode": mode},
            ) as tool:
                certificate = inspect_certificate(mode)
                tool.update(output=certificate)
        except OSError as error:
            response = {"status": "lookup_failed", "error_type": type(error).__name__}
        else:
            response = {"status": "observed", "certificate": certificate}
            if certificate["dns_names"]:
                try:
                    response["explanation"] = explain(client, certificate)
                except OSError as error:
                    response.update(status="explanation_failed", error_type=type(error).__name__)
        root.update(output=response)
        print(json.dumps(response, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("normal", "empty-trust"))
    args = parser.parse_args()
    client = Langfuse(base_url="http://127.0.0.1:3307", public_key="pk-lf-local", secret_key="sk-lf-local")
    try:
        run(client, args.mode)
    finally:
        client.flush()
