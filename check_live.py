"""Verify the pages of a fresh browser session."""
import sys
from app import app
client, failed = app.test_client(), 0
paths = ["/", "/glossary", "/catalogue", "/quality", "/upload"]
paths += [f"/lineage?tab={t}" for t in ("end-to-end", "table-level", "column-level", "impact-analysis")]

for path in paths:
    code = client.get(path).status_code
    failed += code != 200
    print("OK  " if code == 200 else "FAIL", code, path)
sys.exit(1 if failed else 0)
