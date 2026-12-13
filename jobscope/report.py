from html import escape


def label(value):
    return (escape(str(value or "—")).replace("|", "&#124;").replace("`", "&#96;")
            .replace("[", "&#91;").replace("]", "&#93;").replace("\n", " "))


def mermaid_label(value):
    return escape(value, quote=True).replace("&quot;", "#quot;")


def citations(item):
    return ", ".join(label(f"{entry['path']}:{entry['start_line']}-{entry['end_line']}")
                     for entry in item["evidence"]) or "—"


def diagram(steps, relations, pending):
    nodes = {}
    lines = ["```mermaid", "flowchart LR"]

    def node(identity):
        if identity not in nodes:
            name = f"n{len(nodes) + 1}"
            nodes[identity] = name
            lines.append(f'    {name}["{mermaid_label(identity)}"]')
        return nodes[identity]

    for step in steps:
        node(step["id"])
    for relation in relations:
        kind = relation["type"]
        if kind == "executes":
            continue
        origin, destination = relation["origin"], relation["destination"]
        if kind == "reads":
            origin, destination = destination, origin
        title = {"reads": "leitura", "writes": "gravação", "feeds": "fluxo"}[kind]
        lines.append(f"    {node(origin)} -->|{title}| {node(destination)}")
    for item in pending:
        if item["destination"]:
            lines.append(f"    {node(item['origin'])} -. {item['reason']} .-> {node(item['destination'])}")
    lines.append("```")
    return "\n".join(lines)


OPEN_DECISIONS = {None, "insufficient"}


def render_report(mapping):
    relations = mapping.get("reviewed_relations", mapping["facts"])
    reviews = {review["item_id"]: review for review in mapping.get("reviews", [])}
    original = {item["id"]: item for item in mapping["facts"] + mapping["pending"]}
    effective = {item["id"]: item for item in relations}
    parts = ["# Mapa de dependências JobScope",
             "As relações descrevem declarações e evidências estáticas das fontes analisadas."]
    for job in mapping["jobs"]:
        steps = job["steps"]
        ids = {step["id"] for step in steps}
        job_relations = [item for item in relations if item["origin"] in ids or
                         (item["type"] == "feeds" and item["destination"] in ids)]
        job_pending = [item for item in mapping["pending"] if item["origin"] in ids]
        open_pending = [item for item in job_pending
                        if reviews.get(item["id"], {}).get("decision") in OPEN_DECISIONS]
        parts.append(f"## {label(job['id'])}")
        if steps:
            parts.append(diagram(steps, job_relations, open_pending))
        parts.append("\n".join(["| Etapa | Programa ou PROC | Condição declarada | Evidências |",
                                 "| --- | --- | --- | --- |"] + [
            f"| {label(step['id'])} | {label(step['program'] or step['proc'])} | "
            f"{label((step['condition'] or {}).get('expression'))} | {citations(step)} |"
            for step in steps
        ]))
        declarations = [(step, dd) for step in steps for dd in step["dds"]]
        if declarations:
            parts.append("\n".join(["| Etapa | DD declarado | Dataset literal | Evidências |",
                                     "| --- | --- | --- | --- |"] + [
                f"| {label(step['id'])} | {label(dd['name'])} | "
                f"{label(dd['dataset'])} | {citations(dd)} |"
                for step, dd in declarations
            ]))
        if job_relations:
            parts.append("\n".join(["| Origem | Relação | Destino | Evidências |",
                                     "| --- | --- | --- | --- |"] + [
                f"| {label(item['origin'])} | {label(item['type'])} | "
                f"{label(item['destination'])} | {citations(item)} |"
                for item in job_relations
            ]))
        if job_pending:
            parts.append("\n".join(["| Etapa | Motivo | Pergunta | Revisão | Evidências |",
                                     "| --- | --- | --- | --- | --- |"] + [
                f"| {label(item['origin'])} | {label(item['reason'])} | {label(item['question'])} | "
                f"{label(reviews.get(item['id'], {}).get('decision', 'pending'))} | {citations(item)} |"
                for item in job_pending
            ]))
    if reviews:
        parts.append("## Decisões e anotações da revisão")
        lines = ["| Item | Decisão | Justificativa | Evidências |", "| --- | --- | --- | --- |"]
        for item_id, review in reviews.items():
            item = original.get(item_id) or effective.get(review.get("relation_id"), {})
            name = " ".join(filter(None, (item.get("origin"),
                                          item.get("type", item.get("reason")),
                                          item.get("destination")))) or "Anotação"
            lines.append(f"| {label(name)} | {label(review['decision'])} | "
                         f"{label(review['justification'])} | {citations(review)} |")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)
