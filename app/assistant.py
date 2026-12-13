"""Optional assistant: answers questions about one building from facts the platform already holds, using an Anthropic model.
Off unless ASSISTANT_ENABLED=1 and ANTHROPIC_API_KEY are set. Only the facts below are sent; nothing is stored except an audit line.
Also: rule-based credit suggestions for an evidence file (no model involved)."""
import os, re, json, httpx

SYSTEM = ("You are an assistant inside a green building certification platform. Answer ONLY from the JSON facts supplied. "
          "If the facts do not contain the answer, say what is missing and where in the platform it would be recorded. Never invent numbers, standards or credit rules. "
          "Quote figures exactly with their units and basis (measured, calculated, design estimate). Keep answers short and practical. "
          "You give guidance, not certification decisions; decisions belong to the assessors and the certifying authority.")
MAX_Q = 1000


class AssistantError(RuntimeError): pass


PROVIDERS = ("anthropic", "openai_compat", "longcat")
LONGCAT_BASE = "https://api.longcat.chat/openai/v1"      # documented by the provider; NOT verified from this build (no key, host not reachable)
AWARD_CLAIM = re.compile(r"\b(you (have|are|were) (been )?(awarded|certified|granted)|i (hereby )?(award|certify|grant)|(points|credits?) (are|have been|were) (awarded|granted)|is (hereby )?certified)\b", re.I)


def provider():
    p = os.environ.get("AI_PROVIDER", "anthropic").strip().lower()
    return p if p in PROVIDERS else "anthropic"
def api_key(): return os.environ.get("ANTHROPIC_API_KEY") if provider() == "anthropic" else os.environ.get("AI_API_KEY")
def base_url():
    p = provider()
    if p == "anthropic": return os.environ.get("AI_BASE_URL", "https://api.anthropic.com").rstrip("/")
    return os.environ.get("AI_BASE_URL", LONGCAT_BASE if p == "longcat" else "").rstrip("/")
def model():
    m = os.environ.get("ASSISTANT_MODEL")
    return m or ("claude-sonnet-5-5" if provider() == "anthropic" else None)
def enabled():
    """Needs ASSISTANT_ENABLED=1, a key for the chosen provider, a model name and (for openai_compat) a base URL. Non-Anthropic providers have no default model: it must be set."""
    return os.environ.get("ASSISTANT_ENABLED") == "1" and bool(api_key()) and bool(model()) and bool(base_url())


def build_request(prov, system, user, max_tokens=700):
    """Provider-specific (url, headers, body). Pure, so it is tested without a network."""
    if prov == "anthropic":
        return (base_url() + "/v1/messages", {"x-api-key": api_key(), "anthropic-version": "2023-06-01", "content-type": "application/json"},
                {"model": model(), "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]})
    return (base_url() + "/chat/completions", {"Authorization": "Bearer " + api_key(), "content-type": "application/json"},
            {"model": model(), "max_tokens": max_tokens, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})


def parse_response(prov, data):
    """-> (text, input_tokens, output_tokens); tokens are None when the provider does not report them."""
    if prov == "anthropic":
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip(); u = data.get("usage") or {}
        return text, u.get("input_tokens"), u.get("output_tokens")
    ch = (data.get("choices") or [{}])[0]; text = ((ch.get("message") or {}).get("content") or "").strip(); u = data.get("usage") or {}
    return text, u.get("prompt_tokens"), u.get("completion_tokens")


def http_post(url, headers, body):          # separated so tests can replace the network call
    r = httpx.post(url, headers=headers, json=body, timeout=45.0)
    return r.status_code, (r.json() if r.content else {})


def guard(text):
    """The assistant gives guidance only. If it phrases an answer as awarding points or certifying, say so rather than let it read as a decision."""
    if AWARD_CLAIM.search(text): return "[The assistant cannot award points or certify. Treat what follows as guidance only; decisions belong to assessors and the certifying authority.]\n" + text, True
    return text, False


def ask_detailed(question, facts):
    if not enabled(): raise AssistantError("the assistant is not enabled")
    q = (question or "").strip()
    if len(q) < 3 or len(q) > MAX_Q: raise AssistantError(f"ask a question of 3 to {MAX_Q} characters")
    prov = provider(); url, headers, body = build_request(prov, SYSTEM, f"FACTS (JSON):\n{json.dumps(facts, default=str)[:24000]}\n\nQUESTION: {q}")
    import time; t0 = time.time()
    try: code, data = http_post(url, headers, body)
    except httpx.HTTPError as e: raise AssistantError(f"could not reach the model service: {type(e).__name__}")
    ms = int((time.time() - t0) * 1000)
    if code != 200: raise AssistantError(f"the model service refused the request ({code})")
    text, tin, tout = parse_response(prov, data)
    if not text: raise AssistantError("the model returned no answer")
    text, flagged = guard(text)
    return {"answer": text, "provider": prov, "model": model(), "input_tokens": tin, "output_tokens": tout, "latency_ms": ms, "guard_flagged": flagged}


def ask(question, facts): return ask_detailed(question, facts)["answer"]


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
