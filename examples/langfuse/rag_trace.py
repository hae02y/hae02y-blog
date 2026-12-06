"""Compare a retrieved passage with the messages actually sent to local Ollama."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

from langfuse import Langfuse

from first_trace import MODEL, QUESTION


SOURCE = (Path(__file__).resolve().parents[2] / "blog"
          / "2026-11-16-https-tls-certificates" / "index.md")
SYSTEM = ("제공한 자료만 사용해 한국어로 답하세요. 결론과 근거를 한 문장씩 쓰고 "
          "사용한 자료 ID를 인용하세요. 자료가 없으면 ‘근거 부족’이라고만 답하세요.")


def trigrams(text):
    normalized = re.sub(r"\s+|`", "", text.lower())
    return {normalized[i:i + 3] for i in range(len(normalized) - 2)}


def retrieve(question):
    markdown = SOURCE.read_text(encoding="utf-8").split("---", 2)[2]
    markdown = re.sub(r"^```[^\n]*\n.*?^```[^\n]*$", "", markdown, flags=re.M | re.S)
    query = trigrams(question)
    hits = []
    for block in re.split(r"\n\s*\n", markdown):
        passage = block.strip()
        if not passage or passage.startswith(("#", "![")):
            continue
        terms = trigrams(passage)
        overlap = len(query & terms)
        if overlap:
            hits.append({
                "id": hashlib.sha256(passage.encode()).hexdigest()[:12],
                "text": passage, "score": overlap / len(query | terms),
            })
    return sorted(hits, key=lambda hit: -hit["score"])[:1]


def ask(client, mode):
    with client.start_as_current_observation(name=f"certificate-rag-{mode}", input=QUESTION) as root:
        print("trace_id:", client.get_current_trace_id(), flush=True)
        with client.start_as_current_observation(
            name="search-blog", as_type="retriever", input=QUESTION,
        ) as search:
            hits = retrieve(QUESTION)
            search.update(output=hits)
        selected = hits if mode == "include" else []
        passages = [{"id": hit["id"], "text": hit["text"]} for hit in selected]
        messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"질문\n{QUESTION}\n\n자료\n" + json.dumps(passages, ensure_ascii=False)},
        ]
        options = {"temperature": 0, "num_predict": 128, "num_thread": 2}
        payload = {"model": MODEL, "messages": messages, "stream": False, "think": False, "options": options}
        with client.start_as_current_observation(
            name="ollama-chat", as_type="generation", model=MODEL, input=messages,
            model_parameters={**options, "think": False},
        ) as generation:
            request = Request("http://127.0.0.1:11434/api/chat", data=json.dumps(payload).encode(),
                              headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=600) as response:
                result = json.load(response)
            answer = result["message"]["content"]
            generation.update(output=answer, metadata={"done_reason": result.get("done_reason")},
                              usage_details={"input": result["prompt_eval_count"], "output": result["eval_count"]})
        root.update(output=answer)
        print(answer, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("include", "omit"))
    args = parser.parse_args()
    client = Langfuse(base_url="http://127.0.0.1:3307", public_key="pk-lf-local", secret_key="sk-lf-local")
    try:
        ask(client, args.mode)
    finally:
        client.flush()
