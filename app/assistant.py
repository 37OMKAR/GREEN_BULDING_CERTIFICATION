"""Optional assistant: answers questions about one building from facts the platform already holds, using an Anthropic model.
Off unless ASSISTANT_ENABLED=1 and ANTHROPIC_API_KEY are set. Only the facts below are sent; nothing is stored except an audit line.
Also: rule-based credit suggestions for an evidence file (no model involved)."""
import os, re, json, httpx

API = "https://api.anthropic.com/v1/messages"
SYSTEM = ("You are an assistant inside a green building certification platform. Answer ONLY from the JSON facts supplied. "
          "If the facts do not contain the answer, say what is missing and where in the platform it would be recorded. Never invent numbers, standards or credit rules. "
          "Quote figures exactly with their units and basis (measured, calculated, design estimate). Keep answers short and practical. "
          "You give guidance, not certification decisions; decisions belong to the assessors and the certifying authority.")
MAX_Q = 1000


class AssistantError(RuntimeError): pass


def enabled(): return os.environ.get("ASSISTANT_ENABLED") == "1" and bool(os.environ.get("ANTHROPIC_API_KEY"))
def model(): return os.environ.get("ASSISTANT_MODEL", "claude-sonnet-5-5")


def http_post(url, headers, body):          # separated so tests can replace the network call
    r = httpx.post(url, headers=headers, json=body, timeout=45.0)
    return r.status_code, (r.json() if r.content else {})


def ask(question, facts):
    if not enabled(): raise AssistantError("the assistant is not enabled")
    q = (question or "").strip()
    if len(q) < 3 or len(q) > MAX_Q: raise AssistantError(f"ask a question of 3 to {MAX_Q} characters")
    body = {"model": model(), "max_tokens": 700, "system": SYSTEM, "messages": [{"role": "user", "content": f"FACTS (JSON):\n{json.dumps(facts, default=str)[:24000]}\n\nQUESTION: {q}"}]}
    try: code, data = http_post(API, {"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"}, body)
    except httpx.HTTPError as e: raise AssistantError(f"could not reach the model service: {type(e).__name__}")
    if code != 200: raise AssistantError(f"the model service refused the request ({code})")
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
    if not text: raise AssistantError("the model returned no answer")
    return text


_STOP = {"the", "and", "for", "with", "of", "to", "a", "an", "in", "on", "report", "plan", "pdf", "docx", "xlsx", "final", "draft", "v1", "v2", "document"}


def _tokens(s): return {w for w in re.findall(r"[a-z0-9]{3,}", (s or "").lower()) if w not in _STOP}


def suggest_credits(title, filename, credits, limit=5):
    """credits: objects with code, name, category. Ranked by word overlap with the title and file name (category words count less)."""
    words = _tokens(title) | _tokens(filename); out = []
    for c in credits:
        nm = _tokens(c.name); ct = _tokens(c.category); hit = words & nm; cat = (words & ct) - hit
        score = len(hit) * 2 + len(cat)
        if score: out.append({"credit": c.code, "name": c.name, "category": c.category, "score": score, "matched": sorted(hit | cat)})
    out.sort(key=lambda x: (-x["score"], x["credit"])); return out[:limit]
