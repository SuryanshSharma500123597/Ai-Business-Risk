"""M8 P1 step 8: safeguards of ``scripts/run_postman.ps1`` (Windows PowerShell).

The script is dot-sourced, which defines its functions without starting a run, so each
safeguard is tested directly: occupied ports abort before anything starts, a server is
accepted only when this run's own process is alive and owns the port, and the saved
Newman report keeps no generated password, token or Authorization value.
"""

from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "run_postman.ps1"
POWERSHELL = shutil.which("powershell.exe")

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or POWERSHELL is None, reason="Windows PowerShell runner"
)

LISTENER = (
    "import socket, sys, time\n"
    "s = socket.socket()\n"
    "s.bind(('127.0.0.1', int(sys.argv[1])))\n"
    "s.listen()\n"
    "time.sleep(float(sys.argv[2]))\n"
)


def _quote(path: Path | str) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def _ps(command: str, timeout: float = 120) -> subprocess.CompletedProcess[str]:
    assert POWERSHELL is not None
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
         f". {_quote(SCRIPT)}; {command}"],
        capture_output=True, text=True, timeout=timeout, check=False,
    )


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture()
def held_port() -> Iterator[tuple[socket.socket, int]]:
    """A port held open by this test process (a server the runner did not start)."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    yield s, int(s.getsockname()[1])
    s.close()


def _still_accepts(port: int) -> bool:
    with socket.socket() as client:
        client.settimeout(2)
        return client.connect_ex(("127.0.0.1", port)) == 0


# --- port pre-check -----------------------------------------------------------------------


def test_free_ports_pass() -> None:
    result = _ps(f"Assert-PortsFree -Ports @({_free_port()}, {_free_port()}); 'ports-ok'")
    assert result.returncode == 0, result.stderr
    assert "ports-ok" in result.stdout


def test_an_occupied_port_is_refused_and_left_alone(held_port: tuple[socket.socket, int]) -> None:
    _, port = held_port
    result = _ps(f"Assert-PortsFree -Ports @({_free_port()}, {port}); 'not-reached'")
    output = result.stdout + result.stderr
    assert result.returncode != 0 and "not-reached" not in output
    assert f"Port {port} on 127.0.0.1 is already in use" in output
    assert _still_accepts(port)  # the other process is neither stopped nor changed


def test_port_5432_is_never_used() -> None:
    result = _ps("Assert-PortsFree -Ports @(5432); 'not-reached'")
    assert result.returncode != 0
    assert "Port 5432 is reserved for the default database" in result.stdout + result.stderr


def test_the_runner_aborts_before_starting_anything(held_port: tuple[socket.socket, int]) -> None:
    _, port = held_port
    runs = ROOT / ".tmp" / "postman_run"
    before = sorted(p.name for p in runs.iterdir()) if runs.exists() else []
    assert POWERSHELL is not None
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
         "-ApiPort", str(port), "-LlmPort", str(_free_port())],
        capture_output=True, text=True, timeout=120, check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 1
    assert f"Port {port} on 127.0.0.1 is already in use" in output
    after = sorted(p.name for p in runs.iterdir()) if runs.exists() else []
    assert after == before  # no run directory, database or server was created
    assert _still_accepts(port)


# --- own-process verification ------------------------------------------------------------


def _start(tmp_path: Path, args: str) -> str:
    """PowerShell that starts the listener script via the venv python (a launcher + child)."""
    (tmp_path / "listener.py").write_text(LISTENER, encoding="utf-8")
    return (
        f"$p = Start-Process -FilePath {_quote(sys.executable)} -ArgumentList @({args}) "
        f"-WorkingDirectory {_quote(tmp_path)} -PassThru -NoNewWindow; "
    )


def _wait_listen(port: int) -> str:
    return (
        f"for ($i = 0; $i -lt 50 -and -not (Get-NetTCPConnection -LocalPort {port} -State Listen "
        "-ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 100 }; "
    )


def test_own_listening_process_is_accepted(tmp_path: Path) -> None:
    port = _free_port()
    command = (
        _start(tmp_path, f"'listener.py', '{port}', '20'") + _wait_listen(port)
        + f"try {{ Assert-OwnServer -Process $p -Port {port} -Label 'API'; 'own-ok' }} "
        "finally { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }"
    )
    result = _ps(command)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "own-ok" in result.stdout


def test_an_exited_process_is_rejected_even_if_the_port_answers(
    tmp_path: Path, held_port: tuple[socket.socket, int]
) -> None:
    _, port = held_port  # something answers on the port, but not this run's process
    command = (
        _start(tmp_path, "'listener.py', '0', '0'")
        + "$p.WaitForExit(15000) | Out-Null; "
        + f"Assert-OwnServer -Process $p -Port {port} -Label 'API'; 'not-reached'"
    )
    result = _ps(command)
    output = result.stdout + result.stderr
    assert result.returncode != 0 and "not-reached" not in output
    assert "API process started by this run" in output and "has exited" in output
    assert _still_accepts(port)


def test_a_foreign_listener_is_rejected_while_own_process_lives(
    tmp_path: Path, held_port: tuple[socket.socket, int]
) -> None:
    _, port = held_port  # the port belongs to this test process, not to $p
    other = _free_port()
    command = (
        _start(tmp_path, f"'listener.py', '{other}', '20'")
        + f"try {{ Assert-OwnServer -Process $p -Port {port} -Label 'API'; 'not-reached' }} "
        "finally { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }"
    )
    result = _ps(command)
    output = result.stdout + result.stderr
    assert result.returncode != 0 and "not-reached" not in output
    assert f"Port {port} is also held by PID(s)" in output
    assert "not started by this run" in output
    assert _still_accepts(port)


# --- report redaction --------------------------------------------------------------------

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJvd25lciJ9.c2lnbmF0dXJlLXZhbHVlLTEyMw"
JWT2 = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJpbnRydWRlciJ9.b3RoZXItc2lnbmF0dXJlLXg"
PASSWORD = "Pm8c1f0e2a-1b2c-4d5e-8f90-abcdef123456A1"


def _buffer(text: str) -> dict[str, object]:
    return {"type": "Buffer", "data": list(text.encode("utf-8"))}


def _report() -> dict[str, object]:
    register_body = json.dumps({"email": "postman-owner-1@example.com", "password": PASSWORD})
    token_body = json.dumps({"access_token": JWT, "token_type": "bearer"})
    not_found = json.dumps({"error": {"code": "NOT_FOUND"}})
    return {
        "collection": {"item": [{"name": "Register owner", "request": {"header": [
            {"key": "Authorization", "value": "Bearer {{access_token}}"}]}}]},
        "environment": {"values": [
            {"key": "base_url", "value": "http://127.0.0.1:8765"},
            {"key": "owner_email", "value": "postman-owner-1@example.com"},
            {"key": "owner_password", "value": PASSWORD},
            {"key": "access_token", "value": JWT},
            {"key": "intruder_token", "value": JWT2},
        ]},
        "globals": {"values": []},
        "run": {
            "stats": {"assertions": {"total": 3, "failed": 0}},
            "failures": [],
            "executions": [
                {
                    "item": {"name": "Register owner"},
                    "request": {
                        "header": [{"key": "Content-Type", "value": "application/json"}],
                        "body": {"mode": "raw", "raw": register_body},
                    },
                    "response": {"code": 201, "status": "Created", "stream": _buffer(token_body)},
                    "assertions": [{"assertion": "status is 201", "skipped": False}],
                },
                {
                    "item": {"name": "Current user"},
                    "request": {"header": [{"key": "Authorization", "value": f"Bearer {JWT}"}]},
                    "response": {"code": 200, "stream": _buffer('{"email": "x@example.com"}')},
                    "assertions": [{"assertion": "it is the owner", "skipped": False}],
                },
                {
                    "item": {"name": "Risks as intruder"},
                    "request": {"header": [{"key": "Authorization", "value": f"Bearer {JWT2}"}]},
                    "response": {"code": 404, "stream": _buffer(not_found)},
                    "assertions": [{"assertion": "status is 404", "skipped": False}],
                },
            ],
        },
    }


def _decoded(node: object) -> list[str]:
    texts: list[str] = []
    if isinstance(node, dict):
        if node.get("type") == "Buffer":
            texts.append(bytes(node["data"]).decode("utf-8"))
        for value in node.values():
            texts.extend(_decoded(value))
    elif isinstance(node, list):
        for value in node:
            texts.extend(_decoded(value))
    return texts


def test_report_redaction_removes_generated_secrets_and_keeps_diagnostics(tmp_path: Path) -> None:
    report = tmp_path / "newman.json"
    report.write_text(json.dumps(_report()), encoding="utf-8")
    result = _ps(
        f"Invoke-ReportRedaction -ReportPath {_quote(report)} -Python {_quote(sys.executable)} "
        f"-WorkDir {_quote(tmp_path)}"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "report redacted" in result.stdout
    redacted = json.loads(report.read_text(encoding="utf-8"))
    everything = [json.dumps(redacted), *_decoded(redacted)]
    for secret in (JWT, JWT2, PASSWORD):
        assert not any(secret in text for text in everything)
    env = {v["key"]: v["value"] for v in redacted["environment"]["values"]}
    assert env["owner_password"] == env["access_token"] == env["intruder_token"] == "[REDACTED]"
    assert env["owner_email"] == "postman-owner-1@example.com"  # not a credential
    executions = redacted["run"]["executions"]
    assert [e["request"]["header"][0]["value"] for e in executions[1:]] == ["[REDACTED]"] * 2
    assert "[REDACTED]" in executions[0]["request"]["body"]["raw"]
    assert json.loads(_decoded(executions[0])[0]) == {
        "access_token": "[REDACTED]", "token_type": "bearer"
    }
    # diagnostics survive: names, assertions, status codes, stats, templated headers
    assert [e["item"]["name"] for e in executions] == [
        "Register owner", "Current user", "Risks as intruder"
    ]
    assert [e["assertions"][0]["assertion"] for e in executions] == [
        "status is 201", "it is the owner", "status is 404"
    ]
    assert [e["response"]["code"] for e in executions] == [201, 200, 404]
    assert json.loads(_decoded(executions[2])[0]) == {"error": {"code": "NOT_FOUND"}}
    assert redacted["run"]["stats"] == {"assertions": {"total": 3, "failed": 0}}
    template = redacted["collection"]["item"][0]["request"]["header"][0]["value"]
    assert template == "Bearer {{access_token}}"
