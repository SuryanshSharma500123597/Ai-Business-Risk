# Freeze record: Stage 3 M4 anomaly evaluation protocol

| Field | Value |
|---|---|
| Document | [m4-anomaly-evaluation-protocol.md](m4-anomaly-evaluation-protocol.md) |
| Frozen on | 2026-12-03 |
| Approved by | Project owner |
| SHA-256 | `af778026f82eaca9cff8b89b2acfcbc793eb928acdbcdd0d936262077881b23c` |
| Size | 9228 bytes |
| Hashed form | UTF-8 with LF line endings (the form Git stores) |
| Code commit at freeze | `76b74fb818bc3a78c729414be8540b2e9f95ea41` |
| Run status | Not run, and not authorised |

A Windows checkout may convert the line endings to CRLF. Convert them back to LF before checking the hash:

```powershell
.\.venv\Scripts\python.exe -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('docs/05_ml_engine/m4-anomaly-evaluation-protocol.md').read_bytes().replace(b'\r\n', b'\n')).hexdigest())"
```

The protocol file is not edited after this. A change in how the run is carried out is recorded here as a
deviation, with its date and reason, and shown in the evaluation report.

## Deviations

None.
