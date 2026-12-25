"""Framework import from CSV, Excel or JSON. Parsing only: nothing in an uploaded file is ever evaluated; the result is a plain framework
document that goes through the same checks as one typed into the editor. Returns (framework dict | None, report)."""
import base64
import csv
import io
from . import finite

COLS = ["code", "category", "name", "mandatory", "max_points", "objective", "evidence_requirements", "accepted_evidence", "references", "effective_date", "depends_on", "condition", "paths"]
LISTCOLS = ("evidence_requirements", "accepted_evidence", "references", "depends_on")
TRUE = {"1", "true", "yes", "y", "mandatory", "prerequisite"}; FALSE = {"", "0", "false", "no", "n", "optional"}
MAX_ROWS = 2000


def _rows(fmt, content):
    if fmt == "csv":
        if len(content) > 2_000_000: raise ValueError("file too large (2 MB max)")
        return [dict(r) for r in csv.DictReader(io.StringIO(content))]
    if fmt == "xlsx":
        import openpyxl
        raw = base64.b64decode(content, validate=False)
        if len(raw) > 5_000_000: raise ValueError("file too large (5 MB max)")
        ws = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True).active
        it = ws.iter_rows(values_only=True); head = [str(h).strip() if h is not None else "" for h in next(it, [])]
        return [{h: ("" if v is None else v) for h, v in zip(head, r)} for r in it if any(v not in (None, "") for v in r)]
    raise ValueError("format must be csv, xlsx or json")


def parse(fmt, content, header):
    """header: {code, name, version, building_types, levels, validity_years?, requires_technical_review?}. For json, content is the whole framework document."""
    rep = {"errors": [], "warnings": [], "rows": 0}
    err = lambda row, m, code=None: rep["errors"].append({"row": row, "credit": code, "message": m})
    warn = lambda row, m, code=None: rep["warnings"].append({"row": row, "credit": code, "message": m})
    if fmt == "json":
        try: doc = finite.loads(content) if isinstance(content, str) else content
        except ValueError as e: err(None, f"not valid JSON: {e}"); return None, rep
        if not isinstance(doc, dict) or not isinstance(doc.get("credits"), list): err(None, "the JSON document needs a credits list"); return None, rep
        fw = {k: v for k, v in doc.items() if not k.startswith("_")}; rep["rows"] = len(fw["credits"])
        for k in ("code", "name", "version", "building_types", "levels"):
            if not fw.get(k): err(None, f"missing {k}")
        return (None if rep["errors"] else fw), rep
    try: rows = _rows(fmt, content)
    except Exception as e: err(None, f"could not read the file: {e}"); return None, rep
    if not rows: err(None, "no rows found (a header row is required)"); return None, rep
    if len(rows) > MAX_ROWS: err(None, f"at most {MAX_ROWS} rows per import"); return None, rep
    heads = set(rows[0].keys()); missing = {"code", "category", "name", "max_points"} - heads
    if missing: err(None, f"missing columns: {sorted(missing)}"); return None, rep
    for h in heads - set(COLS):
        if h: warn(None, f"column '{h}' is not used and was ignored")
    credits, seen = [], {}
    for n, r in enumerate(rows, start=2):
        code = str(r.get("code") or "").strip()
        if not code: err(n, "credit code is empty"); continue
        if code in seen: err(n, f"duplicate credit code (first used on row {seen[code]})", code); continue
        seen[code] = n
        m = str(r.get("mandatory") if r.get("mandatory") is not None else "").strip().lower()
        if m not in TRUE | FALSE: err(n, f"mandatory must be yes/no, got '{m}'", code); continue
        try: pts = float(r.get("max_points") if r.get("max_points") not in (None, "") else 0)
        except (TypeError, ValueError): err(n, f"max_points is not a number: '{r.get('max_points')}'", code); continue
        if not finite.ok(pts): err(n, f"max_points is not a finite number: '{r.get('max_points')}'", code); continue
        c = {"code": code, "category": str(r.get("category") or "").strip(), "name": str(r.get("name") or "").strip(), "mandatory": m in TRUE, "max_points": pts}
        if not c["category"]: err(n, "category is empty", code)
        if not c["name"]: err(n, "name is empty", code)
        meta = {}
        if str(r.get("objective") or "").strip(): meta["objective"] = str(r["objective"]).strip()
        if str(r.get("effective_date") or "").strip(): meta["effective_date"] = str(r["effective_date"]).strip()
        for k in LISTCOLS:
            v = str(r.get(k) or "").strip()
            if v: meta[k] = [x.strip() for x in v.split(";") if x.strip()]
        for k in ("condition", "paths"):
            v = str(r.get(k) or "").strip()
            if v:
                try: c[k] = finite.loads(v)
                except ValueError: err(n, f"{k} is not valid JSON", code)
        if meta: c["meta"] = meta
        else: warn(n, "no credit metadata (objective / evidence requirements) supplied", code)
        credits.append(c)
    for n, c in ((seen[c["code"]], c) for c in credits):
        for d in (c.get("meta") or {}).get("depends_on", []):
            if d not in seen: err(n, f"depends_on refers to unknown credit {d}", c["code"])
            elif d == c["code"]: err(n, "a credit cannot depend on itself", c["code"])
    rep["rows"] = len(credits)
    if rep["errors"]: return None, rep
    return dict(header, credits=credits), rep
