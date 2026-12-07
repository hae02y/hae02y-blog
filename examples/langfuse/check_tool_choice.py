"""Compare choice, execution and answer in exported, public lab traces."""

import argparse
import json
from pathlib import Path

from check_workflow import unpack


def inspect(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw["observations"]
    root, = [r for r in rows if r["isRootObservation"] and r["type"] == "AGENT"]
    steps = sorted((r for r in rows if r["parentObservationId"] == root["id"]), key=lambda r: r["startTime"])
    choose = steps[0]
    if len(steps) + 1 != len(rows) or (choose["name"], choose["type"]) != ("choose-tool", "GENERATION"):
        raise ValueError("Unexpected trace structure")
    payload, proposal = unpack(choose["input"]), unpack(choose["output"])
    question, outcome = root["input"], unpack(root["output"])
    if payload["messages"][-1]["content"] != question:
        raise ValueError("Router received a different question")
    if "tools" in payload:
        selection = "native"
        offered = [spec["function"]["name"] for spec in payload["tools"]]
        calls = proposal.get("tool_calls", [])
        function = calls[0]["function"] if len(calls) == 1 else {}
        name = function.get("name") if function.get("arguments") == {} else None
    else:
        selection = "schema"
        offered = payload["format"]["properties"]["tool"]["enum"]
        try:
            choice = json.loads(proposal["content"])
        except (ValueError, TypeError):
            choice = None
        name = choice.get("tool") if isinstance(choice, dict) and set(choice) == {"tool"} else None
    if name not in offered:
        if len(steps) != 1 or outcome != {"status": "invalid_choice"}:
            raise ValueError("Rejected proposal has downstream work")
    elif outcome["status"] in ("tool_failed", "no_evidence"):
        tool, = steps[1:]
        facts = unpack(tool["output"])
        if (tool["type"] != "TOOL" or tool["name"] != name or outcome["tool"] != name
                or (outcome["status"] == "tool_failed" and tool["level"] != "ERROR")
                or (outcome["status"] == "no_evidence" and bool(facts.get("dns_names") if isinstance(facts, dict) else facts))):
            raise ValueError("Tool termination differs from root result")
    else:
        tool, answer = steps[1:]
        history = unpack(answer["input"])["messages"]
        if selection == "native":
            if history[-1]["role"] != "tool" or history[-1]["tool_name"] != name or history[-2] != proposal:
                raise ValueError("Native tool reply does not match proposal")
            evidence = history[-1]["content"]
        else:
            q, evidence = history[-1]["content"].split("\n조회 결과\n", 1)
            if q != question:
                raise ValueError("Final question changed")
        reply = unpack(answer["output"])
        final = ({"status": "no_final_answer", "tool": name} if reply.get("tool_calls") or not reply["content"].strip()
                 else {"status": "answered", "tool": name, "answer": reply["content"]})
        if (tool["name"] != name or tool["type"] != "TOOL" or answer["type"] != "GENERATION"
                or answer["name"] != "answer-from-tool" or json.loads(evidence) != unpack(tool["output"])
                or outcome != final):
            raise ValueError("Executed tool, result or answer differs from recorded messages")
    # Retain the actual public request/response fields, without host metadata.
    observations = []
    for row in steps:
        item = {k: row[k] for k in ("type", "name", "id", "parentObservationId")}
        item.update(input=unpack(row["input"]), output=unpack(row["output"]))
        if row["type"] == "GENERATION":
            item["usage"] = row["usageDetails"]
        observations.append(item)
    return {"trace_id": raw["traceId"], "root_id": root["id"], "selection": selection,
            "question": question, "result": outcome, "observations": observations}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trees", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps([inspect(path) for path in args.trees], indent=2, ensure_ascii=False))
