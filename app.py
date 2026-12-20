"""LineageFlow workbook explorer."""
import hashlib
import json
import logging
import os
import secrets
from collections import Counter

from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.utils import secure_filename

from config import settings  # Loads the existing project .env before provider/database settings are read.
from extraction import (
    ALIASES, CANONICAL_FIELDS, FIELD_LABELS, available_fields, dashboard_name,
    evidence_location, excel_row, extract, extra_values, has_cde, inspect, issues,
    mapped_fields, metadata, target,
)
from graph import impact_analysis, impact_options
from repository import configured_repository


PAGE_SIZE = 50
LINEAGE_TABS = {
    "end-to-end": "End-to-End",
    "table-level": "Table Level",
    "column-level": "Column Level",
    "impact-analysis": "Impact Analysis",
}
LINEAGE_LEGACY = {
    "business": "end-to-end", "tables": "table-level", "technical": "column-level",
    "dashboard": "end-to-end", "impact": "impact-analysis",
}


def _unique(rows, field):
    return sorted({str(row.get(field, "")).strip() for row in rows if str(row.get(field, "")).strip()}, key=str.casefold)


def _joined(values):
    return "; ".join(sorted({str(value).strip() for value in values if str(value).strip()}, key=str.casefold))


def _stable_id(*parts):
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _is_cde_label(label):
    normalized = " ".join(str(label or "").casefold().split())
    return normalized in {" ".join(alias.casefold().split()) for alias in ALIASES["cde"]}


def _search_values(row):
    result = [value for key, value in row.items() if key != "extra_json" and value not in (None, "")]
    result.extend(extra_values(row).values())
    return result


MANDATORY = ("domain", "kpi", "definition", "source_object", "source_field", "target_object", "target_field")


def _missing_mandatory(row):
    present = mapped_fields(row)
    return [FIELD_LABELS[f] for f in MANDATORY if f in present and not row.get(f)]


def _has(row, key):
    if key in ("missing", "complete"):
        return bool(issues(row, include_cde=True)) == (key == "missing")
    if key == "optgaps":
        return bool(set(issues(row, include_cde=True)) - {FIELD_LABELS[f] for f in MANDATORY})
    if key == "gaps":
        return bool(_missing_mandatory(row))
    if key == "missing_domain":
        return not row.get("domain")
    if key == "mapping":
        return all(row.get(f) for f in ("source_object", "source_field", "target_object", "target_field"))
    return bool(row.get(key))


def _filtered_rows(rows, forced_domain=None):
    domain = forced_domain if forced_domain is not None else request.args.get("domain", "").strip()
    kpi_type = request.args.get("kpi_type", "").strip()
    owner = request.args.get("owner", "").strip()
    source_system = request.args.get("source_system", "").strip()
    dashboard = request.args.get("dashboard", "").strip()
    dashboard_status = request.args.get("dashboard_status", "").strip()
    query = request.args.get("q", "").strip().casefold()
    selected = []
    worksheet = request.args.get("worksheet", "")
    for row in rows:
        if worksheet and row.get("worksheet") != worksheet:
            continue
        if domain and row.get("domain") != domain:
            continue
        if kpi_type and row.get("kpi_type") != kpi_type:
            continue
        if owner and row.get("owner") != owner:
            continue
        if source_system and row.get("source_system") != source_system:
            continue
        if dashboard and row.get("dashboard") != dashboard:
            continue
        if dashboard_status == "named" and not row.get("dashboard"):
            continue
        if dashboard_status == "placeholder" and row.get("dashboard"):
            continue
        if query and not any(query in str(value).casefold() for value in _search_values(row)):
            continue
        if request.args.get("has") and not _has(row, request.args["has"]):
            continue
        selected.append(row)
    return selected


def _column_table(rows, preferred=None, schema_rows=None, cde_available=False, show_row=False):
    """Expand Storage JSON extras into data-derived table columns for this view."""
    schema_rows = rows if schema_rows is None else schema_rows
    available = available_fields(schema_rows)
    if not cde_available:
        available = [field for field in available if field != "cde"]
    if preferred:
        preferred_fields = [field for field in preferred if field in available]
        fields = preferred_fields or available
    else:
        fields = available

    extra_names = sorted({name for row in schema_rows for name in extra_values(row) if cde_available or not _is_cde_label(name)}, key=str.casefold)
    extra_keys = {name: f"_extra_{index}" for index, name in enumerate(extra_names)}
    columns = [("worksheet", "Worksheet")] + ([("_excel_row", "Excel row")] if show_row else [])
    columns.extend((field, FIELD_LABELS.get(field, field.replace("_", " ").title())) for field in fields)
    columns.extend((extra_keys[name], name) for name in extra_names)
    shaped = []
    for row in rows:
        item = dict(row)
        item["_excel_row"] = excel_row(row)
        values = extra_values(row)
        for name, key in extra_keys.items():
            item[key] = values.get(name, "")
        shaped.append(item)
    return columns, shaped


def _page_rows(rows):
    total = len(rows)
    try:
        page_number = max(1, int(request.args.get("page", "1")))
    except (TypeError, ValueError):
        page_number = 1
    page_count = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page_number = min(page_number, page_count)
    start = (page_number - 1) * PAGE_SIZE
    end = min(total, start + PAGE_SIZE)
    params = request.args.to_dict(flat=True)
    params["page"] = str(page_number - 1)
    view_args = request.view_args or {}
    previous_url = url_for(request.endpoint, **view_args, **params) if page_number > 1 else None
    params["page"] = str(page_number + 1)
    next_url = url_for(request.endpoint, **view_args, **params) if page_number < page_count else None
    return {
        "rows": rows[start:end], "total_rows": total, "page_number": page_number,
        "page_count": page_count, "start_row": start + 1 if total else 0, "end_row": end,
        "previous_url": previous_url, "next_url": next_url,
    }


def _table_data(rows, preferred=None, schema_rows=None, cde_available=False, show_row=False):
    columns, shaped = _column_table(rows, preferred, schema_rows, cde_available, show_row)
    return {"columns": columns, **_page_rows(shaped)}


def _dashboard_summary(rows):
    row_count = len(rows)

    def group(key):
        found = {}
        for r in rows:
            if k := key(r):
                found.setdefault(k, []).append(r)
        return found

    def distinct(part, key):
        return len({key(r) for r in part if key(r)})

    src = lambda r: (r.get("source_system") or "", r.get("source_object")) if r.get("source_object") else None

    def more(has, endpoint="catalogue", **extra):
        query = {k: request.args[k] for k in ("domain", "worksheet", "source_system") if request.args.get(k)}
        return url_for(endpoint, **query, **({"has": has} if has else {}), **extra)

    def tip(head, records, has, endpoint="catalogue", full=None):
        return {"tip": json.dumps({"h": head, "r": records, "n": len(records), "full": full or []}, default=str)}

    sheets = group(lambda r: r.get("worksheet"))
    domains = group(lambda r: r.get("domain"))
    missing = {id(r): set(issues(r, include_cde=True)) for r in rows}
    gap_rows = [r for r in rows if missing[id(r)]]
    pairs = sorted({(r.get("source_system") or "", r["source_object"], r["source_field"], target(r), r["target_field"])
                    for r in rows if _has(r, "mapping")})
    by_type = group(lambda r: (r.get("domain") or "—", r.get("kpi_type") or "—") if r.get("kpi") else None)
    blank = Counter((r.get("worksheet") or "—", name) for r in gap_rows for name in missing[id(r)])
    cards = [
        dict(label="Metadata rows", value=row_count, accent="card-total-kpis", icon="rows", **tip(
            ["Sheet Name", "Column Count", "Row Count"],
            [[n, len(metadata(p[0]).get("columns") or mapped_fields(p[0])), len(p)] for n, p in sheets.items()], "")),
        dict(label="Business KPIs", value=distinct(rows, lambda r: r.get("kpi")), accent="card-approved", icon="kpis", **tip(
            ["Domain", "KPI Type", "Count"],
            [[d, t, distinct(p, lambda r: r.get("kpi"))] for (d, t), p in by_type.items()], "kpi")),
        dict(label="Business domains", value=len(domains), accent="card-domains", icon="domains", **tip(
            ["Domain", "KPI Count"],
            [[n, distinct(p, lambda r: r.get("kpi"))]
             for n, p in domains.items()], "domain")),
        dict(label="Field mappings", value=len(pairs), accent="card-approval-rate", icon="mappings",
             **tip(["Source Field", "Consumption Field"], [[x[2], x[4]] for x in pairs], "mapping",
                   full=[[".".join(filter(None, (x[0], x[1], x[2]))), f"{x[3]}.{x[4]}"] for x in pairs])),
        dict(label="Rows Missing", value=len(gap_rows), accent="card-missing-formula", icon="gaps", **tip(
            ["Sheet Name", "Column Name", "Affected Rows"],
            [[sheet, name, n] for (sheet, name), n in blank.most_common()], "missing", "quality")),
    ]

    flow = []
    for icon, label, head, key, name, field, has in (
            ("systems", "Source Systems", ["System Name"], lambda r: r.get("source_system"), str, lambda r: r.get("source_object"), "source_system"),
            ("table", "Source Objects", ["Table Name"], src, lambda k: ".".join(filter(None, k)), lambda r: r.get("source_field"), "source_object"),
            ("box", "Consumption Objects", ["Table Name"], lambda r: target(r) if r.get("target_object") else None, str, lambda r: r.get("target_field"), "target_object"),
            ("dashboards", "Dashboards", ["Dashboard", "Row Count"], lambda r: r.get("dashboard"), str, None, "dashboard")):
        found = group(key)
        if found:
            records = [[name(k)] if len(head) == 1 else [name(k), len(p)] for k, p in found.items()]
            flow.append(dict(icon=icon, label=label, value=len(found), **tip(head, records, has)))

    canonical = CANONICAL_FIELDS
    cells = {True: {}, False: {}}
    for r in rows:
        present = mapped_fields(r)
        for f in canonical:
            if f in present:
                count = cells[f in MANDATORY].setdefault(FIELD_LABELS[f], [0, 0])
                count[0] += bool(r.get(f))
                count[1] += 1
        for label, value in extra_values(r).items():
            if label in missing[id(r)] or str(value or "").strip():
                count = cells[False].setdefault(label, [0, 0])
                count[0] += label not in missing[id(r)]
                count[1] += 1

    def bar(label, filled, total, head, records, has, endpoint="catalogue"):
        percent = f"{filled * 100 / total:.1f}" if total else "0.0"
        return dict(label=label, percent=percent, **tip(head, records, has, endpoint))

    quality = []
    for label, mandatory, has in (("Mandatory Metadata Completeness", True, "gaps"), ("Optional Metadata Completeness", False, "optgaps")):
        counts = cells[mandatory]
        if counts:
            ordered = sorted(counts.items(), key=lambda x: x[1][0] / x[1][1])
            quality.append(bar(label, sum(c[0] for c in counts.values()), sum(c[1] for c in counts.values()),
                               ["Field Name", "Filled / Total"], [[n, f"{a} / {b}"] for n, (a, b) in ordered], has, "quality"))
    if rows:
        quality.append(bar("Complete Records", row_count - len(gap_rows), row_count, ["Sheet Name", "Complete / Total"],
                           [[n, f"{sum(not missing[id(r)] for r in p)} / {len(p)}"] for n, p in sheets.items()], "complete"))

    summary = [{"label": n, "rows": len(p), "kpis": distinct(p, lambda r: r.get("kpi"))} for n, p in domains.items()]
    unassigned = [r for r in rows if not r.get("domain")]
    if unassigned:
        summary.append({"label": "Domain Not Supplied", "rows": len(unassigned),
                        "kpis": distinct(unassigned, lambda r: r.get("kpi")),
                        "href": more("missing_domain", "quality")})
    for d in summary:
        if "href" not in d:
            d["href"] = url_for("domain_view", domain=d["label"], **{k: request.args[k] for k in ("worksheet", "source_system") if request.args.get(k)})
    chart = None
    for title, field in (("KPIs by Domain", "domain"), ("KPIs by KPI Type", "kpi_type")):
        found = group(lambda r: r.get(field) if r.get("kpi") else None)
        if len(found) > 1:
            values = sorted(((n, distinct(p, lambda r: r.get("kpi"))) for n, p in found.items()), key=lambda x: -x[1])[:8]
            chart = {"title": title, "rows": [(n, v, round(v * 100 / values[0][1])) for n, v in values]}
            break
    return {"cards": cards, "domains": summary, "quality": quality, "flow": flow, "chart": chart}


def _lineage_options(rows, tab):
    options = []
    groups = {}
    lookup = {}
    if tab == "impact-analysis":
        options = impact_options(rows)
        lookup = {option["id"]: option for option in options}
        return options, lookup

    for row in rows:
        if tab == "table-level":
            identity = (row.get("source_system", ""), row.get("source_object", ""), row.get("target_schema", ""), row.get("target_object", ""))
            if not any(identity):
                identity = ("row", row.get("row_number"))
            key = _stable_id("table", identity)
            source = ".".join(part for part in (row.get("source_system", ""), row.get("source_object", "")) if part) or "Source table not supplied"
            destination = target(row) or "Consumption table not supplied"
            label = f"{source} → {destination}"
        elif tab == "column-level":
            identity = (row.get("source_system", ""), row.get("source_object", ""), row.get("source_field", ""), row.get("target_schema", ""), row.get("target_object", ""), row.get("target_field", ""))
            if not (row.get("source_field") or row.get("target_field")):
                identity = ("row", row.get("row_number"))
            key = _stable_id("column", identity)
            source = ".".join(part for part in (row.get("source_object", ""), row.get("source_field", "")) if part) or "Source field not supplied"
            destination = ".".join(part for part in (target(row), row.get("target_field", "")) if part) or "Consumption field not supplied"
            label = f"{source} → {destination}"
        else:
            key = _stable_id("kpi", row.get("kpi") or row.get("row_number"))
            label = row.get("kpi") or ".".join(filter(None, (row.get("source_object"), row.get("source_field")))) or target(row) or "Unnamed item"
        if key not in groups:
            groups[key] = {"id": key, "label": label, "rows": []}
        groups[key]["rows"].append(row)
    options = sorted(groups.values(), key=lambda option: option["label"].casefold())
    lookup = {key: value for key, value in groups.items()}
    return options, lookup


def _flow_node(label, value, status="", placeholder=False):
    return {"label": label, "value": value or "Not supplied", "status": status, "placeholder": placeholder}


def _row_flow_sections(row, tab, cde_available):
    if not row:
        return []
    reference = evidence_location(row)
    if tab == "end-to-end":
        business_nodes = [
            _flow_node("Business domain", row.get("domain")),
            _flow_node("KPI", row.get("kpi")),
        ]
        if row.get("dashboard"):
            business_nodes.append(_flow_node("Dashboard / report", row["dashboard"]))
        business_relations = [
            "Workbook row lists this domain and KPI" if row.get("domain") and row.get("kpi") else "No domain-to-KPI relationship recorded",
            "Workbook row names this dashboard" if row.get("kpi") and row.get("dashboard") else "Dashboard relationship not recorded",
        ]
        data_nodes = [
            _flow_node("Source system", row.get("source_system")),
            _flow_node("Source table / object", row.get("source_object")),
            _flow_node("Source field", row.get("source_field")),
            _flow_node("Consumption field", row.get("target_field")),
            _flow_node("Consumption table / object", target(row)),
        ]
        data_relations = [
            "Workbook lists the source system and object" if row.get("source_system") and row.get("source_object") else "Source system or object not supplied",
            "Workbook lists this source field in the object" if row.get("source_object") and row.get("source_field") else "Source object or field not supplied",
            "Field mapping recorded in this workbook row" if row.get("source_field") and row.get("target_field") else "No source-to-consumption field mapping recorded",
            "Workbook lists this field in the consumption object" if row.get("target_field") and row.get("target_object") else "Consumption field or object not supplied",
        ]
        return [
            {"title": "Business context", "description": reference, "nodes": business_nodes, "relations": business_relations},
            {"title": "Recorded data path", "description": "Each arrow appears only when this workbook row supplies both connected values.", "nodes": data_nodes, "relations": data_relations},
        ]
    if tab == "table-level":
        nodes = [_flow_node("Source table / object", row.get("source_object")), _flow_node("Consumption table / object", target(row))]
        relation = "Source-to-consumption table mapping appears in this row" if row.get("source_object") and row.get("target_object") else "No complete table mapping is recorded in this row"
        return [{"title": "Selected table mapping", "description": f"Workbook evidence: {reference}", "nodes": nodes, "relations": [relation]}]

    nodes = [
        _flow_node("Source object", row.get("source_object")),
        _flow_node("Source field", row.get("source_field"), row.get("source_type") or "Data type not supplied"),
        _flow_node("Consumption field", row.get("target_field"), row.get("target_type") or "Data type not supplied"),
        _flow_node("Consumption object", target(row)),
    ]
    relations = [
        "Workbook lists this source field in the object" if row.get("source_object") and row.get("source_field") else "Source object or field not supplied",
        "Field mapping recorded in this workbook row" if row.get("source_field") and row.get("target_field") else "No complete field mapping recorded",
        "Workbook lists this consumption field in the object" if row.get("target_field") and row.get("target_object") else "Consumption field or object not supplied",
    ]
    details = []
    for label, field in (("Source type", "source_type"), ("Consumption type", "target_type"), ("Formula / transformation", "formula")):
        if row.get(field):
            details.append(f"{label}: {row[field]}")
    if cde_available and row.get("cde"):
        details.append(f"CDE: {row['cde']}")
    return [{"title": "Selected column mapping", "description": reference, "nodes": nodes, "relations": relations, "details": details}]


def _filters(rows):
    return {
        "filter_values": {
            "worksheet": _unique(rows, "worksheet"),
            "domain": _unique(rows, "domain"), "kpi_type": _unique(rows, "kpi_type"),
            "owner": _unique(rows, "owner"), "source_system": _unique(rows, "source_system"),
            "dashboard": _unique(rows, "dashboard"),
        },
        "filter_state": {key: request.args.get(key, "") for key in ("worksheet", "q", "domain", "kpi_type", "owner", "source_system", "dashboard", "dashboard_status")},
    }


def create_app(repo=None):
    app = Flask(__name__)
    app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    app.config.update(
        MAX_CONTENT_LENGTH=15 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
    )
    repo = repo or configured_repository()
    app.config.update(SESSION_COOKIE_NAME="lineageflow", SESSION_COOKIE_SECURE=os.getenv("LF_HTTPS") == "1")

    @app.after_request
    def protect(response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.before_request
    def load_snapshot():
        if request.endpoint == "static":
            return
        if request.method == "POST" and not secrets.compare_digest(
            session.get("csrf", "").encode(), (request.form.get("csrf") or "__missing__").encode()
        ):
            abort(403)
        if "workspace" not in session:
            session["workspace"] = secrets.token_hex(24)
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(24)
        try:
            g.file, g.sheet, g.rows = repo.snapshot()
            g.rows = g.rows or []
            g.ok = True
        except Exception:
            app.logger.exception("Storage snapshot failed")
            g.file, g.sheet, g.rows = None, None, []
            g.ok = False

    @app.context_processor
    def common_context():
        cde_available = has_cde(g.rows)
        domains = Counter(row["domain"] for row in g.rows if row.get("domain"))
        return {
            "backend": getattr(repo, "name", "Local"),
            "source_file": g.file,
            "source_sheet": g.sheet,
            "db_ok": g.ok,
            "cde_available": cde_available,
            "sidebar_domains": [dict(label=label, count=count) for label, count in sorted(domains.items(), key=lambda item: item[0].casefold())],
            "csrf": session["csrf"],
            "dashboard_name": dashboard_name,
            "excel_row": excel_row,
            "issues": lambda row: issues(row, cde_available),
        }

    def page(title, active, **kwargs):
        return render_template("page.html", title=title, active_page=active, **kwargs)

    @app.get("/")
    def dashboard():
        rows = _filtered_rows(g.rows)
        return page(
            "Dashboard", "dashboard", mode="dashboard",
            dashboard_summary=_dashboard_summary(rows), total_rows=len(rows),
            **_filters(g.rows),
        )

    @app.get("/domains/<path:domain>")
    def domain_view(domain):
        all_domains = {row.get("domain") for row in g.rows if row.get("domain")}
        if domain not in all_domains:
            abort(404)
        rows = _filtered_rows(g.rows, forced_domain=domain)
        table = _table_data(rows, schema_rows=g.rows, cde_available=has_cde(g.rows))
        return page("Domain · " + domain, "domain", mode="domain", domain_name=domain, domain_count=len(rows), **table, **_filters(g.rows))

    @app.get("/glossary")
    def glossary():
        rows = _filtered_rows(g.rows)
        preferred = ["kpi", "domain", "kpi_type", "definition", "owner", "cde", "formula", "dashboard"]
        table = _table_data(rows, preferred, g.rows, has_cde(g.rows))
        return page("Business Glossary", "glossary", mode="table", table_kind="glossary", **table, **_filters(g.rows))

    @app.get("/catalogue")
    def catalogue():
        rows = _filtered_rows(g.rows)
        preferred = ["source_system", "source_object", "source_field", "source_type", "target_schema", "target_object", "target_field", "target_type", "semantic_model", "formula", "cde"]
        table = _table_data(rows, preferred, g.rows, has_cde(g.rows))
        return page("Data Catalogue", "catalogue", mode="table", table_kind="catalogue", **table, **_filters(g.rows))

    @app.get("/lineage")
    def lineage_explorer():
        tab = request.args.get("tab", "end-to-end")
        if tab not in LINEAGE_TABS:
            tab = "end-to-end"
        # Cascade worksheet → domain → KPI type → KPI. Blank metadata remains selectable.
        rows = list(g.rows)
        lineage_filters = []
        lineage_state = {}
        for field, label in (("worksheet", "Worksheet"), ("domain", "Domain"),
                             ("kpi_type", "KPI Type"), ("kpi", "KPI")):
            values = sorted({str(r.get(field) or "") for r in rows}, key=str.casefold)
            # Prefix real values to distinguish a blank field from the unfiltered choice.
            options = [("v:" + v, v or "Not supplied") for v in values]
            choice = request.args.get(field, "")
            if choice not in dict(options):
                choice = "v:" + choice if choice and "v:" + choice in dict(options) else ""
            if field == "kpi" and tab == "end-to-end" and not choice and options:
                choice = next((value for value, _ in options if value != "v:"), options[0][0])
            lineage_filters.append(dict(name=field, label=label, options=options, value=choice,
                                        allow_all=field != "kpi" or tab != "end-to-end"))
            if choice:
                lineage_state[field] = choice
                rows = [r for r in rows if str(r.get(field) or "") == choice[2:]]
        selection_param = "entity" if tab == "impact-analysis" else "select"
        selected_id = request.args.get(selection_param, "")
        visible_options, lookup = _lineage_options(rows, tab)
        if selected_id not in lookup:
            selected_id = visible_options[0]["id"] if visible_options else ""

        selected_rows = []
        trace = None
        sections = []
        if tab == "impact-analysis":
            direction = request.args.get("direction", "both")
            if direction not in {"both", "upstream", "downstream"}:
                direction = "both"
            trace = impact_analysis(rows, selected_id, direction) if selected_id else None
            if trace and trace.get("selected"):
                for path in trace["paths"]:
                    section_nodes = [_flow_node(node["kind"], node["label"]) for node in path["steps"]]
                    relations = []
                    for relation in path["relations"]:
                        relations.append(relation["label"])
                    sections.append({
                        "title": f"{'Data comes from' if path['direction'] == 'upstream' else 'Data flows to'} · {path['distance']} steps",
                        "description": "Recorded workbook evidence only.", "nodes": section_nodes, "relations": relations,
                    })
        elif selected_id in lookup:
            selected_rows = lookup[selected_id]["rows"]
            seen = set()
            for row in selected_rows:
                built = _row_flow_sections(row, tab, has_cde(g.rows))
                signature = json.dumps([[n["value"] for n in s["nodes"]] + s.get("details", []) for s in built])
                if signature not in seen and len(seen) < 10:
                    seen.add(signature)
                    sections.extend(built)

        evidence_preferred = ["domain", "kpi", "source_system", "source_object", "source_field", "target_schema", "target_object", "target_field", "dashboard", "formula"]
        if has_cde(g.rows):
            evidence_preferred.append("cde")
        evidence_table = _table_data(selected_rows, evidence_preferred, g.rows, has_cde(g.rows), True) if selected_rows else {
            "columns": [], "rows": [], "total_rows": 0, "page_number": 1, "page_count": 1,
            "start_row": 0, "end_row": 0, "previous_url": None, "next_url": None,
        }
        return page(
            "Data Lineage Explorer", "lineage", mode="lineage", tab=tab, tab_title=LINEAGE_TABS[tab],
            tabs=LINEAGE_TABS, selection_options=visible_options, lineage_filters=lineage_filters, lineage_state=lineage_state, selected_id=selected_id, selection_param=selection_param,
            selected_rows=selected_rows, flow_sections=sections, trace=trace,
            direction=request.args.get("direction", "both"), evidence_columns=evidence_table["columns"],
            evidence_page={key: value for key, value in evidence_table.items() if key != "columns"},
            **_filters(g.rows),
        )

    # Older local bookmarks route into the consolidated explorer.
    @app.get("/business-lineage")
    def business_lineage():
        return redirect(url_for("lineage_explorer", tab="end-to-end"))

    @app.get("/table-lineage")
    def model_view():
        return redirect(url_for("lineage_explorer", tab="table-level"))

    @app.get("/technical-lineage")
    def technical_lineage():
        return redirect(url_for("lineage_explorer", tab="column-level"))

    @app.get("/dashboard-lineage")
    def dashboard_lineage():
        return redirect(url_for("lineage_explorer", tab="end-to-end"))

    @app.get("/impact")
    def impact():
        return redirect(url_for("lineage_explorer", tab="impact-analysis"))

    @app.get("/quality")
    def quality():
        rows = _filtered_rows(g.rows)
        columns, shaped = _column_table(rows, schema_rows=g.rows, cde_available=True, show_row=True)
        for record in shaped:
            record["_missing"] = ", ".join(issues(record, include_cde=True)) or "Complete"
        columns += [("_mandatory", "Missing mandatory"), ("_missing", "All missing")]
        for record in shaped:
            record["_mandatory"] = ", ".join(_missing_mandatory(record)) or "None"
        return page("Metadata Quality", "quality", mode="quality", columns=columns, **_page_rows(shaped), **_filters(g.rows))

    @app.route("/upload", methods=["GET", "POST"])
    def upload():
        if request.method == "POST":
            if not g.ok:
                flash("Storage is unavailable. No data was changed.", "error")
                return redirect(url_for("upload"))
            action = request.form.get("action", "import")
            if action == "remove":
                try:
                    removed = repo.remove_active()
                except Exception:
                    app.logger.exception("Active workbook removal failed")
                    flash("Removal failed. The active workbook and its metadata were preserved.", "error")
                    return redirect(url_for("upload"))
                flash("The active upload and its portal metadata were removed from your session." if removed else "There is no active workbook to remove.", "success")
                return redirect(url_for("dashboard"))

            file = request.files.get("workbook")
            filename = secure_filename(file.filename or "") if file else ""
            if not filename.lower().endswith(".xlsx"):
                flash("Select an .xlsx workbook.", "error")
                return redirect(url_for("upload"))
            if g.file and request.form.get("replace") != "yes":
                flash("Confirm replacement of the active workbook.", "error")
                return redirect(url_for("upload"))
            try:
                raw_mapping = request.form.get("column_mapping", "")
                mapping = json.loads(raw_mapping) if raw_mapping else None
                if mapping is not None and (not isinstance(mapping, dict) or len(mapping) > 10_000):
                    raise ValueError("Invalid column mapping preview.")
                sheet, rows = extract(file.stream, mapping=mapping)
            except Exception as error:
                message = str(error) if isinstance(error, ValueError) else "Unable to read workbook. Check the XLSX format."
                flash(message, "error")
                return redirect(url_for("upload"))
            try:
                repo.replace(filename, sheet, rows)
            except Exception:
                app.logger.exception("Storage import failed")
                flash("Import failed. The previous workbook was preserved.", "error")
                return redirect(url_for("upload"))
            flash(f"Imported {len(rows)} rows from {sheet}.", "success")
            return redirect(url_for("dashboard"))
        return page("Manage Excel", "upload", mode="upload", rows=g.rows)

    @app.post("/api/workbook/preview")
    def workbook_preview():
        if not g.ok:
            return jsonify({"error": "Storage unavailable"}), 503
        file = request.files.get("workbook")
        filename = secure_filename(file.filename or "") if file else ""
        if not filename.lower().endswith(".xlsx"):
            return jsonify({"error": "Select an .xlsx workbook."}), 400
        try:
            sheets = inspect(file.stream)
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        return jsonify({
            "sheets": sheets,
            "fields": [{"value": field, "label": FIELD_LABELS[field]} for field in CANONICAL_FIELDS],
        })

    @app.get("/api/lineage/<kind>")
    def api_lineage(kind):
        tab = LINEAGE_LEGACY.get(kind)
        if not tab:
            abort(404)
        rows = _filtered_rows(g.rows)
        selected = request.args.get("row", "")
        row = next((record for record in rows if str(record.get("row_number")) == selected), None)
        if row is None:
            return jsonify({"error": "Select one workbook row to inspect its lineage evidence."}), 400
        return jsonify({
            "kind": kind, "row": evidence_location(row),
            "sections": _row_flow_sections(row, tab, has_cde(g.rows)),
            "evidence": {key: value for key, value in row.items() if key != "extra_json"},
        })

    @app.get("/api/impact")
    def api_impact():
        rows = _filtered_rows(g.rows)
        direction = request.args.get("direction", "both")
        if direction not in {"both", "upstream", "downstream"}:
            direction = "both"
        return jsonify(impact_analysis(rows, request.args.get("entity", ""), direction))

    return app


app = create_app()


if __name__ == "__main__":
    from waitress import serve

    serve(app, host=os.getenv("LF_HOST","127.0.0.1"), port=int(os.getenv("PORT","8000")), max_request_body_size=16*1024*1024)
