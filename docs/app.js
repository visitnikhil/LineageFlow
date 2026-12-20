const $ = (id) => document.getElementById(id);
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const icon = (name) => icons[name] || "";
document
  .querySelectorAll("[data-icon]")
  .forEach((el) => el.insertAdjacentHTML("afterbegin", icon(el.dataset.icon)));
const views = [
  [
    "Overview",
    "layout-dashboard",
    "Workspace overview",
    "Explore the connections between your data sources and reports.",
  ],
  [
    "Data lineage",
    "workflow",
    "Data lineage",
    "Select a node to trace the workbook rows behind its connections.",
  ],
  [
    "Impact analysis",
    "git-fork",
    "Impact analysis",
    "Choose an asset to see the upstream inputs and downstream reports recorded for it.",
  ],
  [
    "Domains",
    "boxes",
    "Business domains",
    "Select a domain to inspect its mappings in the catalogue.",
  ],
  [
    "Business glossary",
    "book-open",
    "Business glossary",
    "Find definitions, calculation rules and owners for each KPI.",
  ],
  [
    "Data catalogue",
    "library",
    "Data catalogue",
    "Inspect source and target fields across worksheets.",
  ],
  [
    "Metadata quality",
    "shield-check",
    "Metadata quality",
    "Check each row for missing domain, KPI, definition, owner, tables and report.",
  ],
  [
    "Manage Excel",
    "file-spreadsheet",
    "Manage Excel",
    "Your workbook stays in this tab. Refreshing the page restores the example.",
  ],
];
const labels = {
  domain: "Domain",
  kpi: "KPI",
  source_system: "Source system",
  source_object: "Source table",
  source_field: "Source field",
  target_object: "Target table",
  target_field: "Target field",
  dashboard: "Report",
  owner: "Owner",
  definition: "Definition",
  formula: "Formula",
  semantic_model: "Semantic model",
  source_type: "Source type",
  target_type: "Target type",
  target_schema: "Target schema",
  kpi_type: "KPI type",
  cde: "CDE",
  sheet: "Worksheet",
  row: "Row",
  missing: "Missing fields",
};
const required = [
  "domain",
  "kpi",
  "owner",
  "definition",
  "source_object",
  "target_object",
  "dashboard",
];
const missing = (r) => required.filter((k) => !r[k]).map((k) => labels[k]);
let data = [],
  filename = "",
  example = false,
  view = 0,
  domain = "",
  level = 0,
  focus = null,
  query = "",
  page = 0,
  mode = "all",
  rows = [],
  filtered = [],
  cols = [];
const distinct = (list, key) => [
  ...new Set(list.map((r) => r[key]).filter(Boolean)),
];
const opts = (list, selected) =>
  list
    .map(
      (s) =>
        "<option " +
        (s === selected ? "selected" : "") +
        ' value="' +
        esc(s) +
        '">' +
        esc(s) +
        "</option>",
    )
    .join("");
const btn = (name, t, i, c = "") =>
  '<button class="' +
  c +
  '" data-action="' +
  name +
  '">' +
  icon(i) +
  esc(t) +
  "</button>";
const openDialog = (title, html) => {
  $("dialogTitle").textContent = title;
  $("content").innerHTML = html;
  if (!$("dialog").open) $("dialog").showModal();
};
$("close").onclick = () => $("dialog").close();
$("menu").onclick = () => document.body.classList.add("open");
$("shade").onclick = $("closeNav").onclick = () =>
  document.body.classList.remove("open");
$("domain").onchange = (e) => {
  domain = e.target.value;
  navigate(view);
};
$("upload").onclick = () => openDialog("Import Excel", importer());
function importer() {
  return (
    '<div class="importer"><label class="drop">' +
    icon("file-spreadsheet") +
    '<b>Choose an Excel workbook</b><span>.xlsx · 5 MB maximum · 5,000 rows</span><input type="file" accept=".xlsx" id="input" aria-label="Excel workbook"></label><p role="alert" id="error"></p><p>Use the first row for headers. Importing replaces this tab’s view. Your file stays on your device.</p><a href="example.xlsx" download>' +
    icon("download") +
    "Download example workbook</a></div>"
  );
}
function setData(list, name, isSample = false) {
  data = list;
  filename = name;
  example = isSample;
  domain = "";
  level = 0;
  $("dialog").close();
  navigate(list.length ? 0 : 7);
}
function loadExample() {
  setData(normalize(sample, "Commerce"), "example.xlsx", true);
}
document.addEventListener("change", async (e) => {
  if (e.target.id !== "input") return;
  const file = e.target.files[0];
  if (!file) return;
  const error = $("error");
  try {
    if (!/\.xlsx$/i.test(file.name) || file.size > 5 * 1024 * 1024)
      throw Error("Select an .xlsx file smaller than 5 MB.");
    error.textContent = "Reading workbook…";
    const parsed = parseWorkbook(new Uint8Array(await file.arrayBuffer()));
    if (error.isConnected) setData(parsed, file.name);
  } catch (err) {
    error.textContent = err.message || "Unable to open this workbook.";
    e.target.value = "";
  }
});
function navigate(n) {
  view = n;
  query = "";
  focus = null;
  page = 0;
  mode = "all";
  document.body.classList.remove("open");
  const [name, , title, sub] = views[n];
  $("nav").innerHTML = views
    .map(
      ([label, i], j) =>
        (j === 0
          ? "<small>Workspace</small>"
          : j === 3
            ? "<small>Governance</small>"
            : j === 7
              ? "<small>Data source</small>"
              : "") +
        '<button data-view="' +
        j +
        '" ' +
        (n === j ? 'aria-current="page"' : "") +
        ">" +
        icon(i) +
        label +
        "</button>",
    )
    .join("");
  $("crumb").textContent = name;
  $("title").textContent = title;
  $("sub").textContent = sub;
  $("badge").textContent = example
    ? "Sample data"
    : filename
      ? "Local workbook"
      : "No workbook";
  $("domain").innerHTML =
    '<option value="">All domains</option>' +
    opts(distinct(data, "domain").sort(), domain);
  $("filters").hidden = [3, 7].includes(n) || !data.length;
  $("file").innerHTML =
    icon("file-spreadsheet") +
    "<div><b>" +
    esc(filename || "No workbook") +
    "</b><span>" +
    data.length +
    " mappings</span></div>";
  rows =
    domain && ![3, 7].includes(view)
      ? data.filter((r) => r.domain === domain)
      : data;
  render();
  window.scrollTo(0, 0);
}
const stat = (label, num, i, color, to) =>
  '<button class="stat" data-view="' +
  to +
  '"><i class="' +
  color +
  '">' +
  icon(i) +
  "</i><span>" +
  label +
  "</span><b>" +
  num +
  "</b></button>";
function render() {
  const p = $("panel");
  if (view === 7 || !data.length) {
    p.innerHTML =
      '<section class="manage card">' +
      (filename
        ? "<h2>" +
          esc(filename) +
          "</h2><p>" +
          data.length +
          " mappings across " +
          distinct(data, "sheet").length +
          " worksheet(s).</p>"
        : "") +
      importer() +
      '<div class="actions">' +
      btn("sample", "Load example", "file-spreadsheet") +
      (filename ? btn("remove", "Remove workbook", "trash-2") : "") +
      "</div></section>";
    return;
  }
  if (view === 3) {
    p.innerHTML =
      '<div class="domains">' +
      distinct(rows, "domain")
        .sort()
        .map((d) => {
          const list = rows.filter((r) => r.domain === d);
          return (
            '<button class="card" data-domain="' +
            esc(d) +
            '">' +
            icon("boxes") +
            "<strong>" +
            esc(d) +
            "</strong>" +
            list.length +
            " mappings · " +
            distinct(list, "kpi").length +
            " KPIs · " +
            distinct(list, "dashboard").length +
            " reports</button>"
          );
        })
        .join("") +
      "</div>" +
      (rows.some((r) => !r.domain)
        ? "<p>" +
          rows.filter((r) => !r.domain).length +
          " mappings have no domain.</p>"
        : "");
    return;
  }
  p.innerHTML =
    (view === 0
      ? '<div class="stats">' +
        stat(
          "Source systems",
          distinct(rows, "source_system").length,
          "database",
          "blue",
          5,
        ) +
        stat(
          "Target tables",
          distinct(rows, "target_object").length,
          "table-2",
          "teal",
          5,
        ) +
        stat(
          "Reports",
          distinct(rows, "dashboard").length,
          "panels-top-left",
          "orange",
          1,
        ) +
        stat(
          "KPIs",
          distinct(rows, "kpi").length,
          "chart-no-axes-column",
          "purple",
          4,
        ) +
        "</div>"
      : "") +
    (view < 2
      ? '<section class="card graph"><div class="cardhead"><h2>' +
        (view === 0 ? "Lineage map" : "Explore mappings") +
        '</h2><div class="seg">' +
        ["End-to-end", "Tables", "Columns"]
          .map(
            (t, j) =>
              '<button data-level="' +
              j +
              '" aria-pressed="' +
              (level === j) +
              '">' +
              t +
              "</button>",
          )
          .join("") +
        '</div></div><div id="map"></div></section>'
      : "") +
    (view === 2 ? '<section class="card impact" id="impact"></section>' : "") +
    (view === 6
      ? '<div class="stats">' +
        stat("Total rows", rows.length, "rows-3", "blue", 5) +
        stat(
          "Complete rows",
          rows.filter((r) => !missing(r).length).length,
          "circle-check",
          "teal",
          6,
        ) +
        stat(
          "With gaps",
          rows.filter((r) => missing(r).length).length,
          "list-checks",
          "orange",
          6,
        ) +
        stat(
          "Complete",
          Math.round(
            (100 * rows.filter((r) => !missing(r).length).length) / rows.length,
          ) + "%",
          "shield-check",
          "purple",
          6,
        ) +
        "</div>"
      : "") +
    '<section class="card records"><div class="cardhead"><h2>' +
    (view === 0
      ? "KPI mappings"
      : view === 2
        ? "Related mappings"
        : view === 4
          ? "Business terms"
          : view === 5
            ? "Field mappings"
            : view === 6
              ? "Row checks"
              : "Mapping details") +
    ' <span id="count"></span></h2><div class="actions">' +
    (view === 6
      ? '<select id="quality" aria-label="Quality filter"><option value="all">All rows</option><option value="gaps">With gaps</option><option value="complete">Complete</option></select>'
      : "") +
    '<label class="search">' +
    icon("search") +
    '<input id="q" type="search" placeholder="Search mappings" aria-label="Search mappings"></label></div></div><div id="results"></div></section>';
  if (view < 2) draw();
  if (view === 2) impact();
  if (view === 6)
    $("quality").onchange = (e) => {
      mode = e.target.value;
      page = 0;
      table();
    };
  $("q").value = query;
  $("q").oninput = (e) => {
    page = 0;
    query = e.target.value;
    table();
  };
  table();
}
const groups = [
  ["source_system", "target_object", "dashboard"],
  ["source_object", "target_object", "dashboard"],
  ["source_field", "target_field", "kpi"],
];
const colors = ["blue", "teal", "orange"];
const names = ["database", "table-2", "panels-top-left"];
const nodeValue = (r, k) =>
  r[k]
    ? (k === "source_field" && r.source_object
        ? r.source_object + "."
        : k === "target_field" && r.target_object
          ? r.target_object + "."
          : "") + r[k]
    : "";
const match = (r) => !focus || nodeValue(r, focus.key) === focus.value;
let nodes = [];
function draw() {
  const keys = groups[level];
  nodes = [];
  const lists = keys.map((key) => {
    const all = [
      ...new Set(rows.map((r) => nodeValue(r, key)).filter(Boolean)),
    ];
    return all.map((value) => ({ value, key, total: 0, hot: false }));
  });
  const dicts = lists.map((list) => new Map(list.map((n) => [n.value, n])));
  const links = new Map();
  for (const r of rows) {
    const chain = keys.map((k, j) => dicts[j].get(nodeValue(r, k)));
    chain.forEach((n, j) => {
      if (!n) return;
      n.total++;
      n.hot ||= match(r);
      const b = chain[j + 1];
      if (!b) return;
      const id = JSON.stringify([j, n.value, b.value]);
      if (!links.has(id)) links.set(id, { a: n, b, hot: false, j });
      links.get(id).hot ||= match(r);
    });
  }
  const max = 10,
    shown = lists.map((list) =>
      list.sort((a, b) => Number(b.hot) - Number(a.hot)).slice(0, max),
    );
  const height = Math.max(
    235,
    Math.max(...shown.map((l) => l.length)) * 62 + 8,
  );
  const x = [3, 39, 75];
  let html = "";
  shown.forEach((list, j) => {
    html +=
      '<div class="colname" style="left:' +
      x[j] +
      '%">' +
      labels[keys[j]] +
      "s</div>";
    list.forEach((n, i) => {
      n.y = 36 + ((i + 0.5) * height) / list.length;
      const id = nodes.push(n) - 1;
      html +=
        '<button data-node="' +
        id +
        '" class="node ' +
        colors[j] +
        (n.hot ? "" : " faded") +
        (focus?.key === n.key && focus.value === n.value ? " chosen" : "") +
        '" style="left:' +
        x[j] +
        "%;top:" +
        n.y +
        'px" title="' +
        esc(n.value) +
        '">' +
        icon(names[j]) +
        "<span>" +
        esc(n.value) +
        "</span><em>" +
        n.total +
        "</em></button>";
    });
  });
  const lines = [...links.values()]
    .filter((l) => l.a.y && l.b.y)
    .sort((a, b) => Number(a.hot) - Number(b.hot))
    .map(({ a, b, j, hot }) => {
      const start = (x[j] + 22) * 10,
        end = x[j + 1] * 10;
      return (
        '<path d="M' +
        start +
        " " +
        a.y +
        " C " +
        (start + 72) +
        " " +
        a.y +
        " " +
        (end - 72) +
        " " +
        b.y +
        " " +
        end +
        " " +
        b.y +
        '" fill="none" stroke="' +
        (hot ? (j ? "#4db6aa" : "#8c8df2") : "#e3e7ee") +
        '" stroke-width="' +
        (focus && hot ? 3 : 1.8) +
        '" vector-effect="non-scaling-stroke"/>'
      );
    })
    .join("");
  $("map").innerHTML =
    '<div class="scroller"><div class="canvas" style="height:' +
    (height + 44) +
    'px"><svg width="100%" height="100%" viewBox="0 0 1000 ' +
    (height + 44) +
    '" preserveAspectRatio="none" aria-hidden="true">' +
    lines +
    "</svg>" +
    html +
    '</div></div><div class="hint">' +
    (focus
      ? btn("clear", "Clear selection", "x")
      : "Select a node to filter mappings.") +
    (lists.some((l) => l.length > max)
      ? " Showing up to 10 nodes per column."
      : "") +
    (!lines ? " No connected pairs in this view." : "") +
    "</div>";
}
function impact() {
  const fields = [
    "source_system",
    "source_object",
    "source_field",
    "target_object",
    "target_field",
    "semantic_model",
    "dashboard",
    "kpi",
  ].filter((k) => rows.some((r) => r[k]));
  if (!fields.length) {
    $("impact").textContent = "No mapped assets.";
    return;
  }
  const key = focus?.key || fields[0];
  const values = [
    ...new Set(rows.map((r) => nodeValue(r, key)).filter(Boolean)),
  ];
  focus = focus || { key, value: values[0] };
  const relevant = rows.filter(match);
  function summary(keys) {
    return (
      keys
        .map((k) => {
          const vals = distinct(relevant, k);
          return vals.length
            ? "<p><b>" +
                labels[k] +
                "</b> " +
                esc(vals.slice(0, 12).join(", ")) +
                (vals.length > 12 ? " …" : "") +
                "</p>"
            : "";
        })
        .join("") || "<p>No other assets recorded.</p>"
    );
  }
  $("impact").innerHTML =
    '<div class="actions"><select aria-label="Asset type" id="kind">' +
    fields
      .map(
        (k) =>
          '<option value="' +
          k +
          '" ' +
          (key === k ? "selected" : "") +
          ">" +
          labels[k] +
          "</option>",
      )
      .join("") +
    '</select><select aria-label="Asset" id="asset">' +
    opts(values, focus.value) +
    '</select></div><div class="split"><div><h2>Upstream</h2>' +
    summary(fields.slice(0, fields.indexOf(key))) +
    "</div><div><h2>Downstream</h2>" +
    summary(fields.slice(fields.indexOf(key) + 1)) +
    "</div></div>";
  $("kind").onchange = (e) => {
    const key = e.target.value;
    focus = { key, value: rows.map((r) => nodeValue(r, key)).find(Boolean) };
    page = 0;
    impact();
    table();
  };
  $("asset").onchange = (e) => {
    focus = { key, value: e.target.value };
    page = 0;
    impact();
    table();
  };
}
function table() {
  cols = {
    4: ["kpi", "definition", "domain", "owner", "formula"],
    5: [
      "source_system",
      "source_object",
      "source_field",
      "target_object",
      "target_field",
      "semantic_model",
    ],
    6: ["kpi", "domain", "sheet", "row", "missing"],
  }[view] || ["kpi", "domain", "source_object", "target_object", "dashboard"];
  filtered = rows.filter(
    (r) =>
      match(r) &&
      (mode === "all" || (mode === "gaps") === !!missing(r).length) &&
      (!query ||
        Object.values(r).some((v) =>
          v.toLowerCase().includes(query.toLowerCase()),
        )),
  );
  $("count").textContent = filtered.length;
  const start = page * 25;
  $("results").innerHTML =
    '<div class="scroller"><table><thead><tr>' +
    cols.map((k) => "<th>" + labels[k] + "</th>").join("") +
    "</tr></thead><tbody>" +
    filtered
      .slice(start, start + 25)
      .map(
        (r, i) =>
          '<tr data-row="' +
          (start + i) +
          '">' +
          cols
            .map((k, j) => {
              const value = esc(
                k === "missing"
                  ? missing(r).join(", ") || "Complete"
                  : r[k] || "—",
              );
              return (
                "<td>" +
                (!j
                  ? '<button data-row="' +
                    (start + i) +
                    '">' +
                    value +
                    "</button>"
                  : k === "domain"
                    ? '<span class="tag">' + value + "</span>"
                    : value) +
                "</td>"
              );
            })
            .join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>" +
    (filtered.length ? "" : '<p class="empty">No matching mappings.</p>') +
    (filtered.length > 25
      ? '<div class="pager">' +
        (page ? btn("prev", "Previous") : "") +
        " Page " +
        (page + 1) +
        " of " +
        Math.ceil(filtered.length / 25) +
        (start + 25 < filtered.length ? btn("next", "Next") : "") +
        "</div>"
      : "");
}
document.addEventListener("click", (e) => {
  const el = e.target.closest("button,[data-row]");
  if (!el) return;
  const d = el.dataset;
  if (d.view !== undefined) navigate(+d.view);
  if (d.domain !== undefined) {
    domain = d.domain;
    navigate(5);
  }
  if (d.level !== undefined) {
    level = +d.level;
    focus = null;
    page = 0;
    render();
  }
  if (d.node !== undefined) {
    const n = nodes[+d.node];
    focus =
      focus?.key === n.key && focus.value === n.value
        ? null
        : { key: n.key, value: n.value };
    page = 0;
    draw();
    table();
  }
  if (d.row !== undefined) {
    const r = filtered[+d.row];
    openDialog(
      r.kpi || "Mapping details",
      "<dl>" +
        Object.entries(labels)
          .filter(([key]) => key in r)
          .map(
            ([key, label]) =>
              "<dt>" + label + "</dt><dd>" + esc(r[key] || "—") + "</dd>",
          )
          .join("") +
        "</dl>",
    );
  }
  if (d.action === "clear") {
    focus = null;
    page = 0;
    draw();
    table();
  }
  if (d.action === "sample") loadExample();
  if (d.action === "remove") setData([], "");
  if (d.action === "prev" || d.action === "next") {
    page += d.action === "prev" ? -1 : 1;
    table();
  }
});
loadExample();
