# Green Building Certification Platform
Phase 1 prototype. See `docs/PRD.md` (requirements) and `docs/BUILD_PLAN.md` (progress tracker, read first).

```bash
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload   # UI at /ui, API docs at /docs
```
First call `POST /bootstrap` to create `admin@platform`; sample framework: `data/sample_framework.json` (invented, not real rating content).
