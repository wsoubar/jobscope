import argparse
import json
import subprocess
import sys
from pathlib import Path

from jobscope.assisted import run_adapter, validate_suggestions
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
    parser.add_argument("action", choices=["map", "evaluate"])
    parser.add_argument("source", type=Path)
    parser.add_argument("--reference", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--simulation", type=Path)
    modes.add_argument("--model-command", help="comando do adaptador JSON, sem shell")
    args = parser.parse_args(argv)
    if args.action == "evaluate" and not (args.reference and (args.simulation or args.model_command)):
        parser.error("evaluate requer --reference e um modo assistido")
    try:
        sources = load_sources(args.source)
        if not sources:
            raise ValueError("nenhum arquivo .jcl, .cbl ou .cob encontrado")
        facts = extract(sources)
        suggestions, rejected = [], []
        mode = "disabled"
        if args.simulation or args.model_command:
            mode = "simulated" if args.simulation else "model_adapter"
            payload = (read_json(args.simulation) if args.simulation else
                       run_adapter(args.model_command, sources, facts))
            suggestions, rejected = validate_suggestions(payload, sources, facts, mode)
        output = {"assistance": mode, "facts": facts, "suggestions": suggestions,
                  "rejected_suggestions": rejected}
        if args.action == "evaluate":
            reference = read_json(args.reference)["relations"]
            output["evaluation"] = {
                "rules": score(facts, reference),
                "rules_with_suggestions": score(facts + suggestions, reference),
                "invalid_evidence_count": sum(
                    item["category"] == "invalid_evidence" for item in rejected),
            }
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as error:
        if isinstance(error, subprocess.CalledProcessError):
            print(f"jobscope: adaptador terminou com código {error.returncode}", file=sys.stderr)
        elif isinstance(error, subprocess.TimeoutExpired):
            print("jobscope: adaptador excedeu 120 segundos", file=sys.stderr)
        else:
            print(f"jobscope: {error}", file=sys.stderr)
        return 1
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
