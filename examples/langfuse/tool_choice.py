"""Let local Ollama select one of two fixed read-only certificate tools."""

import argparse
import json
from urllib.request import Request, urlopen

from langfuse import Langfuse

from certificate_workflow import HOST, QUESTION as LIVE_QUESTION, inspect_certificate
from first_trace import MODEL, QUESTION as RULE_QUESTION
from rag_trace import retrieve


QUESTIONS = {"rule": RULE_QUESTION, "live": LIVE_QUESTION,
             "article": "블로그의 TLS 글에서 근거를 찾아 답해 주세요. " + RULE_QUESTION}
DESCRIPTIONS = {
    "search_tls_article": "Find the wildcard DNS matching rule in the blog article using the user's original question.",
    "read_blog_certificate": f"Read the current certificate DNS names presented by {HOST}.",
}
TOOLS = [{"type": "function", "function": {
    "name": name, "description": description,
    "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
}} for name, description in DESCRIPTIONS.items()]
SYSTEM = ("질문에 필요한 근거를 얻기 위해 제공된 도구 중 하나를 인자 없이 한 번 호출하세요. "
          "도구 결과가 도착하면 그 근거로 한국어 한 문장으로 답하세요.")
CHOICE_SCHEMA = {"type": "object", "properties": {"tool": {"type": "string", "enum": list(DESCRIPTIONS)}},
                 "required": ["tool"], "additionalProperties": False}


def chat(client, name, messages, *, tools=None, output_format=None):
    options = {"temperature": 0, "num_thread": 2, "num_predict": 128}
    payload = {"model": MODEL, "messages": messages, "stream": False, "think": False, "options": options}
    if tools:
        payload["tools"] = tools
    if output_format:
        payload["format"] = output_format
    with client.start_as_current_observation(
        name=name, as_type="generation", model=MODEL, input=payload,
        model_parameters={**options, "think": False},
    ) as generation:
        req = Request("http://127.0.0.1:11434/api/chat", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=600) as response:
            result = json.load(response)
        generation.update(output=result["message"], metadata={"done_reason": result.get("done_reason")},
                          usage_details={"input": result["prompt_eval_count"], "output": result["eval_count"]})
        return result["message"]


def allowed_tool(message):
    calls = message.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        return None
    function = calls[0].get("function")
    if not isinstance(function, dict) or function.get("arguments") != {}:
        return None
    name = function.get("name")
    return name if isinstance(name, str) and name in DESCRIPTIONS else None


def run(client, question, selection):
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    if selection == "native":
        proposal = chat(client, "choose-tool", messages, tools=TOOLS)
        name = allowed_tool(proposal)
    else:
        instruction = "질문에 알맞은 도구를 하나 골라 tool 필드에 이름을 쓰세요. 도구 설명:\n" + json.dumps(DESCRIPTIONS)
        proposal = chat(client, "choose-tool", [{"role": "system", "content": instruction}, messages[1]],
                        output_format=CHOICE_SCHEMA)
        try:
            choice = json.loads(proposal["content"])
        except (ValueError, TypeError):
            choice = None
        name = choice.get("tool") if isinstance(choice, dict) and set(choice) == {"tool"} else None
        if not isinstance(name, str) or name not in DESCRIPTIONS:
            name = None
    if name is None:
        return {"status": "invalid_choice"}
    tool_input = {"host": HOST} if name == "read_blog_certificate" else {"question": question}
    try:
        with client.start_as_current_observation(name=name, as_type="tool", input=tool_input) as tool:
            facts = inspect_certificate("normal") if name == "read_blog_certificate" else retrieve(question)
            tool.update(output=facts)
    except OSError as error:
        return {"status": "tool_failed", "tool": name, "error": type(error).__name__}
    if not facts or (name == "read_blog_certificate" and not facts["dns_names"]):
        return {"status": "no_evidence", "tool": name}
    evidence = json.dumps(facts, ensure_ascii=False)
    if selection == "native":
        history = [*messages, proposal, {"role": "tool", "tool_name": name, "content": evidence}]
    else:
        history = [{"role": "system", "content": "제공된 조회 결과에 근거해 한국어 한 문장으로 답하세요."},
                   {"role": "user", "content": question + "\n조회 결과\n" + evidence}]
    answer = chat(client, "answer-from-tool", history)
    if answer.get("tool_calls") or not answer.get("content", "").strip():
        return {"status": "no_final_answer", "tool": name}
    return {"status": "answered", "tool": name, "answer": answer["content"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=QUESTIONS)
    parser.add_argument("--selection", choices=("native", "schema"), default="native")
    args = parser.parse_args()
    question = QUESTIONS[args.case]
    client = Langfuse(base_url="http://127.0.0.1:3307", public_key="pk-lf-local", secret_key="sk-lf-local")
    try:
        with client.start_as_current_observation(
            name=f"certificate-agent-{args.case}", as_type="agent", input=question,
        ) as root:
            print("trace_id:", client.get_current_trace_id(), flush=True)
            outcome = run(client, question, args.selection)
            root.update(output=outcome)
            print(json.dumps(outcome, ensure_ascii=False), flush=True)
    finally:
        client.flush()
