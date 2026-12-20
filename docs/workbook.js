// Parse the tabular parts of an XLSX locally. No macros, external links or formula evaluation.
function parseWorkbook(input) {
  let bytes = 0;
  const files = fflate.unzipSync(input, {
    filter(entry) {
      if (
        !/^xl\/(workbook\.xml|_rels\/workbook\.xml\.rels|sharedStrings\.xml|worksheets\/sheet\d+\.xml)$/.test(
          entry.name,
        )
      )
        return false;
      bytes += entry.originalSize;
      if (bytes > 16000000)
        throw Error(
          "Choose a smaller workbook (up to 16 MB of worksheet XML).",
        );
      return true;
    },
  });
  function xml(path) {
    if (!files[path])
      throw Error(
        "Missing Excel worksheet data. Save the workbook in Excel as .xlsx and retry.",
      );
    const raw = fflate.strFromU8(files[path]);
    if (/<!DOCTYPE|<!ENTITY/i.test(raw))
      throw Error("Unsupported XML content.");
    const doc = new DOMParser().parseFromString(raw, "application/xml");
    if (doc.querySelector("parsererror")) throw Error("Invalid worksheet XML.");
    return doc;
  }
  const tags = (node, name) =>
    Array.from(node.getElementsByTagNameNS("*", name));
  const rich = (node) =>
    tags(node, "t")
      .map((t) => t.textContent)
      .join("");
  const dictionary = files["xl/sharedStrings.xml"]
    ? tags(xml("xl/sharedStrings.xml"), "si").map(rich)
    : [];
  const rel = new Map(
    tags(xml("xl/_rels/workbook.xml.rels"), "Relationship").map((e) => [
      e.getAttribute("Id"),
      e.getAttribute("Target"),
    ]),
  );
  let output = [];
  for (const sheet of tags(xml("xl/workbook.xml"), "sheet")) {
    const target = rel.get(
      sheet.getAttributeNS(
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        "id",
      ) || sheet.getAttribute("r:id"),
    );
    if (!target || !target.includes("worksheets/")) continue;
    let rows = [],
      index = [];
    for (const row of tags(
      xml(target.startsWith("/") ? target.slice(1) : "xl/" + target),
      "row",
    )) {
      let values = [];
      for (const c of tags(row, "c")) {
        const col = (c.getAttribute("r") || "").match(/^[A-Z]+/)?.[0];
        const i = col
          ? [...col].reduce((n, l) => 26 * n + l.charCodeAt(0) - 64, 0) - 1
          : values.length;
        if (i >= 100)
          throw Error("Limit the workbook to 100 columns per sheet.");
        let value = tags(c, "v")[0]?.textContent || "";
        if (c.getAttribute("t") === "s")
          value = dictionary[Number(value)] || "";
        if (c.getAttribute("t") === "inlineStr") value = rich(c);
        values[i] = value.trim();
      }
      if (!values.some(Boolean)) continue;
      rows.push(values);
      index.push(row.getAttribute("r") || rows.length);
    }
    if (rows.length > 1)
      output.push(...normalize(rows, sheet.getAttribute("name"), index));
    if (output.length > 5000)
      throw Error("The browser edition supports up to 5,000 mappings.");
  }
  if (!output.length)
    throw Error(
      "No usable mappings found. Check the column headings in the example workbook.",
    );
  return output;
}
function normalize(rows, sheet, index = []) {
  const known = new Map(
    Object.entries(aliases).flatMap(([k, v]) => v.map((a) => [a, k])),
  );
  const fields = rows[0].map((value) =>
    known.get(String(value).toLowerCase().trim().replace(/\s+/g, " ")),
  );
  if (
    !fields.some((x) =>
      [
        "source_object",
        "source_system",
        "kpi",
        "dashboard",
        "target_object",
        "source_field",
      ].includes(x),
    )
  )
    return [];
  const used = fields.filter(Boolean);
  if (new Set(used).size !== used.length)
    throw Error("Duplicate metadata headers. Use one column per mapped field.");
  return rows
    .slice(1)
    .map((row, i) => {
      const r = { sheet, row: String(index[i + 1] || i + 2) };
      fields.forEach((key, j) => {
        if (key) r[key] = String(row[j] ?? "").trim();
      });
      return r;
    })
    .filter((r) => used.some((k) => r[k]));
}
