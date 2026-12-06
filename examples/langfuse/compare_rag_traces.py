"""Compare an include/omit pair exported by langfuse-lite tree --io --json."""

import argparse
import json
from pathlib import Path


def read_run(path, mode):
    tree = json.loads(path.read_text(encoding="utf-8"))
    observations = tree["observations"]
    root, = [row for row in observations if row["name"] == f"certificate-rag-{mode}"]
    children = [row for row in observations if row["parentObservationId"] == root["id"]]
    search, = [row for row in children if row["type"] == "RETRIEVER"]
    generation, = [row for row in children if row["type"] == "GENERATION"]
    messages = json.loads(generation["input"])
    question, raw_passages = messages[1]["content"].split("\n\n자료\n", 1)
    if question != "질문\n" + search["input"] or generation["output"] != root["output"]:
        raise ValueError(f"{mode}: question or final answer differs between observations")
    # Select public experiment fields. Do not copy SDK or host metadata.
    return {
        "mode": mode, "trace_id": tree["traceId"], "question": search["input"],
        "retrieved": json.loads(search["output"]), "model": generation["model"],
        "parameters": generation["modelParameters"], "messages": messages,
        "submitted": json.loads(raw_passages), "answer": generation["output"],
        "usage": generation["usageDetails"], "done_reason": generation["metadata"]["done_reason"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("include", type=Path)
    parser.add_argument("omit", type=Path)
    args = parser.parse_args()
    included = read_run(args.include, "include")
    omitted = read_run(args.omit, "omit")
    for key in ("question", "retrieved", "model", "parameters"):
        if included[key] != omitted[key]:
            raise ValueError(f"Runs differ in {key}")
    if included["messages"][0] != omitted["messages"][0]:
        raise ValueError("System instructions differ")
    hits = included["retrieved"]
    expected = [{"id": hit["id"], "text": hit["text"]} for hit in hits]
    if len(hits) != 1 or included["submitted"] != expected or omitted["submitted"] != []:
        raise ValueError("Unexpected retrieved or submitted passages")
    print(json.dumps([included, omitted], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
