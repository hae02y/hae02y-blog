"""Check the successful and failed TLS workflow trees exported by Langfuse Lite."""

import argparse
import json
from pathlib import Path


def unpack(value):
    if isinstance(value, str) and value.startswith(("{", "[")):
        return json.loads(value)
    return value


def inspect(path, mode):
    tree = json.loads(path.read_text(encoding="utf-8"))
    rows = tree["observations"]
    root, = [row for row in rows if row["isRootObservation"]]
    children = [row for row in rows if row["parentObservationId"] == root["id"]]
    expected = ["GENERATION", "TOOL"] if mode == "normal" else ["TOOL"]
    if (root["name"] != f"certificate-workflow-{mode}" or len(rows) != len(children) + 1
            or sorted(row["type"] for row in children) != expected):
        raise ValueError(f"{mode}: unexpected trace structure")
    tool, = [row for row in children if row["type"] == "TOOL"]
    response = unpack(root["output"])
    if mode == "normal":
        generation, = [row for row in children if row["type"] == "GENERATION"]
        question, facts = unpack(generation["input"])[1]["content"].split("\n", 1)
        if (question != root["input"] or json.loads(facts) != unpack(tool["output"])
                or json.loads(facts) != response["certificate"] or response["status"] != "observed"
                or generation["output"] != response["explanation"]):
            raise ValueError("Tool output, model input and user response disagree")
    elif (tool["level"] != "ERROR" or tool["output"] is not None or
          response != {"status": "lookup_failed", "error_type": "SSLCertVerificationError"}):
        raise ValueError("Expected a handled certificate verification error")
    # Export only the public fields used in the article.
    observations = []
    for row in [root, *sorted(children, key=lambda item: item["startTime"])]:
        entry = {key: row[key] for key in ("id", "parentObservationId", "type", "name", "level", "latency")}
        entry.update(input=unpack(row["input"]), output=unpack(row["output"]))
        if row["type"] == "GENERATION":
            entry.update(model=row["model"], usage=row["usageDetails"], done_reason=row["metadata"]["done_reason"])
        if row["level"] == "ERROR":
            entry["error"] = row["statusMessage"]
        observations.append(entry)
    return {"mode": mode, "trace_id": tree["traceId"], "observations": observations}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("normal", type=Path)
    parser.add_argument("empty_trust", type=Path)
    args = parser.parse_args()
    runs = [inspect(args.normal, "normal"), inspect(args.empty_trust, "empty-trust")]
    print(json.dumps(runs, ensure_ascii=False, indent=2))
