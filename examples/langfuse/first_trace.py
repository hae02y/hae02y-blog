"""Record a single local Ollama chat request in Langfuse Lite."""

import json
from urllib.request import Request, urlopen

from langfuse import Langfuse


QUESTION = "인증서의 DNS 이름이 *.example.com 하나뿐이면 example.com에도 유효한가요?"
MODEL = "qwen3:1.7b"


def ask(client: Langfuse) -> None:
    messages = [
        {"role": "system", "content": "TLS 인증서 질문에 한국어 두 문장으로 답하세요."},
        {"role": "user", "content": QUESTION},
    ]
    options = {"temperature": 0, "num_predict": 128, "num_thread": 2}
    payload = {
        "model": MODEL, "messages": messages, "stream": False,
        "think": False, "options": options,
    }
    with client.start_as_current_observation(name="certificate-question", input=QUESTION) as root:
        print("trace_id:", client.get_current_trace_id(), flush=True)
        with client.start_as_current_observation(
            name="ollama-chat", as_type="generation", model=MODEL,
            input=messages, model_parameters={**options, "think": False},
        ) as generation:
            request = Request(
                "http://127.0.0.1:11434/api/chat",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urlopen(request, timeout=600) as response:
                result = json.load(response)
            answer = result["message"]["content"]
            usage = {"input": result["prompt_eval_count"], "output": result["eval_count"]}
            generation.update(output=answer, usage_details=usage,
                              metadata={"done_reason": result.get("done_reason")})
        root.update(output=answer)
        print(answer)


if __name__ == "__main__":
    # Lite requires nonempty SDK credentials and accepts these local placeholders.
    client = Langfuse(
        base_url="http://127.0.0.1:3307",
        public_key="pk-lf-local", secret_key="sk-lf-local",
    )
    try:
        ask(client)
    finally:
        client.flush()
