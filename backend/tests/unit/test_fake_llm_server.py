"""M8 P1 step 8: the TEST-ONLY fake LLM server used by the Postman/Newman run."""

from __future__ import annotations

import importlib.util
import json
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

from backend.agents import prompts
from backend.agents.llm import OpenAICompatChatModel

ROOT = Path(__file__).resolve().parents[3]


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "fake_llm_server", ROOT / "scripts" / "fake_llm_server.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FAKE = _module()


@pytest.fixture()
def server() -> Iterator[Any]:
    srv = FAKE.serve(0)  # any free port
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def test_binds_to_loopback_only(server: Any) -> None:
    assert server.server_address[0] == "127.0.0.1"


def test_answers_each_real_prompt_kind_with_valid_json() -> None:
    plan = json.loads(FAKE.answer(prompts.supervisor_system()))
    assert [item["agent"] for item in plan["items"]] == list(FAKE.SPECIALISTS)
    finding = json.loads(FAKE.answer(prompts.specialist_system("financial")))
    assert finding["status"] == "ok" and "Fake test provider" in finding["narrative"]
    scenario = json.loads(FAKE.answer(prompts.scenario_translator_system()))
    assert scenario["candidate"] == {"name": "Fake LLM revenue shock", "revenue_change_pct": -12.0}
    assert "fake test provider" in scenario["mapping_notes"][0]
    assert "error" in json.loads(FAKE.answer("Something else"))


def test_round_trip_through_the_production_adapter_reports_usage(server: Any) -> None:
    port = server.server_address[1]
    model = OpenAICompatChatModel(
        base_url=f"http://127.0.0.1:{port}", api_key="ollama", model="llama3.1", provider="ollama"
    )
    system = prompts.scenario_translator_system()
    result = model.complete_with_usage(system=system, user="revenue falls")
    assert json.loads(result.text)["candidate"]["revenue_change_pct"] == -12.0
    assert result.tokens_in == (len(system) + len("revenue falls")) // 4
    assert result.tokens_out == len(result.text) // 4


def test_rejects_unknown_paths_and_malformed_requests(server: Any) -> None:
    base = f"http://127.0.0.1:{server.server_address[1]}"
    assert httpx.post(f"{base}/other", json={}).status_code == 404
    assert httpx.post(f"{base}/chat/completions", content=b"not json").status_code == 400
    assert httpx.get(base).json() == {"status": "ok", "provider": "fake-test-llm"}
