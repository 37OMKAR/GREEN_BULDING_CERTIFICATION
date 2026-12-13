# AI integration

The assistant is optional and **off by default**. AI never awards points, never issues certificates and never decides a review: the system prompt says so, and any answer phrased as awarding or certifying is prefixed with a warning and counted (`guard_flagged`).

## Providers (`app/assistant.py`)
| `AI_PROVIDER` | API shape | Key | Base URL | Model |
|---|---|---|---|---|
| `anthropic` (default) | Messages API | `ANTHROPIC_API_KEY` | `AI_BASE_URL` or api.anthropic.com | `ASSISTANT_MODEL` or a built-in default |
| `openai_compat` | `POST {base}/chat/completions` with a Bearer key | `AI_API_KEY` | `AI_BASE_URL` (required) | `ASSISTANT_MODEL` (required) |
| `longcat` | same as `openai_compat` | `AI_API_KEY` | defaults to `https://api.longcat.chat/openai/v1` | `ASSISTANT_MODEL` (required) |

Set `ASSISTANT_ENABLED=1` to switch it on. A non-Anthropic provider stays off until a key, a base URL and a model name are all set; there is no default model for them.

**Not verified:** the LongCat base URL comes from the provider's documentation. No LongCat key was available and the host is not reachable from the build environment, so that provider has been tested only against a fake HTTP function (request and response shapes). Check the endpoint, model name and terms before enabling it.

## What leaves the platform
The question and a JSON summary of the selected building's recorded data (profile, latest results, climate levels, application status, credits and evidence gaps). Nothing else. Keys are read from environment variables only.

## Usage log
Every call writes one `ai_usage` row: building, user, purpose, provider, model, input and output tokens (when the provider reports them), latency, status and whether the guard fired. **No prompt or answer text is stored there.** The audit log keeps the first 200 characters of the question. `GET /ai/usage` (admin) summarises calls, errors and tokens per provider and model.

## Not implemented
LLM-assisted document-to-credit mapping (the evidence suggestions are keyword overlap, no model), streaming, per-user quotas, cost estimates, and a second human check of AI answers.
