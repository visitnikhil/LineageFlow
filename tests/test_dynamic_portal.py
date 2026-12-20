import io
import json
import re
import unittest
from unittest.mock import patch

from openpyxl import Workbook

from app import create_app
from extraction import evidence_location, extract, has_cde, inspect, issues
from graph import impact_analysis, impact_options
from repository import OracleRepository


def workbook_bytes(cde_value=""):
    workbook = Workbook()
    first = workbook.active
    first.title = "Policy KPIs"
    first.append([
        "Domain", "KPI Name", "Source System", "Source Table", "Source Field",
        "Consumption Layer - Table", "Consumption Layer - Field Name", "Forumula",
        "CDE", "Dashboard/Report Name", "Owner ID",
    ])
    first.append(["Policy", "Loss Ratio", "PAS", "policy_facts", "loss_amt", "gold_policy", "loss_ratio", "SUM(loss_amt)", cde_value, "", "steward-17"])
    second = workbook.create_sheet("Risk Metrics")
    second.append([
        "Business Domain", "KPI", "Source System", "Source Object", "Source Column",
        "Target Object", "Target Column", "Critical Data Element",
    ])
    second.append(["Risk", "Fraud Rate", "SAS", "fraud_events", "risk_flag", "gold_fraud", "fraud_rate", "" if not cde_value else "Y"])
    stream = io.BytesIO()
    workbook.save(stream)
    workbook.close()
    stream.seek(0)
    return stream


class MemoryRepository:
    def __init__(self, filename="portal.xlsx", sheet="Multiple worksheets", rows=None):
        self.filename = filename
        self.sheet = sheet
        self.rows = list(rows or [])
        self.unrelated_oracle_rows = ["keep me"]

    def snapshot(self):
        return self.filename, self.sheet, [dict(row) for row in self.rows]

    def replace(self, filename, sheet, rows):
        self.filename, self.sheet, self.rows = filename, sheet, [dict(row) for row in rows]

    def remove_active(self):
        if not self.filename:
            return False
        self.filename, self.sheet, self.rows = None, None, []
        return True


class ExtractionTests(unittest.TestCase):
    def test_all_sheets_aliases_unknown_columns_and_cde_state(self):
        sheet, rows = extract(workbook_bytes())
        self.assertEqual(sheet, "Multiple worksheets")
        self.assertEqual(len(rows), 2)
        self.assertEqual([row["worksheet"] for row in rows], ["Policy KPIs", "Risk Metrics"])
        self.assertEqual(rows[0]["formula"], "SUM(loss_amt)")
        row_metadata = json.loads(rows[0]["extra_json"])
        self.assertIn("Owner ID", row_metadata["values"])
        self.assertEqual(row_metadata["excel_row"], 2)
        self.assertFalse(has_cde(rows))
        self.assertNotIn("CDE", issues(rows[0], include_cde=False))
        self.assertEqual(evidence_location(rows[0]), "Policy KPIs · Excel row 2")

    def test_preview_and_explicit_mapping_for_unfamiliar_header(self):
        preview = inspect(workbook_bytes())
        self.assertEqual([item["name"] for item in preview], ["Policy KPIs", "Risk Metrics"])
        self.assertEqual(preview[0]["columns"][7]["automatic"], "formula")
        mapping = {"Policy KPIs\u001f10": "owner"}
        _, rows = extract(workbook_bytes(), mapping=mapping)
        self.assertEqual(rows[0]["owner"], "steward-17")
        self.assertNotIn('"Owner ID":"steward-17"', rows[0]["extra_json"])

    def test_populated_cde_is_detected(self):
        _, rows = extract(workbook_bytes("Y"))
        self.assertTrue(has_cde(rows))
        self.assertNotIn("CDE", issues(rows[0], include_cde=True))


class PortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.empty_cde_rows = extract(workbook_bytes())
        _, cls.populated_cde_rows = extract(workbook_bytes("Y"))

    def setUp(self):
        self.repository = MemoryRepository(rows=self.empty_cde_rows)
        self.app = create_app(self.repository)
        self.app.config.update(TESTING=True, SECRET_KEY="isolated-test-key")
        self.client = self.app.test_client()

    def _csrf(self):
        body = self.client.get("/upload").data.decode("utf-8")
        return re.search(r'<meta name="csrf-token" content="([^"]+)"', body).group(1)

    def test_pages_domain_navigation_tooltips_and_original_header_cleanup(self):
        for path in (
            "/", "/glossary", "/catalogue", "/quality", "/upload",
            "/domains/Policy", "/lineage?tab=end-to-end", "/lineage?tab=table-level",
            "/lineage?tab=column-level", "/lineage?tab=impact-analysis",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
        dashboard = self.client.get("/").data.decode("utf-8")
        self.assertIn('data-tooltip-title="Metadata rows"', dashboard)
        tooltip_response = self.client.get("/static/js/portal_tooltips.js")
        self.assertIn("aria-describedby", tooltip_response.get_data(as_text=True))
        tooltip_response.close()
        self.assertIn("LineageFlow", dashboard)
        self.assertIn("Data Lineage Explorer", self.client.get("/").data.decode("utf-8"))
        self.assertIn("Policy", self.client.get("/domains/Policy").data.decode("utf-8"))
        self.assertIn("Owner ID", self.client.get("/catalogue").data.decode("utf-8"))

    def test_dashboard_field_mapping_preview_keeps_full_paths_and_filters(self):
        from html import unescape
        response = self.client.get("/?source_system=PAS")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        match = re.search(r'data-tooltip-title="Field mappings"[^>]*data-tip="([^"]*)"', body)
        self.assertIsNotNone(match)
        tip = json.loads(unescape(match.group(1)))
        self.assertEqual(tip["r"], [["loss_amt", "loss_ratio"]])
        self.assertEqual(tip["full"], [["PAS.policy_facts.loss_amt", "gold_policy.loss_ratio"]])
        self.assertNotIn("data-more=", body)

    def test_lineage_cascading_filters_and_tab_state(self):
        for tab in ("end-to-end", "table-level", "column-level", "impact-analysis"):
            body = self.client.get("/lineage", query_string={"tab": tab, "worksheet": "v:Policy KPIs"}).get_data(as_text=True)
            self.assertIn('name="worksheet" data-lineage-stage="0"', body)
            self.assertIn('name="domain" data-lineage-stage="1"', body)
            self.assertIn('name="kpi_type" data-lineage-stage="2"', body)
            self.assertIn('name="kpi" data-lineage-stage="3"', body)
            self.assertNotIn('name="combo"', body)
            self.assertNotIn('value="v:Risk"', body)
            self.assertIn('value="v:Loss Ratio"', body)
            self.assertNotIn('value="v:Fraud Rate"', body)

    def test_dashboard_tooltip_counts_and_expansion_data(self):
        from html import unescape
        self.repository.rows = [dict(self.empty_cde_rows[0], kpi=f"KPI {i}", source_field=f"field_{i}") for i in range(8)]
        body = self.client.get("/").get_data(as_text=True)
        def tip(title):
            match = re.search(r'data-tooltip-title="' + re.escape(title) + r'"[^>]*data-tip="([^"]*)"', body)
            return json.loads(unescape(match.group(1)))
        self.assertEqual(tip("Source Systems")["h"], ["System Name"])
        self.assertEqual(tip("Source Objects")["h"], ["Table Name"])
        self.assertEqual(tip("Consumption Objects")["h"], ["Table Name"])
        self.assertEqual(tip("Business domains")["h"], ["Domain", "KPI Count"])
        self.assertEqual(len(tip("Field mappings")["r"]), 8)
        self.assertNotIn("data-more=", body)

    def test_domain_summary_includes_unassigned_records(self):
        self.repository.rows[1]["domain"] = ""
        body = self.client.get("/").get_data(as_text=True)
        self.assertIn("Domain Not Supplied", body)
        self.assertIn("has=missing_domain", body)
        quality = self.client.get("/quality?has=missing_domain").get_data(as_text=True)
        self.assertIn("Fraud Rate", quality)
        self.assertNotIn("Loss Ratio", quality)

    def test_unknown_dashboard_label_and_selected_clean_flow(self):
        body = self.client.get("/lineage?tab=end-to-end&select=1").data.decode("utf-8")
        self.assertNotIn("Dashboard name not supplied", body)
        self.assertIn("class=\"lp-flow-node", body)
        self.assertNotIn("id=\"cy\"", body)
        self.assertIn("Field mapping recorded in this workbook row", body)

    def test_cde_hidden_in_other_views_when_blank_but_included_in_quality(self):
        for path in ("/glossary", "/catalogue", "/lineage?tab=column-level"):
            with self.subTest(path=path):
                self.assertNotIn("CDE", self.client.get(path).data.decode("utf-8"))
        for path in ("/quality", "/"):
            self.assertIn("CDE", self.client.get(path).data.decode("utf-8"))
        self.repository.rows = [dict(row) for row in self.populated_cde_rows]
        for path in ("/glossary", "/catalogue", "/quality", "/lineage?tab=column-level", "/"):
            with self.subTest(path=path):
                self.assertIn("CDE", self.client.get(path).data.decode("utf-8"))

    def test_quality_counts_blank_cde_only_when_column_is_supplied(self):
        from html import unescape
        workbook = Workbook()
        ws = workbook.active
        ws.title = "Metrics"
        ws.append(["Domain", "KPI", "CDE"])
        ws.append(["Policy", "KPI A", ""])
        ws.append(["Policy", "KPI B", "Y"])
        other = workbook.create_sheet("No CDE")
        other.append(["Domain", "KPI"])
        other.append(["Claims", "KPI C"])
        stream = io.BytesIO()
        workbook.save(stream)
        workbook.close()
        _, rows = extract(stream)
        self.repository.rows = rows
        body = self.client.get("/").get_data(as_text=True)
        def tip(title):
            match = re.search(r'data-tooltip-title="' + re.escape(title) + r'"[^>]*data-tip="([^"]*)"', body)
            return json.loads(unescape(match.group(1)))
        self.assertEqual(tip("Rows Missing")["r"], [["Metrics", "CDE", 1]])
        self.assertEqual(tip("Optional Metadata Completeness")["r"], [["CDE", "1 / 2"]])
        missing = self.client.get("/quality?has=missing").get_data(as_text=True)
        self.assertIn("KPI A", missing)
        self.assertNotIn("KPI B", missing)
        self.assertNotIn("KPI C", missing)
        # When CDE is entirely blank it remains applicable, and is not
        # added to sheets that did not supply that column.
        self.repository.rows[1]["cde"] = ""
        body = self.client.get("/").get_data(as_text=True)
        self.assertEqual(tip("Rows Missing")["r"], [["Metrics", "CDE", 2]])
        self.assertEqual(tip("Optional Metadata Completeness")["r"], [["CDE", "0 / 2"]])
        self.assertEqual(tip("Complete Records")["r"], [["Metrics", "0 / 2"], ["No CDE", "1 / 1"]])

    def test_upload_preview_uses_csrf_and_returns_dynamic_headers(self):
        self.assertEqual(self.client.post("/api/workbook/preview").status_code, 403)
        response = self.client.post(
            "/api/workbook/preview",
            data={"csrf": self._csrf(), "workbook": (workbook_bytes(), "metadata.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(len(payload["sheets"]), 2)
        self.assertTrue(any(column["header"] == "Owner ID" for column in payload["sheets"][0]["columns"]))

    def test_remove_requires_csrf_and_resets_only_active_upload_context(self):
        self.assertEqual(self.client.post("/upload", data={"action": "remove"}).status_code, 403)
        response = self.client.post("/upload", data={"csrf": self._csrf(), "action": "remove"})
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(self.repository.filename)
        self.assertEqual(self.repository.rows, [])
        self.assertEqual(self.repository.unrelated_oracle_rows, ["keep me"])
        dashboard = self.client.get("/").data.decode("utf-8")
        self.assertIn("No workbook is active", dashboard)

    def test_impact_paths_use_only_named_recorded_entities(self):
        options = impact_options(self.empty_cde_rows)
        source = next(item for item in options if item["kind"] == "Source field" and item["label"] == "loss_amt")
        result = impact_analysis(self.empty_cde_rows, source["id"], "downstream")
        self.assertTrue(result["paths"])
        self.assertFalse(any(item["kind"] == "Dashboard / report" for item in result["affected"]))
        self.assertTrue(any("gold_policy" in step["label"] for path in result["paths"] for step in path["steps"]))


class OracleRemovalScopeTests(unittest.TestCase):
    def test_remove_uses_only_portal_metadata_and_active_pointer(self):
        class Cursor:
            def __init__(self):
                self.statements = []
                self.rowcount = 0

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def execute(self, statement, params):
                self.params = params
                self.statements.append(statement)
                if statement.startswith("DELETE FROM LF_SNAPSHOTS"):
                    self.rowcount = 1

            def fetchone(self):
                return ("active.xlsx",)

        class Connection:
            def __init__(self):
                self.cursor_object = Cursor()
                self.commits = 0
                self.rollbacks = 0

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def cursor(self):
                return self.cursor_object

            def commit(self):
                self.commits += 1

            def rollback(self):
                self.rollbacks += 1

        connection = Connection()
        repository = OracleRepository()
        with patch.object(repository, "connect", return_value=connection), patch("repository.session", {"workspace":"test-session"}):
            self.assertTrue(repository.remove_active())
        self.assertEqual(connection.commits, 1)
        self.assertEqual(connection.rollbacks, 0)
        self.assertEqual(connection.cursor_object.statements, ["DELETE FROM LF_SNAPSHOTS WHERE WORKSPACE=:1"])
        self.assertEqual(connection.cursor_object.params, ["test-session"])


if __name__ == "__main__":
    unittest.main()
