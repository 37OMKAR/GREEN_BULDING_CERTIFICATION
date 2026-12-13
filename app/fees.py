"""Fees and invoices (ADM-006): schedules, fee calculation, invoice numbers and a simple invoice PDF. Payments are recorded by staff; no gateway."""
import io, datetime as dt
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


class FeeError(ValueError): pass


def validate_schedule(d):
    if not (d.get("name") or "").strip(): raise FeeError("a name is required")
    for k in ("base_amount", "per_m2", "tax_pct"):
        v = d.get(k, 0)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0: raise FeeError(f"{k} must be 0 or more")
    if d.get("tax_pct", 0) > 100: raise FeeError("tax_pct cannot exceed 100")
    if d.get("base_amount", 0) == 0 and d.get("per_m2", 0) == 0: raise FeeError("a schedule needs a base amount or a rate per m²")
    if not (d.get("currency") or "").strip() or len(d["currency"].strip()) != 3: raise FeeError("currency must be a 3-letter code")


def pick(schedules, framework_id, category):
    """Most specific active schedule: framework+category, then framework, then category, then general."""
    best, rank = None, -1
    for s in schedules:
        if not s.active: continue
        if s.framework_id not in (None, framework_id) or s.building_category not in (None, category): continue
        r = (2 if s.framework_id else 0) + (1 if s.building_category else 0)
        if r > rank: best, rank = s, r
    return best


def compute(sched, area):
    lines = []
    if sched.base_amount: lines.append({"description": f"{sched.name}: application fee", "amount": round(sched.base_amount, 2)})
    if sched.per_m2 and area: lines.append({"description": f"Assessment fee, {area:g} m² at {sched.per_m2:g} per m²", "amount": round(sched.per_m2 * area, 2)})
    sub = round(sum(l["amount"] for l in lines), 2); tax = round(sub * sched.tax_pct / 100, 2)
    return {"lines": lines, "subtotal": sub, "tax": tax, "total": round(sub + tax, 2), "currency": sched.currency.upper()}


def number(seq, today=None): return f"INV-{(today or dt.date.today()).year}-{seq:05d}"


def pdf(inv, building, org, issuer="Green Building Certification Platform"):
    buf = io.BytesIO(); W, H = A4; p = canvas.Canvas(buf, pagesize=A4); p.setTitle(f"Invoice {inv['number']}"); p.setAuthor(issuer)
    p.setFont("Helvetica-Bold", 20); p.drawString(20 * mm, H - 25 * mm, "Invoice"); p.setFont("Helvetica", 10)
    y = H - 36 * mm
    for k, v in (("Invoice no.", inv["number"]), ("Issued", inv["issued"][:10]), ("Status", inv["status"].upper()), ("Application", f"#{inv['application_id']}"), ("Building", building), ("Billed to", org)):
        p.setFont("Helvetica-Bold", 10); p.drawString(20 * mm, y, k); p.setFont("Helvetica", 10); p.drawString(55 * mm, y, str(v)[:80]); y -= 6 * mm
    y -= 6 * mm; p.setFont("Helvetica-Bold", 10); p.drawString(20 * mm, y, "Description"); p.drawRightString(W - 20 * mm, y, f"Amount ({inv['currency']})"); y -= 3 * mm; p.line(20 * mm, y, W - 20 * mm, y); y -= 6 * mm; p.setFont("Helvetica", 10)
    for l in inv["lines"]: p.drawString(20 * mm, y, l["description"][:90]); p.drawRightString(W - 20 * mm, y, f"{l['amount']:,.2f}"); y -= 6 * mm
    y -= 2 * mm; p.line(20 * mm, y, W - 20 * mm, y); y -= 6 * mm
    for k, v in (("Subtotal", inv["subtotal"]), ("Tax", inv["tax"])): p.drawString(120 * mm, y, k); p.drawRightString(W - 20 * mm, y, f"{v:,.2f}"); y -= 6 * mm
    p.setFont("Helvetica-Bold", 11); p.drawString(120 * mm, y, "Total"); p.drawRightString(W - 20 * mm, y, f"{inv['total']:,.2f}")
    if inv.get("paid_at"): p.setFont("Helvetica", 10); p.drawString(20 * mm, y - 14 * mm, f"Paid {inv['paid_at'][:10]}" + (f", reference {inv['payment_ref']}" if inv.get("payment_ref") else ""))
    p.showPage(); p.save(); return buf.getvalue()
