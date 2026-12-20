"""Selected-entity impact paths built only from relationships recorded in one workbook row."""
import hashlib
import json

from extraction import dashboard_name, evidence_location, target


def _id(kind, identity):
    encoded = json.dumps([kind, identity], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:24]


def _model(rows):
    nodes = {}
    edges = {}

    def node(kind, label, identity):
        if not label:
            return None
        key = _id(kind, identity)
        nodes.setdefault(key, {"id": key, "kind": kind, "label": label})
        return key

    def edge(source, destination, relation, row):
        if not source or not destination:
            return
        key = (source, destination, relation)
        item = edges.setdefault(key, {"source": source, "target": destination, "relation": relation, "evidence": []})
        location = evidence_location(row)
        if location not in item["evidence"]:
            item["evidence"].append(location)

    for row in rows:
        system = row.get("source_system", "")
        source_object = row.get("source_object", "")
        source_field = row.get("source_field", "")
        target_object = target(row)
        target_field = row.get("target_field", "")
        kpi = row.get("kpi", "")
        dashboard = row.get("dashboard", "")

        system_id = node("Source system", system, [system])
        source_table_id = node("Source table", source_object, [system, source_object])
        source_field_id = node("Source field", source_field, [system, source_object, source_field])
        target_field_id = node("Consumption field", target_field, [target_object, target_field])
        target_table_id = node("Consumption table", target_object, [target_object])
        kpi_id = node("KPI", kpi, [row.get("domain", ""), row.get("kpi_type", ""), kpi])
        dashboard_id = node("Dashboard / report", dashboard, [dashboard])

        if system and source_object:
            edge(system_id, source_table_id, "Contains", row)
        if source_object and source_field:
            edge(source_table_id, source_field_id, "Contains", row)
        if source_object and source_field and target_object and target_field:
            edge(source_field_id, target_field_id, "Field mapping", row)
        if target_object and target_field:
            edge(target_field_id, target_table_id, "Belongs to", row)
        if target_object and kpi:
            edge(target_table_id, kpi_id, "Workbook row lists", row)
        if kpi and dashboard:
            edge(kpi_id, dashboard_id, "Workbook row names", row)

    return nodes, list(edges.values())


def impact_options(rows):
    nodes, _ = _model(rows)
    return sorted(({**item, "id": key} for key, item in nodes.items()), key=lambda item: (item["kind"].casefold(), item["label"].casefold(), item["id"]))


def impact_analysis(rows, entity_id, direction="both"):
    nodes, edges = _model(rows)
    selected = nodes.get(entity_id)
    if not selected:
        return {"selected": None, "affected": [], "paths": [], "upstream_count": 0, "downstream_count": 0}

    forward = {}
    reverse = {}
    for edge in edges:
        forward.setdefault(edge["source"], []).append(edge)
        reverse.setdefault(edge["target"], []).append(edge)

    def walk(start, adjacency):
        distances = {}
        previous = {}
        queue = [start]
        visited = {start}
        while queue:
            current = queue.pop(0)
            for edge in adjacency.get(current, []):
                neighbor = edge["target"] if edge["source"] == current else edge["source"]
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                distances[neighbor] = distances[current] + 1 if current in distances else 1
                previous[neighbor] = (current, edge)
                queue.append(neighbor)
        return distances, previous

    downstream, downstream_previous = walk(entity_id, forward)
    upstream, upstream_previous = walk(entity_id, reverse)
    affected = []
    for key, distance in downstream.items():
        if direction in ("both", "downstream"):
            affected.append({**nodes[key], "distance": distance, "direction": "downstream"})
    for key, distance in upstream.items():
        if direction in ("both", "upstream"):
            affected.append({**nodes[key], "distance": distance, "direction": "upstream"})
    affected.sort(key=lambda item: (item["direction"], item["distance"], item["kind"], item["label"].casefold()))

    paths = []
    for item in affected[:12]:
        target_id = item["id"]
        previous = downstream_previous if item["direction"] == "downstream" else upstream_previous
        chain = []
        cursor = target_id
        while cursor != entity_id and cursor in previous:
            parent, edge = previous[cursor]
            chain.append((parent, cursor, edge))
            cursor = parent
        if cursor != entity_id:
            continue
        if item["direction"] == "upstream":
            # The backtracked chain already goes from the input to the selected item.
            step_ids = [target_id] + [parent for parent, _, _ in chain]
            ordered_chain = chain
        else:
            ordered_chain = list(reversed(chain))
            step_ids = [entity_id] + [destination for _, destination, _ in ordered_chain]
        relations = [{"label": edge["relation"], "evidence": edge["evidence"]}
                     for _, _, edge in ordered_chain]
        paths.append({
            "direction": item["direction"],
            "steps": [nodes[key] for key in step_ids],
            "relations": relations,
            "distance": item["distance"],
        })
    return {
        "selected": selected,
        "affected": affected,
        "paths": paths,
        "upstream_count": len(upstream),
        "downstream_count": len(downstream),
    }
