"""Pull text and key figures out of an uploaded evidence file (PDF, DOCX, XLSX, CSV, TXT). Rule-based, no external service.

Scanned images are not read (that needs OCR); the result says so. Figures are *candidates* for a person to confirm, never recorded automatically."""
from __future__ import annotations
import io, re, zipfile, datetime as dt

MAX_CHARS = 200_000


class ExtractError(Exception): pass


def text_of(data: bytes, mime: str | None, filename: str | None = None) -> str:
    name = (filename or "").lower(); mime = (mime or "").lower()
    try:
        if mime == "application/pdf" or name.endswith(".pdf") or data[:5] == b"%PDF-":
            from pypdf import PdfReader
            r = PdfReader(io.BytesIO(data))
            if r.is_encrypted: raise ExtractError("the PDF is password protected")
            return " \n".join((p.extract_text() or "") for p in r.pages[:200])[:MAX_CHARS]
        if name.endswith(".docx") or "wordprocessingml" in mime:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > 50_000_000: raise ExtractError("document too large to read")
                xml = z.read("word/document.xml").decode("utf-8", "ignore")
            return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml.replace("</w:p>", "\n")))[:MAX_CHARS]
        if name.endswith((".xlsx", ".xlsm")) or "spreadsheetml" in mime:
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True); out = []
            for ws in wb.worksheets[:10]:
                for row in ws.iter_rows(max_row=2000, values_only=True): out.append(" ".join(str(x) for x in row if x is not None))
            return "\n".join(out)[:MAX_CHARS]
        if name.endswith((".csv", ".txt", ".md")) or mime.startswith("text/"): return data.decode("utf-8", "ignore")[:MAX_CHARS]
    except ExtractError: raise
    except Exception as e: raise ExtractError(f"could not read this file ({type(e).__name__})")
    raise ExtractError("this file type cannot be read (images and scans need OCR, which is not available)")


# (label, unit, pattern). Each pattern captures the number; checked against a plausible range before it is offered.
FIGURES = [
    ("lighting_power_density", "W/m2", r"(?:lighting power density|lpd)[^0-9]{0,30}(\d+(?:\.\d+)?)", (0.5, 60)),
    ("sri", "", r"(?:solar reflectance index|sri)[^0-9]{0,30}(\d+(?:\.\d+)?)", (0, 130)),
    ("u_value", "W/m2K", r"(?:u[- ]?value|transmittance)[^0-9]{0,30}(\d+(?:\.\d+)?)", (0.05, 8)),
    ("shgc", "", r"(?:shgc|solar heat gain coefficient)[^0-9]{0,30}(0?\.\d+|1(?:\.0+)?)", (0.05, 1)),
    ("visible_light_transmittance", "", r"(?:vlt|visible light transmittance)[^0-9]{0,30}(0?\.\d+|1(?:\.0+)?)", (0.05, 1)),
    ("cop", "", r"(?:\bcop\b|coefficient of performance)[^0-9]{0,30}(\d+(?:\.\d+)?)", (1, 12)),
    ("chiller_kw_per_tr", "kW/TR", r"(\d+(?:\.\d+)?)\s*kw\s*/\s*tr", (0.3, 2.5)),
    ("annual_energy", "kWh", r"(?:annual (?:energy|electricity)[^0-9]{0,30})(\d[\d,]*(?:\.\d+)?)\s*kwh", (1, 1e10)),
    ("eui", "kWh/m2/yr", r"(\d+(?:\.\d+)?)\s*kwh\s*/\s*m\s*[²2]\s*/?\s*(?:yr|year|a)", (5, 1500)),
    ("pv_capacity", "kWp", r"(\d+(?:\.\d+)?)\s*kwp", (0.1, 1e6)),
    ("water_use", "L/person/day", r"(\d+(?:\.\d+)?)\s*(?:l|litres?|liters?)\s*/\s*(?:person|capita|occupant)\s*/\s*day", (5, 600)),
    ("recycled_content", "%", r"(?:recycled content)[^0-9]{0,30}(\d+(?:\.\d+)?)\s*%", (0, 100)),
    ("embodied_carbon", "kgCO2e/m2", r"(\d+(?:\.\d+)?)\s*kg\s*co2e?\s*/\s*m\s*[²2]", (1, 5000)),
    ("daylight_factor", "%", r"(?:daylight factor|df)[^0-9]{0,30}(\d+(?:\.\d+)?)\s*%", (0.1, 40)),
    ("co2_ppm", "ppm", r"(\d{3,4})\s*ppm", (300, 5000)),
]
_DATE = re.compile(r"\b(20\d{2})[-/](0[1-9]|1[0-2])[-/](0[1-9]|[12]\d|3[01])\b|\b(0[1-9]|[12]\d|3[01])[-/.](0[1-9]|1[0-2])[-/.](20\d{2})\b")
_EXPIRY = re.compile(r"(?:valid (?:until|till|upto|up to)|expires?(?: on)?|expiry(?: date)?|valid through)[^0-9]{0,15}(\S+)", re.I)


def figures(text: str):
    low = text.lower(); out = []
    for label, unit, pat, (lo, hi) in FIGURES:
        for m in re.finditer(pat, low):
            try: v = float(m.group(1).replace(",", ""))
            except ValueError: continue
            if lo <= v <= hi:
                s = max(0, m.start() - 40); out.append(dict(indicator=label, value=v, unit=unit, context=re.sub(r"\s+", " ", text[s:m.end() + 20]).strip()))
                break      # first plausible hit per figure; a person confirms
    return out


def dates(text: str):
    """Candidate expiry dates: dates that follow words like 'valid until' / 'expires'."""
    out = []
    for m in _EXPIRY.finditer(text):
        d = _DATE.search(m.group(1))
        if not d: continue
        try: day = dt.date(int(d.group(1)), int(d.group(2)), int(d.group(3))) if d.group(1) else dt.date(int(d.group(6)), int(d.group(5)), int(d.group(4)))
        except ValueError: continue
        out.append(day.isoformat())
    return sorted(set(out))


def summarise(data: bytes, mime, filename):
    text = text_of(data, mime, filename); words = len(text.split())
    return dict(text=text, words=words, figures=figures(text), expiry_candidates=dates(text),
                scanned_hint=(words < 5 and (mime or "").lower() == "application/pdf"))
