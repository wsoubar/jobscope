import argparse
import json
import csv
from collections import Counter
import sys
from pathlib import Path

from jobscope.report import render_report
from jobscope.review import export_review, import_review
from jobscope.rules import extract, key, load_sources


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def score(relations, reference):
    observed = {key(item): item for item in relations}
    expected = {key(item): item for item in reference}
    results = {
        "correct": [observed[k] for k in sorted(observed.keys() & expected.keys())],
        "false": [observed[k] for k in sorted(observed.keys() - expected.keys())],
        "missing": [expected[k] for k in sorted(expected.keys() - observed.keys())],
    }
    return {"counts": {name: len(items) for name, items in results.items()}, **results}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="jobscope", description="Mapa de dependências JobScope")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("map").add_argument("source", type=Path)
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("source", type=Path)
    evaluate.add_argument("--reference", type=Path, required=True)
    for action in ("report", "review-export"):
        commands.add_parser(action).add_argument("map_file", type=Path)
    review = commands.add_parser("review-import")
    review.add_argument("map_file", type=Path)
    review.add_argument("review_file", type=Path)
    review.add_argument("--source", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.action in {"map", "evaluate"}:
            sources = load_sources(args.source)
            if not sources:
                raise ValueError("nenhum arquivo fonte suportado encontrado")
            output = extract(sources)
            if args.action == "evaluate":
                reference = read_json(args.reference)["relations"]
                output["evaluation"] = {
                    "rules": score(output["facts"], reference),
                    "pending_by_reason": dict(sorted(Counter(
                        item["reason"] for item in output["pending"]).items())),
                }
        else:
            output = read_json(args.map_file)
            if output.get("schema_version") != 1:
                raise ValueError("versão de mapa incompatível; gere um mapa com a CLI atual")
            if args.action == "report":
                print(render_report(output))
                return 0
            if args.action == "review-export":
                export_review(output, sys.stdout)
                return 0
            sources = load_sources(args.source)
            with args.review_file.open(encoding="utf-8-sig", newline="") as stream:
                output = import_review(output, stream, sources)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, csv.Error) as error:
        print(f"jobscope: {error}", file=sys.stderr)
        return 1
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
