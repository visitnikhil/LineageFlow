# LineageFlow

Trace a KPI from its Excel metadata to the source fields, target tables and reports that use it.

[Open the browser edition](https://lineageflow-nv.pithysardine64.chatgpt.site) · [Example workbook](docs/example.xlsx) · [MIT license](LICENSE)

## Try a trace

1. Open the browser edition. Its 12 mappings describe a fictional commerce business.
2. Select **Storefront** on the lineage map. Five rows remain. Select **Gross sales** to see the source, formula and worksheet row.
3. Open **Impact analysis**, select **Source field** and choose **orders.order_id**. The workbook connects that field to two target tables and two reports.
4. Open **Metadata quality** and select **With gaps**. Late deliveries has no owner and Discounts has no definition.
5. Use **Import Excel** to try your own mappings. To clear them, use **Manage Excel** and **Remove workbook**.

## Choose an edition

| | Browser | Flask |
| --- | --- | --- |
| Start | Hosted site or open docs/index.html | Python 3.12 and setup below |
| Data | Tab memory, cleared on reload | Session-specific SQLite or optional Oracle |
| Import | Up to 5 MB, 5,000 rows and 16 MB of worksheet XML | 15 MiB request, 20,000 rows and 80 MiB expanded |
| Mapping | Recognized headings only | Automatic aliases, manual mapping and extra fields |
| Quality | Seven core fields | Checks fields supplied by each sheet |
| Graph | Up to 10 nodes per column, all matching rows in the table | Filter by sheet, domain and KPI for detail |

Both editions read .xlsx metadata with up to 100 columns per worksheet. Each row should describe one mapping. Use the example headings in row one. For example, Source System, Source Table, Source Field, Target Table, Target Field, Dashboard and KPI. Use text for transformation expressions. Excel formulas require cached values. Use distinct qualified names for assets with the same name in different systems.

The browser edition reads ordinary Excel worksheet XML locally, skips sheets without recognized mapping headings and treats raw cell values as text. It does not evaluate formulas or reproduce Excel formatting. The overview groups recorded relationships. Select a mapping to verify a specific path. Impact analysis summarizes related assets on matching rows. Neither edition scans databases or infers undocumented relationships.

## Windows setup

Extract the whole archive. Open Command Prompt in the project folder with Python 3.12 on PATH.

```bat
python -m venv .venv
call .venv\Scripts\activate.bat
call setup.bat
call start.bat
```

For later launches double-click **start.bat**. Open [the local portal](http://127.0.0.1:8000/). Use **Manage Excel** to preview and import static/example.xlsx. Close the Waitress console to stop the server.

## Other platforms

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

## Docker

```sh
docker build -t lineageflow .
docker run --rm -p 127.0.0.1:8000:8000 lineageflow
```

Default container storage is temporary. Use a writable volume at /srv/lineageflow/instance to persist SQLite and provide a stable, random SECRET_KEY using your host's secrets manager if sessions should survive restarts.

## Optional Oracle backend

Install the driver with `python -m pip install oracledb`. Copy .env.example to .env if necessary. Set LF_BACKEND to oracle and supply ORACLE_DSN, ORACLE_USER and ORACLE_PASSWORD. Use a dedicated empty schema with permission and quota to create LF_SNAPSHOTS. This edition does not migrate legacy tables. It stores one JSON snapshot per signed browser session. The Oracle adapter needs validation against your own database.

## Storage and privacy

The Flask app starts empty. It stores imported metadata including filenames and additional columns in a database on the server. A session cookie selects an isolated workspace. Tabs in one browser profile share that cookie. Snapshots expire 24 hours after import and are cleaned up at startup or during later requests. Closing a browser does not guarantee immediate deletion. Use **Remove Excel** to delete an active snapshot. SQLite is not encrypted by this app.

The Flask server is intended for local use. Before sharing it on a network, provide authentication, HTTPS, LF_HTTPS=1, a stable random SECRET_KEY, access controls and request limits. Avoid real customer files on a public demo. Do not commit credentials, private workbooks or database files.

## Development

Run the following inside the activated Python environment using the default SQLite settings.

```sh
python -m unittest discover -s tests -v
python check_live.py
```

The browser edition is plain HTML, JS and CSS under docs. You can serve it with `python -m http.server 8080 --bind 127.0.0.1 --directory docs`. The public host adds a source ZIP beside the HTML. To contribute, reproduce the issue with synthetic data, add a regression test, run the suite and describe the change in a pull request. Report sensitive issues privately to the maintainer.

## Third-party software

The application is MIT licensed. Bundled third-party components retain their own notices.

- [fflate](docs/fflate-LICENSE.txt) 0.8.4 reads ZIP entries in the browser.
- [Lucide](docs/lucide-LICENSE.txt) 0.468.0 supplies interface icons.
- [Cytoscape.js](static/vendor/cytoscape.min.js) includes its license in the distributed file.
