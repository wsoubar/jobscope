import re
from pathlib import Path

NAME = r"[A-Z0-9][A-Z0-9-]*"
JCL_NAME = r"[A-Z0-9@$#]+"
DATASET = r"[A-Z0-9@$#-]+(?:\.[A-Z0-9@$#-]+)*"


def load_sources(directory):
    return {
        path.relative_to(directory).as_posix(): path.read_text(encoding="utf-8").splitlines()
        for path in sorted(Path(directory).rglob("*"))
        if path.is_file() and path.suffix.lower() in {".cbl", ".cob", ".jcl"}
    }


def evidence(sources, path, line):
    return {"path": path, "start_line": line, "end_line": line,
            "snippet": sources[path][line - 1]}


def relation(origin, destination, kind, method, citations):
    return {"origin": origin, "destination": destination, "type": kind,
            "method": method, "evidence": citations}


def scan_program(lines):
    program = None
    program_line = None
    assignments = {}
    accesses = []
    section = None
    for number, raw in enumerate(lines, 1):
        line = raw.strip().upper()
        match = re.fullmatch(rf"PROGRAM-ID\.\s+({NAME})\.", line)
        if match:
            if program is not None:
                return None
            program, program_line = match[1], number
        if line == "FILE-CONTROL.":
            section = "select"
        elif line == "PROCEDURE DIVISION.":
            section = "procedure"
        elif line.endswith(" DIVISION.") or line.endswith(" SECTION."):
            section = None
        if section == "select":
            match = re.fullmatch(rf"SELECT\s+({NAME})\s+ASSIGN\s+TO\s+({JCL_NAME})\.", line)
            if match:
                assignments.setdefault(match[1], []).append((match[2], number))
        elif section == "procedure":
            match = re.fullmatch(rf"OPEN\s+(INPUT|OUTPUT|I-O|EXTEND)\s+({NAME})\.?", line)
            if match:
                accesses.append((match[1], match[2], number))
    return (program, program_line, assignments, accesses) if program else None


def scan_jcl(lines):
    job = None
    job_line = None
    step = None
    steps = []
    for number, raw in enumerate(lines, 1):
        line = raw.rstrip().upper()
        match = re.fullmatch(rf"//({JCL_NAME})\s+(JOB|EXEC|DD)(?:\s+(.*))?", line)
        if not match:
            if re.match(r"^//\s*EXEC(?:\s|$)", line):
                step = None
            continue
        name, operation, operands = match.groups()
        operands = operands or ""
        if operation == "JOB":
            job, job_line, step = name, number, None
        elif operation == "EXEC":
            step = None
            program = re.fullmatch(rf"PGM\s*=\s*({JCL_NAME})(?:\s*,.*)?", operands)
            if job and program:
                step = (job, job_line, name, program[1], number, {})
                steps.append(step)
        elif step is not None:
            dataset = re.fullmatch(rf"DSN\s*=\s*({DATASET})(?:\s*,.*)?", operands)
            step[5].setdefault(name, []).append((dataset[1] if dataset else None, number))
    return steps


def key(item):
    return tuple(item[field] for field in ("origin", "type", "destination"))


def extract(sources):
    programs = {}
    facts = {}
    for path, lines in sources.items():
        if Path(path).suffix.lower() in {".cbl", ".cob"}:
            parsed = scan_program(lines)
            if parsed:
                name, program_line, assignments, accesses = parsed
                programs.setdefault(name, []).append((path, program_line, assignments, accesses))

    def add(origin, destination, kind, citations):
        item = relation(origin, destination, kind, "rules", citations)
        existing = facts.setdefault(key(item), item)
        if existing is not item:
            existing["evidence"].extend(c for c in citations if c not in existing["evidence"])

    for path, lines in sources.items():
        if Path(path).suffix.lower() != ".jcl":
            continue
        for job, job_line, name, program, number, dds in scan_jcl(lines):
            step = f"step:{job}/{name}"
            execution = [evidence(sources, path, job_line), evidence(sources, path, number)]
            add(step, f"program:{program}", "executes", execution)
            candidates = programs.get(program, [])
            if len(candidates) != 1:
                continue
            program_path, program_line, assignments, accesses = candidates[0]
            for mode, file, open_line in accesses:
                matches = assignments.get(file, [])
                if len(matches) != 1:
                    continue
                dd, select_line = matches[0]
                declarations = dds.get(dd, [])
                if len(declarations) != 1 or declarations[0][0] is None:
                    continue
                dataset, dd_line = declarations[0]
                citations = [*execution, evidence(sources, path, dd_line),
                             evidence(sources, program_path, program_line),
                             evidence(sources, program_path, select_line),
                             evidence(sources, program_path, open_line)]
                if mode in {"INPUT", "I-O"}:
                    add(step, f"dataset:{dataset}", "reads", citations)
                if mode in {"OUTPUT", "I-O", "EXTEND"}:
                    add(step, f"dataset:{dataset}", "writes", citations)
    return [facts[identity] for identity in sorted(facts)]
