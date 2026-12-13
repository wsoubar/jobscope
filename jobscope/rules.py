import re
from hashlib import sha256
from pathlib import Path

NAME = r"[A-Z0-9][A-Z0-9-]*"
JCL_NAME = r"[A-Z0-9@$#]+"
DATASET = r"[A-Z0-9@$#-]+(?:\.[A-Z0-9@$#-]+)*"


def load_sources(directory):
    directory = Path(directory).resolve()
    return {
        path.relative_to(directory).as_posix(): path.read_text(encoding="utf-8").splitlines()
        for path in sorted(Path(directory).rglob("*"))
        if path.is_file() and path.resolve().is_relative_to(directory)
        and path.suffix.lower() in {".cbl", ".cob", ".jcl", ".cpy"}
    }


def evidence(sources, path, line, end=None):
    end = line if end is None else end
    return {"path": path, "start_line": line, "end_line": end,
            "snippet": "\n".join(sources[path][line - 1:end])}


def stable_id(prefix, *parts):
    digest = sha256("\0".join(parts).encode()).hexdigest()[:24]
    return f"{prefix}:{digest}"


def relation(origin, destination, kind, method, citations):
    return {"origin": origin, "destination": destination, "type": kind,
            "method": method, "evidence": citations}


def scan_program(lines):
    program = None
    program_line = None
    assignments = {}
    accesses = []
    unsupported = []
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
        elif line.endswith(" DIVISION.") or (section != "procedure" and line.endswith(" SECTION.")):
            section = None
        if section == "select":
            match = re.fullmatch(rf"SELECT\s+({NAME})\s+ASSIGN\s+TO\s+({JCL_NAME})\.", line)
            if match:
                assignments.setdefault(match[1], []).append((match[2], number))
        elif section == "procedure":
            match = re.fullmatch(rf"OPEN\s+(INPUT|OUTPUT|I-O|EXTEND)\s+({NAME})\.?", line)
            if match:
                accesses.append((match[1], match[2], number))
            elif re.match(r"OPEN(?:\s|$)", line):
                unsupported.append(number)
    return (program, program_line, assignments, accesses, unsupported) if program else None


def jcl_statements(lines):
    number = 0
    while number < len(lines):
        raw = lines[number].rstrip()
        start = number + 1
        number += 1
        match = re.fullmatch(rf"//({JCL_NAME})?\s+(JOB|EXEC|DD)(?:\s+(.*))?", raw, re.I)
        if not match:
            continue
        name, operation, operands = match.groups()
        operands = (operands or "").upper()
        while operands.endswith(",") and number < len(lines):
            continuation = re.fullmatch(r"//\s+(\S.*)", lines[number].rstrip())
            if not continuation or re.match(r"(?:JOB|EXEC|DD)(?:\s|$)", continuation[1], re.I):
                break
            operands += continuation[1].upper()
            number += 1
        if operation.upper() == "DD" and operands == "*":
            while number < len(lines) and not lines[number].startswith(("//", "/*")):
                number += 1
            if number < len(lines) and lines[number].rstrip() == "/*":
                number += 1
        yield name.upper() if name else None, operation.upper(), operands, start, number


def key(item):
    return tuple(item[field] for field in ("origin", "type", "destination"))


def scan_jcl(sources, path):
    jobs = []
    job = None
    step = None
    for name, operation, operands, start, end in jcl_statements(sources[path]):
        citation = evidence(sources, path, start, end)
        if operation == "JOB" and name:
            job = {"id": f"job:{name}", "evidence": [citation], "steps": []}
            jobs.append(job)
            step = None
        elif operation == "EXEC":
            if job is None:
                job = {"id": f"job:@{path}", "evidence": [], "steps": []}
                jobs.append(job)
            job_name = job["id"].removeprefix("job:")
            program = re.fullmatch(rf"PGM\s*=\s*({JCL_NAME})(?:\s*,.*)?", operands)
            proc = re.fullmatch(rf"(?:PROC\s*=\s*)?({JCL_NAME})(?:\s*,.*)?", operands)
            condition = re.search(r"(?:^|,)\s*COND\s*=\s*(\([^()]*\)|EVEN|ONLY)(?=\s*(?:,|$))", operands)
            step = {
                "id": f"step:{job_name}/{name or f'@{start}'}",
                "program": program[1] if program else None,
                "proc": proc[1] if proc else None,
                "condition": {"expression": condition[1], "evidence": [citation]} if condition else None,
                "evidence": [*job["evidence"], citation],
                "dds": [],
            }
            job["steps"].append(step)
        elif operation == "DD" and step is not None:
            dataset = re.fullmatch(rf"DSN\s*=\s*({DATASET}(?:\([+-]?\d+\))?)(?:\s*,.*)?", operands)
            if name:
                step["dds"].append({"name": name, "dataset": dataset[1] if dataset else None,
                                    "evidence": [citation]})
            elif step["dds"]:
                step["dds"][-1]["concatenated"] = True
                step["dds"][-1]["evidence"].append(citation)
    return jobs


def extract(sources):
    programs = {}
    facts = {}
    pending = {}
    for path, lines in sources.items():
        if Path(path).suffix.lower() in {".cbl", ".cob"}:
            parsed = scan_program(lines)
            if parsed:
                name, program_line, assignments, accesses, unsupported = parsed
                programs.setdefault(name, []).append((path, program_line, assignments, accesses, unsupported))

    def add(origin, destination, kind, citations):
        item = relation(origin, destination, kind, "rules", citations)
        identity = key(item)
        item["id"] = stable_id("relation", *identity)
        existing = facts.setdefault(identity, item)
        if existing is not item:
            existing["evidence"].extend(c for c in citations if c not in existing["evidence"])

    def issue(step, reason, subject, question, citations, destination=None):
        identity = stable_id("pending", step, reason, subject)
        entry = pending.setdefault(identity, {
            "id": identity, "origin": step, "destination": destination,
            "reason": reason, "subject": subject, "question": question, "evidence": [],
        })
        entry["evidence"].extend(c for c in citations if c not in entry["evidence"])

    jobs = [job for path in sorted(sources) if Path(path).suffix.lower() == ".jcl"
            for job in scan_jcl(sources, path)]
    seen_jobs = set()
    seen_steps = set()
    for job in jobs:
        if job["id"] in seen_jobs:
            raise ValueError(f"job duplicado: {job['id']}")
        seen_jobs.add(job["id"])
        for step in job["steps"]:
            origin, program, proc = step["id"], step["program"], step["proc"]
            if origin in seen_steps:
                raise ValueError(f"etapa duplicada: {origin}")
            seen_steps.add(origin)
            execution = step["evidence"]
            if not program:
                if proc:
                    issue(origin, "proc_unexpanded", proc, "Quais programas e DDs a PROC declara?",
                          execution, f"proc:{proc}")
                else:
                    issue(origin, "unsupported_exec", "", "Qual é o alvo deste EXEC?", execution)
                continue
            destination = f"program:{program}"
            add(origin, destination, "executes", execution)
            candidates = programs.get(program, [])
            controls = [c for dd in step["dds"] if dd["name"] == "SYSIN"
                        for c in dd["evidence"] if c["end_line"] > c["start_line"]]
            if controls:
                issue(origin, "control_cards_uninterpreted", program,
                      "Quais campos e condições os cartões de controle usam?", [*execution, *controls])
            if len(candidates) != 1:
                reason = "source_missing" if not candidates else "program_ambiguous"
                issue(origin, reason, program, "Qual fonte COBOL descreve as dependências deste programa?",
                      execution, destination)
                continue
            program_path, program_line, assignments, accesses, unsupported = candidates[0]
            if unsupported:
                issue(origin, "unsupported_open", program, "Quais arquivos e modos este OPEN declara?",
                      [*execution, *(evidence(sources, program_path, n) for n in unsupported)])
            for mode, file, open_line in accesses:
                citations = [*execution, evidence(sources, program_path, program_line),
                             evidence(sources, program_path, open_line)]
                matches = assignments.get(file, [])
                citations.extend(evidence(sources, program_path, line) for _, line in matches)
                if len(matches) != 1:
                    issue(origin, "select_unresolved", file, "A qual DD este arquivo COBOL se vincula?",
                          citations)
                    continue
                dd, _ = matches[0]
                declarations = [item for item in step["dds"] if item["name"] == dd]
                citations.extend(c for item in declarations for c in item["evidence"])
                if len(declarations) != 1 or declarations[0].get("concatenated"):
                    reason = "dd_missing" if not declarations else "dd_ambiguous"
                    issue(origin, reason, dd, "Quais datasets correspondem a este DD?", citations)
                    continue
                dataset = declarations[0]["dataset"]
                if dataset is None:
                    issue(origin, "unsupported_dd", dd, "Qual recurso está associado a este DD?", citations)
                    continue
                if mode in {"INPUT", "I-O"}:
                    add(origin, f"dataset:{dataset}", "reads", citations)
                if mode in {"OUTPUT", "I-O", "EXTEND"}:
                    add(origin, f"dataset:{dataset}", "writes", citations)

    return {"schema_version": 1, "jobs": jobs, "facts": [facts[k] for k in sorted(facts)],
            "pending": list(pending.values())}
