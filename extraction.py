"""Workbook discovery and metadata extraction without inferred lineage."""
from __future__ import annotations

import json
import re
import zipfile

from openpyxl import load_workbook


ALIASES = {
    "domain": ["domain", "business domain", "data domain"],
    "kpi_type": ["kpi type", "metric type", "measure type"],
    "kpi": ["kpi - from dashboard/report", "kpi name", "kpi", "business metric", "measure name"],
    "definition": ["business definition", "definition", "metric definition", "description"],
    "owner": ["data owner", "owner", "business owner", "steward"],
    "source_system": ["authoritative source/sor", "source system", "source", "source application"],
    "cde": ["cde", "critical data element", "critical data elements", "critical data element flag", "is cde"],
    "source_object": ["source schema/table/view", "source table", "source object", "source table/view", "source dataset"],
    "source_field": ["source field names", "source field name", "source field", "source column", "source column name"],
    "target_object": ["consumption layer - table", "consumption table", "target table", "target object", "target dataset"],
    "target_field": ["consumption layer - field name", "consumption field", "target field", "target column", "target column name"],
    "formula": ["forumula", "formula", "transformation logic", "transformation", "expression", "calculation logic"],
    "dashboard": ["dashboard/report name", "dashboard / report name", "dashboard name", "report name", "dashboard", "report"],
    "source_type": ["source field data type", "source data type", "source type"],
    "target_type": ["consumption field data type", "target field data type", "consumption data type", "target data type"],
    "target_schema": ["consumption layer schema", "consumption schema", "target schema"],
    "semantic_model": ["dataset/semantic model name", "semantic model name", "semantic model", "dataset"],
}

FIELD_LABELS = {
    "domain": "Business domain", "kpi_type": "KPI type", "kpi": "KPI",
    "definition": "Business definition", "owner": "Data owner", "source_system": "Source system",
    "cde": "CDE", "source_object": "Source table / object", "source_field": "Source field",
    "target_object": "Consumption table / object", "target_field": "Consumption field",
    "formula": "Formula / transformation", "dashboard": "Dashboard / report name",
    "source_type": "Source data type", "target_type": "Consumption data type",
    "target_schema": "Consumption schema", "semantic_model": "Semantic model / dataset",
}

CANONICAL_FIELDS = list(ALIASES)
FIELDS = CANONICAL_FIELDS + ["worksheet", "extra_json"]
REQUIRED = set()  # A workbook may describe only the metadata it actually contains.
MAX_ROWS = 20_000
MAX_COLUMNS = 100
MAX_EXPANDED_BYTES = 80 * 1024 * 1024


def text(value):
    return "" if value is None else str(value).strip()


def norm(value):
    return re.sub(r"\s+", " ", text(value)).casefold()


_ALIAS_LOOKUP = {norm(alias): field for field, aliases in ALIASES.items() for alias in aliases}


def _load(stream):
    try:
        with zipfile.ZipFile(stream) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_EXPANDED_BYTES:
                raise ValueError("Workbook expanded size exceeds the 80 MB limit.")
        stream.seek(0)
        return load_workbook(stream, read_only=True, data_only=True, keep_links=False)
    except ValueError:
        raise
    except (zipfile.BadZipFile, OSError, KeyError, TypeError) as error:
        raise ValueError("Invalid .xlsx workbook.") from error


def _headers(ws):
    row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
    if len(row) > MAX_COLUMNS:
        raise ValueError(f"Worksheet {ws.title} exceeds the {MAX_COLUMNS}-column limit.")
    return [text(value) for value in row]


def inspect(stream):
    """Return worksheet headers and safe automatic mappings for an upload preview."""
    workbook = _load(stream)
    try:
        sheets = []
        for ws in workbook.worksheets:
            headers = _headers(ws)
            if not any(headers):
                continue
            seen = {}
            columns = []
            for index, header in enumerate(headers):
                label = header or f"Column {index + 1}"
                seen[label] = seen.get(label, 0) + 1
                if seen[label] > 1:
                    label = f"{label} [{seen[label]}]"
                columns.append({
                    "index": index,
                    "label": label,
                    "header": header,
                    "automatic": _ALIAS_LOOKUP.get(norm(header), ""),
                })
            sheets.append({"name": ws.title, "columns": columns})
        if not sheets:
            raise ValueError("No worksheet contains a header row.")
        return sheets
    finally:
        workbook.close()


def extract(stream, mapping=None):
    """Read every worksheet. Explicit user mappings override aliases; unknown columns stay raw."""
    mapping = mapping or {}
    workbook = _load(stream)
    try:
        rows = []
        sheet_names = []
        for ws in workbook.worksheets:
            headers = _headers(ws)
            if not any(headers):
                continue
            sheet_names.append(ws.title)
            unique_headers = []
            seen = {}
            for index, header in enumerate(headers):
                label = header or f"Column {index + 1}"
                seen[label] = seen.get(label, 0) + 1
                if seen[label] > 1:
                    label = f"{label} [{seen[label]}]"
                unique_headers.append(label)

            indexes = {}
            for index, header in enumerate(headers):
                key = f"{ws.title}\u001f{index}"
                if key in mapping:
                    requested = text(mapping[key])
                    field = requested if requested in ALIASES else ""
                else:
                    field = _ALIAS_LOOKUP.get(norm(header), "")
                if field:
                    if field in indexes:
                        raise ValueError(
                            f"More than one column in worksheet {ws.title} maps to {FIELD_LABELS[field]}. "
                            "Choose one column for that field in the mapping preview."
                        )
                    indexes[field] = index

            mapped_fields = sorted(indexes)
            for excel_row, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
                if not any(text(value) for value in row):
                    continue
                if len(rows) >= MAX_ROWS:
                    raise ValueError(f"Maximum {MAX_ROWS:,} non-empty data rows supported across all worksheets.")
                record = {field: text(row[index]) if index < len(row) else "" for field, index in indexes.items()}
                for field in CANONICAL_FIELDS:
                    record.setdefault(field, "")
                extras = {
                    unique_headers[index]: text(row[index]) if index < len(row) else ""
                    for index in range(len(headers)) if index not in indexes.values()
                }
                metadata = {
                    "mapped_fields": mapped_fields,
                    "columns": unique_headers,
                    "values": extras,
                    "excel_row": excel_row,
                }
                record.update(
                    row_number=len(rows) + 1,
                    worksheet=ws.title,
                    extra_json=json.dumps(metadata, ensure_ascii=False, separators=(",", ":")),
                )
                if any(len(value) > 30_000 for value in record.values() if isinstance(value, str)):
                    raise ValueError(f"Worksheet {ws.title}, row {excel_row} contains a value that exceeds the 30,000-character limit.")
                rows.append(record)
        if not rows:
            raise ValueError("No non-empty data rows found in the workbook.")
        return (sheet_names[0] if len(sheet_names) == 1 else "Multiple worksheets"), rows
    finally:
        workbook.close()


def metadata(record):
    value = record.get("extra_json") or ""
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value) if value else {}
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def mapped_fields(record):
    stored = metadata(record).get("mapped_fields")
    if isinstance(stored, list):
        return {field for field in stored if field in CANONICAL_FIELDS}
    # Backward compatibility for records already stored by the earlier single-sheet release.
    return {field for field in CANONICAL_FIELDS if record.get(field) not in (None, "")}


def extra_values(record):
    values = metadata(record).get("values", {})
    return values if isinstance(values, dict) else {}


def excel_row(record):
    return metadata(record).get("excel_row") or record.get("row_number", "?")


def evidence_location(record):
    sheet = record.get("worksheet") or "Worksheet"
    return f"{sheet} · Excel row {excel_row(record)}"


def dashboard_name(record):
    name = record.get("dashboard", "")
    if name:
        return name
    return f"Dashboard name not supplied · {evidence_location(record)}"


def target(record):
    return ".".join(part for part in (text(record.get("target_schema")), text(record.get("target_object"))) if part)


def issues(record, include_cde=False):
    meta = metadata(record)
    selected_fields = mapped_fields(record)
    missing = [FIELD_LABELS[field] for field in CANONICAL_FIELDS
               if field in selected_fields and (field != "cde" or include_cde) and not record.get(field)]
    values = meta.get("values", {})
    if isinstance(values, dict):
        for label in meta.get("columns", []):
            if label not in values:
                continue
            if not include_cde and _ALIAS_LOOKUP.get(norm(label)) == "cde":
                continue
            if not text(values[label]):
                missing.append(label)
    return missing


def available_fields(rows):
    fields = set()
    for record in rows:
        fields.update(mapped_fields(record))
    return [field for field in CANONICAL_FIELDS if field in fields]


def has_cde(rows):
    return any(text(record.get("cde")) or any(
        _ALIAS_LOOKUP.get(norm(name)) == "cde" and text(value)
        for name, value in extra_values(record).items()
    ) for record in rows)


def counts(rows):
    distinct = lambda field: len({text(record.get(field)) for record in rows if text(record.get(field))})
    return {
        "KPI names": distinct("kpi"),
        "Business domains": distinct("domain"),
        "Source systems": distinct("source_system"),
        "Source objects": len({(record.get("source_system", ""), record.get("source_object", "")) for record in rows if record.get("source_object")}),
        "Consumption objects": len({target(record) for record in rows if record.get("target_object")}),
        "Field mappings": len({(record.get("source_system", ""), record.get("source_object", ""), record.get("source_field", ""), target(record), record.get("target_field", "")) for record in rows if all(record.get(field) for field in ("source_object", "source_field", "target_object", "target_field"))}),
        "Named dashboards / reports": distinct("dashboard"),
        "Rows with metadata gaps": sum(bool(issues(record, include_cde=True)) for record in rows),
    }
