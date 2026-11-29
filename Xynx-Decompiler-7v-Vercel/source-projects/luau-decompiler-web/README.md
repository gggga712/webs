# Luau Decompiler Web

```
Байткод → парсер + дизассемблер + CFG
Оффлайн-cleaner в стиле BetterDecompiler
Веб + JSON API
Middleware: CORS · GZip · Timing
Pydantic v2 validation + JSON Schema
```

**Educational Roblox Luau bytecode toolkit** — local only, no telemetry.

---

## What you need (top)

| Need | How |
|------|-----|
| **Python 3.10+** | [python.org](https://www.python.org/downloads/) — tick **Add to PATH** |
| **pip packages** | `python -m pip install -r backend/requirements.txt` |
| **Run backend** | `python -m uvicorn main:app --reload` (inside `backend/`) |
| **Frontend** | Open `frontend/index.html` in browser |
| **Test file** | `test_hello.luauc` (included) |

```powershell
cd luau-decompiler-web\backend
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

OpenAPI (Swagger): **http://localhost:8000/docs**  
ReDoc: **http://localhost:8000/redoc**

---

## Top features

| # | Feature | Description |
|---|---------|-------------|
| 1 | **Bytecode parser** | Header, string table, prototypes, constants |
| 2 | **Disassembler** | Full opcode listing with AUX |
| 3 | **CFG** | Control-flow graph per prototype |
| 4 | **Offline cleaner** | `v1`/`u3`/`l_Name_0` → meaningful names |
| 5 | **Web UI** | Drag & drop + Monaco Editor |
| 6 | **JSON API** | `/api/decompile` · `/disassemble` · `/cfg` · `/clean` |

> ⚠️ Educational use only. Server scripts are never available on the client.

---

## API structure

| Method | Path | Body | Response |
|--------|------|------|----------|
| `GET` | `/` | — | service info JSON |
| `POST` | `/api/decompile` | JSON `BytecodeRequest` | `text/plain` (+ `X-SHA256`) |
| `POST` | `/api/disassemble` | JSON `BytecodeRequest` | `text/plain` |
| `POST` | `/api/cfg` | JSON `BytecodeRequest` | CFG JSON |
| `POST` | `/api/clean` | JSON `CleanRequest` | cleaned JSON |
| `POST` | `/api/compile` | JSON `CompileRequest` | `501` stub |
| `POST` | `/decompile` | multipart `file` | JSON (frontend) |

### Request models

**BytecodeRequest**
```json
{
  "bytecode": "<base64 string>",
  "filename": "optional.luau",
  "options": {
    "offlineClean": true,
    "showFunctionInfo": true,
    "upvalueComments": true,
    "transformCompoundAssignments": true,
    "virtualizeContinues": true,
    "collapseGuardClauses": true,
    "typeAnnotations": true,
    "stringInterpolation": true,
    "emitUtf": true,
    "useConst": false,
    "forNumericSugaring": false,
    "genericForSugaring": false,
    "expandWhileCondition": false,
    "inlineEmptyFunctions": true,
    "inlineThroughBlock": false
  }
}
```

**CleanRequest**
```json
{
  "source": "local v1 = game:GetService(\"Players\")",
  "mode": "offline"
}
```

### Error codes

| Code | Meaning |
|------|---------|
| 400 | Invalid base64 |
| 413 | File > 16 MB |
| 422 | Parse / decompile error |
| 501 | Compile not implemented |

---

## Examples

### cURL — clean source

```bash
curl -X POST http://localhost:8000/api/clean \
  -H "Content-Type: application/json" \
  -d "{\"source\":\"local v1 = game:GetService(\\\"Players\\\")\\nlocal v2 = v1.LocalPlayer\"}"
```

### cURL — decompile from file (base64)

```bash
# Linux / macOS / Git Bash
B64=$(base64 -w0 test_hello.luauc)
curl -X POST http://localhost:8000/api/decompile \
  -H "Content-Type: application/json" \
  -d "{\"bytecode\":\"$B64\",\"filename\":\"test_hello.luauc\"}"
```

### Python

```python
import base64, requests

with open("test_hello.luauc", "rb") as f:
    b64 = base64.b64encode(f.read()).decode()

r = requests.post(
    "http://localhost:8000/api/decompile",
    json={"bytecode": b64, "filename": "test_hello.luauc"},
)
print(r.text)

# offline clean only
r2 = requests.post(
    "http://localhost:8000/api/clean",
    json={"source": "local v1 = game:GetService('Players')\nlocal v2 = v1.LocalPlayer"},
)
print(r2.json())
```

### JavaScript (browser / Node)

```javascript
// from ArrayBuffer / Uint8Array
function toBase64(bytes) {
  let s = "";
  bytes.forEach((b) => (s += String.fromCharCode(b)));
  return btoa(s);
}

const buf = await file.arrayBuffer();
const b64 = toBase64(new Uint8Array(buf));

const res = await fetch("http://localhost:8000/api/decompile", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ bytecode: b64, filename: file.name }),
});
const text = await res.text();
console.log(text);
```

### Multipart (frontend style)

```bash
curl -X POST http://localhost:8000/decompile \
  -F "file=@test_hello.luauc"
```

---

## Structure

```
luau-decompiler-web/
├── backend/
│   ├── main.py
│   ├── parser.py
│   ├── cleaner.py
│   └── requirements.txt
├── frontend/
│   └── index.html
├── test_hello.luauc
└── README.md
```

---



---

## Validation (Pydantic v2 + JSON Schema)

All JSON bodies use **Pydantic v2** models with:

| Feature | Effect |
|---------|--------|
| `Field(min_length, max_length, pattern)` | Constraints exported to OpenAPI / JSON Schema |
| `@field_validator` | Custom checks (base64 shape, path-safe filename, non-empty source) |
| `Literal["offline"]` | Only allowed enum values for `mode` |
| `ConfigDict(extra="forbid")` | Unknown fields → **422** |
| `str_strip_whitespace=True` | Auto-trim strings |
| `json_schema_extra` examples | Shown in `/docs` |

Runtime checks (after Pydantic):

- base64 decode with `validate=True` → **400**
- decoded size > 16 MB → **413**
- parse errors → **422**

Interactive schemas: **http://localhost:8000/docs**

## Disclaimer

Not affiliated with Roblox or BetterDecompiler.  
Third-party executors violate Roblox ToS.  
Files are not stored.

## License

MIT
