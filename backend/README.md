# Backend

The FastAPI application is implemented in `app.py`.

The repository-root `main.py` is intentionally retained as a compatibility entrypoint because the current Vercel and Railway configurations launch `main:app`. The application resolves shared project files from the repository root and continues to use the root-level parser, cleaner, and engine modules until their import/deployment paths can be migrated and tested together.

Run locally from the repository root:

```bash
uvicorn main:app --reload
```
