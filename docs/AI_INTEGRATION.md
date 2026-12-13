# AI integration

Existing: optional Anthropic-based building assistant (`app/assistant.py`), off unless configured; keys come from environment variables only. **Not implemented:** provider-neutral layer, LongCat provider (documented endpoints to verify before use: `https://api.longcat.chat/openai/v1` or `/anthropic`, Bearer key; no key is available), evidence-to-credit suggestions with human acceptance, usage/token logging. AI must never award points or issue certificates.
