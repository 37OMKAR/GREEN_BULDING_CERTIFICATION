import hashlib
import hmac
import io
from .config import env
import qrcode
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from .security import SECRET

def base_url(): return env("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")

def sign(number, building_code, rating, issued):
    return hmac.new(SECRET, f"{number}|{building_code}|{rating}|{issued}".encode(), hashlib.sha256).hexdigest()[:32]

def verify_url(number, sig): return f"{base_url()}/verify/{number}?sig={sig}"

def qr_png(url):
    img = qrcode.make(url, box_size=8, border=2); buf = io.BytesIO(); img.save(buf, format="PNG"); return buf.getvalue()

def build_pdf(c):
    """c: dict(number, building, building_code, owner, framework, version, category, rating, issued, status, reason)"""
    sig = sign(c["number"], c["building_code"], c["rating"], c["issued"]); url = verify_url(c["number"], sig)
    buf = io.BytesIO(); W, H = landscape(A4); p = canvas.Canvas(buf, pagesize=(W, H))
    p.setTitle(f"Certificate {c['number']}"); p.setAuthor("Green Building Certification Platform")
    p.setStrokeColorRGB(0.12, 0.43, 0.29); p.setLineWidth(3); p.rect(12 * mm, 12 * mm, W - 24 * mm, H - 24 * mm)
    p.setFont("Helvetica-Bold", 28); p.setFillColorRGB(0.12, 0.43, 0.29); p.drawCentredString(W / 2, H - 40 * mm, "Green Building Certificate")
    p.setFillColorRGB(0, 0, 0); p.setFont("Helvetica", 13); p.drawCentredString(W / 2, H - 55 * mm, "This certifies that")
    p.setFont("Helvetica-Bold", 22); p.drawCentredString(W / 2, H - 70 * mm, c["building"][:60])
    p.setFont("Helvetica", 13); p.drawCentredString(W / 2, H - 82 * mm, f"has achieved the rating")
    p.setFont("Helvetica-Bold", 26); p.drawCentredString(W / 2, H - 98 * mm, c["rating"])
    rows = [("Certificate no.", c["number"]), ("Building ID", c["building_code"]), ("Owner", c["owner"]),
            ("Framework", f"{c['framework']} v{c['version']}"), ("Category", c["category"]), ("Issued", c["issued"]), ("Valid until", c.get("valid_until") or "No expiry set")]
    y = H - 118 * mm; p.setFont("Helvetica", 11)
    for k, v in rows:
        p.drawString(30 * mm, y, f"{k}:"); p.drawString(65 * mm, y, str(v)[:60]); y -= 7 * mm
    p.drawImage(ImageReader(io.BytesIO(qr_png(url))), W - 70 * mm, 25 * mm, 40 * mm, 40 * mm)
    p.setFont("Helvetica", 8); p.drawCentredString(W - 50 * mm, 21 * mm, "Scan to verify current status")
    p.drawString(30 * mm, 20 * mm, f"Integrity token: {sig}")
    p.drawString(30 * mm, 16 * mm, "The online verification page is authoritative: it shows current status (active, suspended, revoked).")
    if c["status"] != "Active":
        p.saveState(); p.setFillColorRGB(0.8, 0.1, 0.1); p.setFont("Helvetica-Bold", 60); p.translate(W / 2, H / 2 - 10 * mm); p.rotate(25)
        p.drawCentredString(0, 0, c["status"].upper()); p.restoreState()
    p.showPage(); p.save(); return buf.getvalue(), sig
