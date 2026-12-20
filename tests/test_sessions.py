import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from repository import SQLiteRepository


class IsolationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = SQLiteRepository(Path(directory.name) / "work.db")
        self.repo.initialize()
        self.app = create_app(self.repo)
        self.app.testing = True
        self.a, self.b = self.app.test_client(), self.app.test_client()
        self.sample = (Path(__file__).resolve().parents[1] / "static/example.xlsx").read_bytes()

    def post(self, client, **data):
        client.get("/")
        with client.session_transaction() as sess:
            data["csrf"] = sess["csrf"]
        return client.post("/upload", data=data, follow_redirects=True)

    def test_separate_imports_and_removal(self):
        for client, name in [(self.a,"alice.xlsx"), (self.b,"bob.xlsx")]:
            response = self.post(client, workbook=(io.BytesIO(self.sample),name))
            self.assertIn(b"Imported 12 rows",response.data)
            self.assertIn(b"Gross sales",client.get("/glossary").data)
            for path in ["/", "/catalogue", "/glossary", "/quality", "/domains/Sales", "/upload"] + [
                    "/lineage?tab="+tab for tab in ("end-to-end","table-level","column-level","impact-analysis")]:
                self.assertEqual(client.get(path).status_code,200)
        self.assertNotIn(b"alice.xlsx",self.b.get("/").data)
        self.assertNotIn(b"bob.xlsx",self.a.get("/").data)
        self.post(self.b,action="remove")
        self.assertNotIn(b"Gross sales",self.b.get("/glossary").data)
        self.assertIn(b"alice.xlsx",self.a.get("/").data)

    def test_failed_replacement_preserves_data(self):
        self.post(self.a,workbook=(io.BytesIO(self.sample),"alice.xlsx"))
        self.post(self.a,replace="yes",workbook=(io.BytesIO(b"bad"),"bad.xlsx"))
        self.assertIn(b"alice.xlsx",self.a.get("/").data)

    def test_expiry(self):
        self.post(self.a,workbook=(io.BytesIO(self.sample),"old.xlsx"))
        with sqlite3.connect(self.repo.path) as db:
            db.execute("UPDATE lf_snapshots SET expires=0")
        self.assertNotIn(b"old.xlsx",self.a.get("/").data)

    def test_invalid_token(self):
        self.assertEqual(self.a.post("/upload",data={"csrf":"é"}).status_code,403)
