import csv
import json

from jobscope.rules import evidence, key, relation, stable_id

FIELDS = ("id", "item", "origin", "type", "destination", "question", "evidence",
          "decision", "justification", "new_origin", "new_type", "new_destination",
          "extra_evidence")
DECISIONS = {"confirmed", "qualified", "corrected", "contradicted", "insufficient", "added"}
TYPES = {"executes": "program:", "reads": "dataset:", "writes": "dataset:", "feeds": "step:"}


def items_for_review(mapping):
    return {item["id"]: item for item in mapping["facts"] + mapping["pending"]}


def export_review(mapping, stream):
    writer = csv.DictWriter(stream, FIELDS)
    writer.writeheader()
    for item in items_for_review(mapping).values():
        writer.writerow({
            "id": item["id"], "item": "relation" if "type" in item else "pending",
            "origin": item["origin"], "type": item.get("type"), "destination": item["destination"],
            "question": item.get("question", "A evidência sustenta a relação e seu alcance?"),
            "evidence": json.dumps(item["evidence"], ensure_ascii=False),
        })
    writer.writerow({"item": "new", "question": "Linha opcional para acrescentar uma relação ou anotação."})


def checked_evidence(citations, sources):
    if not isinstance(citations, list):
        raise ValueError("extra_evidence deve ser uma lista JSON")
    checked = []
    for citation in citations:
        if not isinstance(citation, dict):
            raise ValueError("referência deve ser um objeto JSON")
        path = citation.get("path")
        start, end = citation.get("start_line"), citation.get("end_line")
        if not isinstance(path, str) or path not in sources:
            raise ValueError(f"caminho de evidência inválido: {path!r}")
        if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(sources[path]):
            raise ValueError(f"intervalo de evidência inválido: {path}:{start}-{end}")
        actual = evidence(sources, path, start, end)
        if "snippet" in citation and actual["snippet"] != citation["snippet"]:
            raise ValueError(f"trecho divergente: {path}:{start}-{end}")
        if actual not in checked:
            checked.append(actual)
    return checked


def reviewed_relation(row, citations, steps):
    origin, kind, destination = (row[name].strip() for name in
                                 ("new_origin", "new_type", "new_destination"))
    prefix = TYPES.get(kind)
    if origin not in steps or not prefix or not destination.startswith(prefix) or destination == prefix:
        raise ValueError("origem, tipo ou destino da relação revisada inválidos")
    if kind == "feeds" and destination not in steps:
        raise ValueError("etapa de destino da relação feeds deve existir")
    if not citations:
        raise ValueError("a relação revisada requer evidência")
    result = relation(origin, destination, kind, "human_review", citations)
    return dict(result, id=stable_id("relation", *key(result)))


def import_review(mapping, stream, sources):
    reader = csv.DictReader(stream, strict=True)
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError("cabeçalho CSV incompatível com review-export")
    known = items_for_review(mapping)
    steps = {step["id"] for job in mapping["jobs"] for step in job["steps"]}
    original = {item["id"]: item for item in mapping["facts"]}
    decisions = {}
    additions = {}
    removed = set()
    seen = set()
    for row in reader:
        try:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("número de colunas inválido")
            item_id, decision = row["id"].strip(), row["decision"].strip()
            item = known.get(item_id)
            if item_id:
                if item is None or item_id in seen:
                    raise ValueError(f"identificador desconhecido ou duplicado: {item_id}")
                seen.add(item_id)
            elif row["item"] != "new":
                raise ValueError("identificador obrigatório para um item existente")
            if not decision:
                continue
            justification = row["justification"].strip()
            if decision not in DECISIONS or not justification:
                raise ValueError("decisão inválida ou justificativa ausente")
            if (decision == "added") != (item is None):
                raise ValueError("added deve ser usado em linha nova sem identificador")
            extra = checked_evidence(json.loads(row["extra_evidence"] or "[]"), sources)
            if item and json.loads(row["evidence"]) != item["evidence"]:
                raise ValueError("evidência original modificada no CSV")
            base = checked_evidence(item["evidence"], sources) if item else []
            citations = base + [entry for entry in extra if entry not in base]
            review = {"decision": decision, "justification": justification, "evidence": citations}
            has_relation = any(row[field].strip() for field in
                               ("new_origin", "new_type", "new_destination"))
            if decision == "corrected" or (decision == "added" and has_relation):
                replacement = reviewed_relation(row, citations, steps)
                new_id = replacement["id"]
                if new_id in additions or (new_id in original and new_id != item_id):
                    raise ValueError(f"relação revisada duplicada: {new_id}")
                additions[new_id] = replacement
                review["relation_id"] = new_id
            elif has_relation:
                raise ValueError("preencha os campos new_* somente em corrected ou added")
            elif decision == "added" and not citations:
                raise ValueError("uma anotação nova requer evidência")
            if not item_id:
                item_id = stable_id("review", review.get("relation_id", ""), justification,
                                    json.dumps(citations, sort_keys=True))
            if item_id in decisions:
                raise ValueError(f"revisão duplicada: {item_id}")
            decisions[item_id] = dict(review, item_id=item_id)
            if item_id in original and decision in {"corrected", "contradicted"}:
                removed.add(item_id)
        except (ValueError, TypeError) as error:
            raise ValueError(f"CSV linha {reader.line_num}: {error}") from error
    effective = {item_id: item for item_id, item in original.items() if item_id not in removed}
    effective.update(additions)
    return {**mapping, "reviews": list(decisions.values()), "reviewed_relations": list(effective.values())}
