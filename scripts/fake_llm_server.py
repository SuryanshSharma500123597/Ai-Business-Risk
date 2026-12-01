"""TEST-ONLY fake LLM provider for the Postman/Newman integration run (M8 P1 step 8).

This is NOT a language model and must never be configured outside local tests. It is
a deterministic, standard-library HTTP server that speaks just enough of the
OpenAI-compatible ``POST /chat/completions`` protocol for the backend's adapter, so
the AI paths (supervisor plan, specialist findings, text-scenario translation,
pause/confirm/cancel, LLM-call instrumentation) can be exercised over real HTTP.

- It binds only to 127.0.0.1 and refuses any other host.
- Answers are fixed per prompt kind (recognised from the system prompt): a full
  specialist plan, an ``ok`` finding, or a fixed scenario candidate
  (``revenue_change_pct = -12``). Nothing depends on the request text, so runs are
  reproducible; mapping notes say "fake test provider" so results are recognisable.
- ``usage`` is reported as deterministic counts (characters / 4) so token
  accounting can be checked; it is not a real tokenizer.
- Requests are not logged or stored.

Wire it in with ``LLM_PROVIDER=ollama`` and ``OLLAMA_BASE_URL=http://127.0.0.1:<port>``
(``scripts/run_postman.ps1`` does this). Run: ``python scripts/fake_llm_server.py --port 8766``.
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

HOST = "127.0.0.1"
SPECIALISTS = ("financial", "market", "operational", "macro")
SCENARIO_CANDIDATE: dict[str, Any] = {"name": "Fake LLM revenue shock", "revenue_change_pct": -12.0}
SCENARIO_NOTES = ["fake test provider: fixed translation (revenue -12%)"]


def _kind(system: str) -> str:
    """``supervisor``, a specialist name, ``scenario`` or ``unknown`` from the system prompt."""
    lowered = system.strip().lower()
    prefix = "you are the "
    if not lowered.startswith(prefix):
        return "unknown"
    words = lowered[len(prefix) :].split()
    return words[0].rstrip(",.") if words else "unknown"


def answer(system: str) -> str:
    """The fixed reply for one request (JSON text, as the backend's prompts require)."""
    kind = _kind(system)
    if kind == "supervisor":
        return json.dumps(
            {"items": [{"agent": a, "ask": f"Assess {a} risk."} for a in SPECIALISTS]}
        )
    if kind in SPECIALISTS:
        return json.dumps(
            {
                "dimensions": [],
                "severity": "info",
                "narrative": f"Fake test provider finding for the {kind} specialist.",
                "confidence": 0.5,
                "status": "ok",
            }
        )
    if kind == "scenario":
        return json.dumps({"candidate": SCENARIO_CANDIDATE, "mapping_notes": SCENARIO_NOTES})
    return json.dumps({"error": "fake test provider: unrecognised prompt"})


class Handler(BaseHTTPRequestHandler):
    server_version = "FakeLLM/1.0 (test only)"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        return  # never log requests (they contain prompts)

    def _send(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        self._send(200, {"status": "ok", "provider": "fake-test-llm"})

    def do_POST(self) -> None:  # noqa: N802 - stdlib name
        # Read the whole body before any reply: closing a socket with unread data resets the
        # connection on Windows, and the client then sees a read error instead of the status.
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b""
        if not self.path.rstrip("/").endswith("/chat/completions"):
            self._send(404, {"error": "not found"})
            return
        try:
            payload = json.loads(raw or b"{}")
            messages = payload["messages"]
            system = next(m["content"] for m in messages if m["role"] == "system")
            user = next((m["content"] for m in messages if m["role"] == "user"), "")
        except (ValueError, KeyError, TypeError, StopIteration):
            self._send(400, {"error": "malformed request"})
            return
        text = answer(str(system))
        self._send(
            200,
            {
                "id": "fake-test-completion",
                "object": "chat.completion",
                "model": str(payload.get("model") or "fake"),
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": text},
                     "finish_reason": "stop"}
                ],
                "usage": {
                    "prompt_tokens": (len(str(system)) + len(str(user))) // 4,
                    "completion_tokens": len(text) // 4,
                },
            },
        )


def serve(port: int) -> ThreadingHTTPServer:
    """A server bound to 127.0.0.1:``port`` (not started)."""
    return ThreadingHTTPServer((HOST, port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="TEST-ONLY fake OpenAI-compatible LLM server")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    server = serve(args.port)
    print(f"fake test LLM listening on http://{HOST}:{args.port} (test only)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
