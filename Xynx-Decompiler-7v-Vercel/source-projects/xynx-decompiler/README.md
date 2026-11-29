# Xynx Decompiler v7

```
Байткод → парсер + дизассемблер + CFG
Оффлайн-cleaner (BetterDecompiler-style)
Kynx-compatible multi-routes + toolkit /api/*
POST /decompile  {"script","options"} → {"data"}
```

---

## Endpoints

| Method | Route | Request body | Response |
|--------|-------|--------------|----------|
| `POST` | `/decompile` | JSON `{"script":"<base64>","options"?}` or base64 body | JSON `{"data"}` if JSON; else plain text |
| `GET` | `/health` | — | JSON status |
| `GET` | `/languages` | — | JSON language catalog |
| `GET` | `/` | — | service info |
| `POST` | `/api/decompile` | JSON `{"bytecodeBase64"}` or `{"script"}` | JSON `{"ok","output"}` |
| `POST` | `/api/disassemble` | JSON `{"bytecode":"<base64>"}` | `text/plain` |
| `POST` | `/api/cfg` | JSON `{"bytecode":"<base64>"}` | CFG JSON |
| `POST` | `/api/clean` | JSON `{"source"}` | cleaned JSON |
| `POST` | `/api/compile` | JSON `{"source"}` | `501` stub |
| `POST` | `/v4/decompile` | same as `/decompile` | plain text |
| `POST` | `/v1/decompile` | same as `/decompile` | plain text |
| `POST` | `/bytefall/decompile` | same as `/decompile` | plain text |
| `POST` | `/luau/decompile` | base64 text or JSON | plain text |
| `POST` | `/lua/decompile` | base64 text or JSON | plain text |
| `POST` | `/konstant/decompile` | raw bytecode bytes | plain text |
| `POST` | `/upload` | multipart file | JSON `{"data"}` |

---

## Quick start

```powershell
cd xynx-decompiler\backend
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

- UI: open `frontend\index.html`
- Docs: http://localhost:8000/docs
- Sample: `samples\sample-v6.luauc`

### Example — primary contract

```bash
curl -X POST http://localhost:8000/decompile \
  -H "Content-Type: application/json" \
  -d "{\"script\":\"$(base64 -w0 samples/sample-v6.luauc)\",\"options\":{\"offlineClean\":true}}"
```

### Example — Kynx /api style

```bash
curl -X POST http://localhost:8000/api/decompile \
  -H "Content-Type: application/json" \
  -d "{\"bytecodeBase64\":\"$(base64 -w0 samples/sample-v6.luauc)\"}"
```

---

## Structure

```
xynx-decompiler/
├── backend/   main.py · parser.py · cleaner.py · requirements.txt
├── frontend/  index.html
├── samples/   sample-v6.luauc · test_hello.luauc
└── README.md
```

## License

MIT — not affiliated with Roblox / BetterDecompiler / Kynx.
