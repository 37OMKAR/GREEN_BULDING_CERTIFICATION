"""Directory marketplace: organisations list consulting services or green products; other organisations send enquiries. No payments, no ranking."""
KINDS = ("consultant", "product", "service")


class MarketError(ValueError): pass


def validate_listing(d):
    if d.get("kind") not in KINDS: raise MarketError(f"kind must be one of {KINDS}")
    if len((d.get("title") or "").strip()) < 4: raise MarketError("a title of at least 4 characters is required")
    if len((d.get("description") or "").strip()) < 20: raise MarketError("describe the offer in at least 20 characters")
    tags = d.get("tags") or []
    if not isinstance(tags, list) or len(tags) > 10 or any(not isinstance(t, str) or not t.strip() or len(t) > 40 for t in tags): raise MarketError("tags: up to 10 short words")
    ce = (d.get("contact_email") or "").strip()
    if "@" not in ce or " " in ce: raise MarketError("a contact e-mail is required")
