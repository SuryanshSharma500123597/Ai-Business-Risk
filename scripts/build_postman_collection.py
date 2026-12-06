"""Build the Postman collection and environment template (M8 P1 step 8).

Writes ``docs/postman/AI_Business_Risk_M8.postman_collection.json`` and
``docs/postman/AI_Business_Risk_M8.postman_environment.json`` deterministically, so the
~80 requests and their test scripts are maintained here rather than by hand.

The collection runs top to bottom against a fresh, isolated test server
(``scripts/run_postman.ps1``): it registers two throw-away users with generated
credentials, creates its own data and deletes it at the end. No credentials, tokens or
database ids are stored in the files. The AI-scenario requests need an LLM; the runner
wires the TEST-ONLY fake provider (``scripts/fake_llm_server.py``).

Run: ``python scripts/build_postman_collection.py``.
"""

# The embedded JavaScript test lines stay unwrapped so the generated scripts read cleanly.
# ruff: noqa: E501

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "postman"
COLLECTION = OUT_DIR / "AI_Business_Risk_M8.postman_collection.json"
ENVIRONMENT = OUT_DIR / "AI_Business_Risk_M8.postman_environment.json"

ENV_KEYS = [
    "access_token", "intruder_token", "owner_email", "owner_password", "intruder_email",
    "company_id", "manual_company_id", "weights_id", "weights_v2_id", "analysis_id",
    "plain_analysis_id", "params_analysis_id", "text_analysis_id", "cancel_text_analysis_id",
    "abort_text_analysis_id", "pending_scenario_id", "cancel_scenario_id", "scenario_id",
    "ai_scenario_id", "breach_policy_id", "breach_policy_v2_id", "stress_test_id",
    "ai_stress_test_id", "risks_snapshot", "anomalies_snapshot", "poll_attempts",
    "progress_last_seq",
]
ZERO_UUID = "00000000-0000-0000-0000-000000000000"
SHOCK = {"name": "Postman revenue shock", "revenue_change_pct": -10.0}
WEIGHTS = {
    "financial_strength": 0.2, "liquidity": 0.2, "market": 0.1, "credit": 0.2,
    "operational": 0.1, "concentration": 0.1, "macro": 0.1,
}
WEIGHTS_V2 = {**WEIGHTS, "financial_strength": 0.3, "liquidity": 0.1}


# --- script snippets ----------------------------------------------------------------------


def status(code: int) -> str:
    return f'pm.test("status is {code}", () => pm.response.to.have.status({code}));'


def error(code: str) -> str:
    return (
        f'pm.test("error envelope with code {code}", () => {{\n'
        "  const e = pm.response.json().error;\n"
        f'  pm.expect(e.code).to.eql("{code}");\n'
        '  pm.expect(e).to.have.all.keys("code", "message", "details");\n'
        "});"
    )


def fails(code: int, error_code: str) -> str:
    return status(code) + "\n" + error(error_code)


def has_keys(*keys: str) -> str:
    quoted = ", ".join(f'"{k}"' for k in keys)
    return (
        f'pm.test("body has {", ".join(keys)}", () => '
        f"pm.expect(pm.response.json()).to.include.all.keys({quoted}));"
    )


def save(var: str, expr: str) -> str:
    return f'pm.environment.set("{var}", {expr});'


AUTH_OWNER = "{{access_token}}"
AUTH_INTRUDER = "{{intruder_token}}"


def request(
    name: str,
    method: str,
    path: str,
    *,
    tests: str,
    body: Any = None,
    auth: str | None = AUTH_OWNER,
    prerequest: str = "",
    description: str = "",
) -> dict[str, Any]:
    raw_path, _, query = path.partition("?")
    url: dict[str, Any] = {
        "raw": "{{base_url}}" + path,
        "host": ["{{base_url}}"],
        "path": [p for p in raw_path.split("/") if p],
    }
    if query:
        url["query"] = [
            {"key": k, "value": v}
            for k, v in (pair.split("=", 1) for pair in query.split("&"))
        ]
    headers = []
    if auth is not None:
        headers.append({"key": "Authorization", "value": f"Bearer {auth}"})
    item: dict[str, Any] = {
        "name": name,
        "request": {"method": method, "header": headers, "url": url},
        "event": [{"listen": "test", "script": {"type": "text/javascript",
                                                 "exec": tests.split("\n")}}],
    }
    if description:
        item["request"]["description"] = description
    if body is not None:
        headers.append({"key": "Content-Type", "value": "application/json"})
        item["request"]["body"] = {
            "mode": "raw",
            "raw": body if isinstance(body, str) else json.dumps(body, indent=2),
            "options": {"raw": {"language": "json"}},
        }
    if prerequest:
        item["event"].insert(0, {"listen": "prerequest", "script": {
            "type": "text/javascript", "exec": prerequest.split("\n")}})
    return item


def folder(name: str, description: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    return {"name": name, "description": description, "item": items}


POLL_PRE = (
    "// Wait between polls (the analysis runs in the background after the 202).\n"
    'const wait = Number(pm.environment.get("poll_interval_ms") || 500);\n'
    "setTimeout(() => {}, wait);"
)


def poll(name: str, var: str, *, until: str, then: str) -> dict[str, Any]:
    """GET the analysis status until ``until`` (JS on ``body``) holds, then run ``then``."""
    tests = (
        "const body = pm.response.json();\n"
        'const attempts = Number(pm.environment.get("poll_attempts") || 0);\n'
        'const limit = Number(pm.environment.get("poll_max_attempts") || 120);\n'
        f"const done = {until};\n"
        "if (!done && attempts < limit && pm.response.code === 200) {\n"
        '  pm.environment.set("poll_attempts", attempts + 1);\n'
        "  postman.setNextRequest(pm.info.requestName);\n"
        "} else {\n"
        '  pm.environment.set("poll_attempts", 0);\n'
        f"  {status(200)}\n"
        '  pm.test("polling finished before the attempt limit", () => pm.expect(done).to.be.true);\n'
        + "\n".join("  " + line for line in then.split("\n"))
        + "\n}"
    )
    return request(name, "GET", f"/api/v1/analyses/{{{{{var}}}}}", tests=tests,
                   prerequest=POLL_PRE)


# --- folders ------------------------------------------------------------------------------


def setup() -> dict[str, Any]:
    register_pre = (
        "// Throw-away credentials generated per run (never stored in the files).\n"
        'const tag = pm.variables.replaceIn("{{$randomUUID}}").slice(0, 8);\n'
        'pm.environment.set("owner_email", `postman-owner-${tag}@example.com`);\n'
        'pm.environment.set("owner_password", "Pm" + pm.variables.replaceIn("{{$randomUUID}}") + "A1");'
    )
    intruder_pre = (
        'const tag = pm.variables.replaceIn("{{$randomUUID}}").slice(0, 8);\n'
        'pm.environment.set("intruder_email", `postman-intruder-${tag}@example.com`);\n'
        'pm.environment.set("intruder_password", "Pm" + pm.variables.replaceIn("{{$randomUUID}}") + "A1");'
    )
    token_tests = (
        has_keys("access_token", "token_type", "expires_in", "user") + "\n"
        'pm.test("token type is bearer", () => '
        'pm.expect(pm.response.json().token_type.toLowerCase()).to.eql("bearer"));\n'
        'pm.test("user has no password field", () => '
        'pm.expect(pm.response.json().user).to.not.have.any.keys("password", "password_hash"));'
    )
    return folder("00 Setup", "Health, two throw-away users (owner and intruder), current user.", [
        request("Health", "GET", "/api/v1/health", auth=None, tests="\n".join([
            status(200),
            'pm.test("health contract", () => {',
            "  const b = pm.response.json();",
            '  pm.expect(b).to.have.all.keys("status", "db", "llm", "version");',
            '  pm.expect(b.status).to.eql("ok");',
            "  pm.expect(b.db).to.be.true;",
            "});",
            'pm.test("an LLM is configured (the test-only fake provider)", () => '
            'pm.expect(pm.response.json().llm).to.eql("configured"));',
        ])),
        request("Register owner", "POST", "/api/v1/auth/register", auth=None,
                prerequest=register_pre,
                body='{\n  "email": "{{owner_email}}",\n  "password": "{{owner_password}}"\n}',
                tests="\n".join([status(201), token_tests,
                                 save("access_token", "pm.response.json().access_token")])),
        request("Login owner", "POST", "/api/v1/auth/login", auth=None,
                body='{\n  "email": "{{owner_email}}",\n  "password": "{{owner_password}}"\n}',
                tests="\n".join([status(200), token_tests,
                                 save("access_token", "pm.response.json().access_token")])),
        request("Register intruder", "POST", "/api/v1/auth/register", auth=None,
                prerequest=intruder_pre,
                body='{\n  "email": "{{intruder_email}}",\n  "password": "{{intruder_password}}"\n}',
                tests="\n".join([status(201),
                                 save("intruder_token", "pm.response.json().access_token")])),
        request("Current user", "GET", "/api/v1/auth/me", tests="\n".join([
            status(200),
            has_keys("id", "email", "role", "created_at"),
            'pm.test("it is the owner", () => pm.expect(pm.response.json().email)'
            '.to.eql(pm.environment.get("owner_email")));',
        ])),
    ])


def auth_negatives() -> dict[str, Any]:
    return folder("01 Auth negatives", "Missing/invalid tokens, bad credentials, weak passwords.", [
        request("Me without token", "GET", "/api/v1/auth/me", auth=None,
                tests=fails(401, "UNAUTHORIZED")),
        request("Me with invalid token", "GET", "/api/v1/auth/me", auth="not.a.valid-token",
                tests=fails(401, "UNAUTHORIZED")),
        request("Login with wrong password", "POST", "/api/v1/auth/login", auth=None,
                body='{\n  "email": "{{owner_email}}",\n  "password": "Wrong-Passw0rd"\n}',
                tests=fails(401, "UNAUTHORIZED")),
        request("Register weak password", "POST", "/api/v1/auth/register", auth=None,
                body={"email": "postman-weak@example.com", "password": "short"},
                tests=fails(422, "VALIDATION_ERROR")),
        request("Register duplicate email", "POST", "/api/v1/auth/register", auth=None,
                body='{\n  "email": "{{owner_email}}",\n  "password": "{{owner_password}}"\n}',
                tests=fails(422, "VALIDATION_ERROR") + "\n"
                'pm.test("does not confirm the account or name the email field", () => { '
                'const e = pm.response.json().error; '
                'pm.expect(e.details).to.not.have.property("field"); '
                'pm.expect(e.message).to.not.include("already registered"); });'),
        request("Register missing fields", "POST", "/api/v1/auth/register", auth=None,
                body={}, tests=fails(422, "VALIDATION_ERROR")),
    ])


def companies() -> dict[str, Any]:
    company_keys = has_keys("id", "name", "sector", "currency", "data_origin",
                            "generator_config", "period_count", "coverage_report", "periods")
    return folder("02 Companies", "Create (synthetic and manual), read, update, validation, ownership.", [
        request("Create synthetic company", "POST", "/api/v1/companies",
                body={"name": "Postman Manufacturing", "sector": "manufacturing",
                      "currency": "INR", "data_origin": "synthetic",
                      "generator_config": {"seed": 1001, "periods": 24}},
                tests="\n".join([status(201), company_keys,
                                 'pm.test("24 generated periods", () => '
                                 "pm.expect(pm.response.json().period_count).to.eql(24));",
                                 save("company_id", "pm.response.json().id")])),
        request("Create manual company (no data)", "POST", "/api/v1/companies",
                body={"name": "Postman Empty Retail", "sector": "retail", "data_origin": "manual"},
                tests="\n".join([status(201),
                                 'pm.test("no periods yet", () => '
                                 "pm.expect(pm.response.json().period_count).to.eql(0));",
                                 save("manual_company_id", "pm.response.json().id")])),
        request("List companies", "GET", "/api/v1/companies?limit=10&offset=0", tests="\n".join([
            status(200), has_keys("total", "items"),
            'pm.test("lists exactly the two companies created", () => {',
            "  const b = pm.response.json();",
            "  pm.expect(b.total).to.eql(2);",
            '  pm.expect(b.items.map(c => c.id)).to.include(pm.environment.get("company_id"));',
            "});",
        ])),
        request("Get company", "GET", "/api/v1/companies/{{company_id}}", tests="\n".join([
            status(200), company_keys,
            'pm.test("24 period summaries", () => pm.expect(pm.response.json().periods)'
            ".to.have.lengthOf(24));",
        ])),
        request("Update company", "PUT", "/api/v1/companies/{{company_id}}",
                body={"description": "Updated by the Postman collection"},
                tests="\n".join([status(200),
                                 'pm.test("description updated", () => '
                                 'pm.expect(pm.response.json().description)'
                                 '.to.eql("Updated by the Postman collection"));'])),
        request("Create company invalid body", "POST", "/api/v1/companies", body={"name": ""},
                tests=fails(422, "VALIDATION_ERROR")),
        request("Create synthetic company invalid generator", "POST", "/api/v1/companies",
                body={"name": "Too short", "sector": "manufacturing", "data_origin": "synthetic",
                      "generator_config": {"seed": 7, "periods": 6}},
                tests=fails(422, "VALIDATION_ERROR")),
        request("Ingest financials empty list", "POST",
                "/api/v1/companies/{{manual_company_id}}/financials", body={"periods": []},
                tests=fails(422, "VALIDATION_ERROR")),
        request("Extract document without a file", "POST",
                "/api/v1/companies/{{manual_company_id}}/documents/extract",
                tests=fails(422, "VALIDATION_ERROR"),
                description="Upload extraction needs a multipart file; none is sent here."),
        request("Extract document before a company exists, without a file", "POST",
                "/api/v1/documents/extract", tests=fails(422, "VALIDATION_ERROR")),
        request("Get company as intruder", "GET", "/api/v1/companies/{{company_id}}",
                auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
        request("Update company as intruder", "PUT", "/api/v1/companies/{{company_id}}",
                auth=AUTH_INTRUDER, body={"description": "x"}, tests=fails(404, "NOT_FOUND")),
        request("Get company malformed id", "GET", "/api/v1/companies/not-a-uuid",
                tests=fails(404, "NOT_FOUND")),
    ])


def weights() -> dict[str, Any]:
    return folder("03 Weights", "Custom composite weights: create, list, version, validation.", [
        request("Create weights", "POST", "/api/v1/weights",
                body={"name": "Postman weights", "weights": WEIGHTS},
                tests="\n".join([status(201), has_keys("id", "name", "weights", "is_default"),
                                 save("weights_id", "pm.response.json().id")])),
        request("List weights", "GET", "/api/v1/weights?limit=50&offset=0", tests="\n".join([
            status(200), has_keys("total", "items"),
            'pm.test("includes the new weights", () => pm.expect(pm.response.json().items'
            '.map(w => w.id)).to.include(pm.environment.get("weights_id")));',
        ])),
        request("New weights version", "PUT", "/api/v1/weights/{{weights_id}}",
                body={"name": "Postman weights v2", "weights": WEIGHTS_V2},
                tests="\n".join([status(201),
                                 'pm.test("a new id", () => pm.expect(pm.response.json().id)'
                                 '.to.not.eql(pm.environment.get("weights_id")));',
                                 save("weights_v2_id", "pm.response.json().id")])),
        request("Create weights missing dimensions", "POST", "/api/v1/weights",
                body={"name": "bad", "weights": {"liquidity": 0.5}},
                tests=fails(422, "VALIDATION_ERROR")),
    ])


def analyses() -> dict[str, Any]:
    accepted = (
        status(202) + "\n" + has_keys("analysis_id", "status", "scenario_confirmation_required")
        + '\npm.test("accepted as pending", () => pm.expect(pm.response.json().status)'
        '.to.eql("pending"));'
    )
    finished = 'body.status !== "pending" && body.status !== "running"'
    completed = (
        'pm.test("completed with a composite score", () => {\n'
        '  pm.expect(body.status).to.eql("completed");\n'
        "  pm.expect(body.composite_score).to.be.a(\"number\");\n"
        "  pm.expect(body.error).to.be.null;\n"
        "});"
    )
    paused = 'body.status === "running" && !!body.pending_scenario_id'
    return folder("04 Analyses", "Start analyses (202) and poll until finished or paused.", [
        request("Start ML analysis", "POST", "/api/v1/companies/{{company_id}}/analyses",
                body={"include_ml": True, "seed": 1001},
                tests="\n".join([accepted, save("analysis_id", "pm.response.json().analysis_id")])),
        poll("Poll ML analysis", "analysis_id", until=finished, then=completed),
        request("Start analysis with custom weights", "POST",
                "/api/v1/companies/{{company_id}}/analyses",
                body='{\n  "weights_id": "{{weights_v2_id}}"\n}',
                tests="\n".join([accepted,
                                 save("plain_analysis_id", "pm.response.json().analysis_id")])),
        poll("Poll weights analysis", "plain_analysis_id", until=finished, then=completed),
        request("Start params-scenario analysis", "POST",
                "/api/v1/companies/{{company_id}}/analyses",
                body={"scenario": {"mode": "params", "params": SHOCK}},
                tests="\n".join([accepted,
                                 'pm.test("params scenarios never wait for confirmation", () => '
                                 "pm.expect(pm.response.json().scenario_confirmation_required)"
                                 ".to.be.false);",
                                 save("params_analysis_id", "pm.response.json().analysis_id")])),
        poll("Poll params analysis", "params_analysis_id", until=finished, then=completed),
        request("List company analyses", "GET",
                "/api/v1/companies/{{company_id}}/analyses?limit=50&offset=0", tests="\n".join([
                    status(200), has_keys("total", "items"),
                    'pm.test("three analyses", () => pm.expect(pm.response.json().total).to.eql(3));',
                ])),
        request("Start analysis on company without data", "POST",
                "/api/v1/companies/{{manual_company_id}}/analyses", body={},
                tests=fails(409, "DATA_COVERAGE_LOW")),
        request("Start analysis unknown weights", "POST",
                "/api/v1/companies/{{company_id}}/analyses",
                body={"weights_id": ZERO_UUID}, tests=fails(404, "NOT_FOUND")),
        request("Start analysis unknown preset", "POST",
                "/api/v1/companies/{{company_id}}/analyses",
                body={"scenario": {"mode": "preset", "preset_id": "no_such_preset"}},
                tests=fails(404, "NOT_FOUND")),
        request("Start analysis as intruder", "POST",
                "/api/v1/companies/{{company_id}}/analyses", auth=AUTH_INTRUDER, body={},
                tests=fails(404, "NOT_FOUND")),
        request("Cancel a completed analysis", "POST", "/api/v1/analyses/{{analysis_id}}/cancel",
                tests=fails(409, "RUN_STATE_INVALID")),
        request("Get analysis malformed id", "GET", "/api/v1/analyses/not-a-uuid",
                tests=fails(404, "NOT_FOUND")),
        request("Get analysis unknown id", "GET", f"/api/v1/analyses/{ZERO_UUID}",
                tests=fails(404, "NOT_FOUND")),
        request("Get analysis as intruder", "GET", "/api/v1/analyses/{{analysis_id}}",
                auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
        # AI (text) scenarios: the test-only fake LLM translates; the run pauses.
        request("Start text-scenario analysis (confirm path)", "POST",
                "/api/v1/companies/{{company_id}}/analyses",
                body={"scenario": {"mode": "text", "text": "Revenue drops about 12 percent"}},
                tests="\n".join([accepted,
                                 'pm.test("confirmation required", () => '
                                 "pm.expect(pm.response.json().scenario_confirmation_required)"
                                 ".to.be.true);",
                                 save("text_analysis_id", "pm.response.json().analysis_id")])),
        poll("Poll until awaiting confirmation", "text_analysis_id", until=paused,
             then=save("pending_scenario_id", "body.pending_scenario_id")),
        request("Start text-scenario analysis (cancel path)", "POST",
                "/api/v1/companies/{{company_id}}/analyses",
                body={"scenario": {"mode": "text", "text": "Revenue falls"}},
                tests="\n".join([accepted,
                                 save("cancel_text_analysis_id",
                                      "pm.response.json().analysis_id")])),
        poll("Poll second paused analysis", "cancel_text_analysis_id", until=paused,
             then=save("cancel_scenario_id", "body.pending_scenario_id")),
        request("Start text-scenario analysis (abort path)", "POST",
                "/api/v1/companies/{{company_id}}/analyses",
                body={"scenario": {"mode": "text", "text": "Costs rise"}},
                tests="\n".join([accepted,
                                 save("abort_text_analysis_id",
                                      "pm.response.json().analysis_id")])),
        poll("Poll third paused analysis", "abort_text_analysis_id", until=paused, then=""),
    ])


def paused_and_resume() -> dict[str, Any]:
    finished = 'body.status !== "pending" && body.status !== "running"'
    return folder("05 Pause, confirm, cancel", "Unsupported transitions while paused, then resume.", [
        request("Explanations while paused", "GET",
                "/api/v1/analyses/{{text_analysis_id}}/explanations",
                tests=fails(409, "RUN_STATE_INVALID") + "\n"
                'pm.test("reports the running status", () => pm.expect(pm.response.json()'
                '.error.details.status).to.eql("running"));'),
        request("Stress test while paused", "POST",
                "/api/v1/analyses/{{text_analysis_id}}/stress-tests",
                body='{\n  "scenario_id": "{{pending_scenario_id}}"\n}',
                tests=fails(409, "RUN_STATE_INVALID")),
        request("Add scenario while paused", "POST",
                "/api/v1/analyses/{{text_analysis_id}}/scenarios",
                body={"mode": "params", "params": SHOCK}, tests=fails(409, "RUN_STATE_INVALID")),
        request("Confirm as intruder", "POST", "/api/v1/scenarios/{{pending_scenario_id}}/confirm",
                auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
        request("Confirm scenario", "POST", "/api/v1/scenarios/{{pending_scenario_id}}/confirm",
                tests="\n".join([
                    status(200), has_keys("scenario_id", "validated_params", "clamped"),
                    'pm.test("the fake provider translation (-12% revenue)", () => '
                    "pm.expect(pm.response.json().validated_params.revenue_change_pct)"
                    ".to.eql(-12));",
                ])),
        poll("Poll confirmed analysis", "text_analysis_id", until=finished,
             then='pm.test("completed after confirmation", () => '
                  'pm.expect(body.status).to.eql("completed"));'),
        request("Confirm again", "POST", "/api/v1/scenarios/{{pending_scenario_id}}/confirm",
                tests=fails(409, "RUN_STATE_INVALID")),
        request("Cancel scenario", "POST", "/api/v1/scenarios/{{cancel_scenario_id}}/cancel",
                tests="\n".join([status(200),
                                 'pm.test("cancelled", () => pm.expect(pm.response.json())'
                                 '.to.eql({scenario_id: pm.environment.get("cancel_scenario_id"), '
                                 'status: "cancelled"}));'])),
        poll("Poll cancelled-scenario analysis", "cancel_text_analysis_id", until=finished,
             then='pm.test("completed without the scenario", () => '
                  'pm.expect(body.status).to.eql("completed"));'),
        request("Confirm a cancelled scenario", "POST",
                "/api/v1/scenarios/{{cancel_scenario_id}}/confirm",
                tests=fails(409, "RUN_STATE_INVALID")),
        request("Cancel a paused analysis", "POST",
                "/api/v1/analyses/{{abort_text_analysis_id}}/cancel", tests="\n".join([
                    status(200),
                    'pm.test("cancelled", () => pm.expect(pm.response.json().status)'
                    '.to.eql("cancelled"));',
                ])),
        request("Confirm unknown scenario", "POST", f"/api/v1/scenarios/{ZERO_UUID}/confirm",
                tests=fails(404, "NOT_FOUND")),
    ])


def results() -> dict[str, Any]:
    return folder("06 Risk results", "Risks, anomalies, mitigations, report.", [
        request("Risks", "GET", "/api/v1/analyses/{{analysis_id}}/risks", tests="\n".join([
            status(200), has_keys("dimensions", "composite", "factors", "detail_available"),
            "const b = pm.response.json();",
            'pm.test("composite score, severity and weights", () => {',
            "  pm.expect(b.composite.score).to.be.within(0, 100);",
            '  pm.expect(b.composite.severity).to.be.a("string").and.not.empty;',
            "  const w = Object.values(b.composite.weights_used).reduce((s, v) => s + v, 0);",
            "  pm.expect(w).to.be.closeTo(1, 1e-9);",
            "});",
            'pm.test("composite = sum of dimension contributions", () => {',
            "  const s = Object.values(b.composite.contributions).reduce((t, v) => t + v, 0);",
            "  pm.expect(s).to.be.closeTo(b.composite.score, 1e-6);",
            "});",
            'pm.test("dimensions carry scored metrics", () => {',
            "  pm.expect(Object.keys(b.dimensions).length).to.be.above(0);",
            "  for (const d of Object.values(b.dimensions)) {",
            '    pm.expect(d).to.include.all.keys("score", "severity", "metrics");',
            "    for (const m of d.metrics) pm.expect(m).to.include.all.keys("
            '"formula_id", "value", "score", "band_source", "contribution");',
            "  }",
            "});",
            'pm.test("sensitivity: per_weight, score_range, rank stability (D1)", () => {',
            "  const s = b.composite.sensitivity;",
            '  pm.expect(s).to.have.all.keys("per_weight", "score_range", "rank_stability");',
            "  pm.expect(s.score_range).to.be.at.least(0);",
            '  pm.expect(s.rank_stability.method).to.eql("spearman_of_weighted_contributions");',
            "  pm.expect(s.rank_stability.scenarios_evaluated).to.be.above(0);",
            "});",
            'pm.test("detail stored", () => pm.expect(b.detail_available).to.be.true);',
            'pm.test("factors listed", () => pm.expect(b.factors.length).to.be.above(0));',
            save("risks_snapshot", "JSON.stringify(b)"),
        ])),
        request("Risks with custom weights", "GET", "/api/v1/analyses/{{plain_analysis_id}}/risks",
                tests="\n".join([
                    status(200),
                    'pm.test("weights version names the custom weights", () => '
                    "pm.expect(pm.response.json().composite.weights_version)"
                    '.to.eql("weights:" + pm.environment.get("weights_v2_id")));',
                    'pm.test("weights used are the custom ones", () => '
                    "pm.expect(pm.response.json().composite.weights_used.financial_strength)"
                    ".to.eql(0.3));",
                ])),
        request("Risks as intruder", "GET", "/api/v1/analyses/{{analysis_id}}/risks",
                auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
        request("Risks without token", "GET", "/api/v1/analyses/{{analysis_id}}/risks", auth=None,
                tests=fails(401, "UNAUTHORIZED")),
        request("Bankruptcy models (experimental)", "GET",
                "/api/v1/analyses/{{analysis_id}}/bankruptcy-models", tests="\n".join([
                    status(200), has_keys("experimental", "status", "models", "limitations"),
                    'pm.test("marked experimental", () => '
                    "pm.expect(pm.response.json().experimental).to.be.true);",
                ])),
        request("Anomalies (ML on)", "GET", "/api/v1/analyses/{{analysis_id}}/anomalies",
                tests="\n".join([
                    status(200), has_keys("enabled", "items"),
                    "const b = pm.response.json();",
                    'pm.test("enabled with flagged periods and SHAP drivers", () => {',
                    "  pm.expect(b.enabled).to.be.true;",
                    "  pm.expect(b.items.length).to.be.above(0);",
                    "  for (const a of b.items) {",
                    '    pm.expect(a).to.have.all.keys("period", "score", "top_drivers",'
                    ' "explainer", "explainer_version");',
                    "    pm.expect(a.top_drivers.length).to.be.above(0);",
                    "  }",
                    "});",
                    save("anomalies_snapshot", "JSON.stringify(b)"),
                ])),
        request("Anomalies (ML off)", "GET", "/api/v1/analyses/{{plain_analysis_id}}/anomalies",
                tests="\n".join([status(200),
                                 'pm.test("disabled, no items", () => pm.expect(pm.response.json())'
                                 ".to.eql({enabled: false, items: [], status: 'not_requested',"
                                 " reason: null, run: null}));"])),
        request("Mitigations", "GET", "/api/v1/analyses/{{params_analysis_id}}/mitigations",
                tests="\n".join([
                    status(200), has_keys("items"),
                    'pm.test("library-grounded items", () => {',
                    "  for (const m of pm.response.json().items) pm.expect(m).to.include.all.keys("
                    '"id", "library_id", "action", "confidence", "verified_numbers");',
                    "});",
                ])),
        request("Report (scenario run)", "GET", "/api/v1/analyses/{{params_analysis_id}}/report",
                tests="\n".join([
                    status(200),
                    has_keys("status", "summary", "sections", "disclaimers", "verification",
                             "stress"),
                    "const b = pm.response.json();",
                    'pm.test("verified report with stress summary", () => {',
                    '  pm.expect(b.status).to.eql("verified");',
                    "  pm.expect(b.verification.passed).to.be.true;",
                    '  pm.expect(b.stress).to.include.all.keys("breaches", "deltas", "waterfall");',
                    "});",
                ])),
        request("Report (no scenario)", "GET", "/api/v1/analyses/{{analysis_id}}/report",
                tests=fails(404, "NOT_FOUND")),
    ])


def policies() -> dict[str, Any]:
    policy_keys = has_keys("id", "name", "runway_months", "dscr", "interest_coverage",
                           "resolved", "previous_id", "is_latest")
    return folder("07 Breach policies", "Create, read, version, validation, ownership.", [
        request("Create breach policy", "POST", "/api/v1/breach-policies",
                body={"name": "Postman policy", "dscr": 3.0},
                tests="\n".join([
                    status(201), policy_keys,
                    'pm.test("unset thresholds resolve to the frozen defaults", () => '
                    "pm.expect(pm.response.json().resolved).to.eql("
                    "{runway_months: 6, dscr: 3, interest_coverage: 1.5}));",
                    save("breach_policy_id", "pm.response.json().id"),
                ])),
        request("Get breach policy", "GET", "/api/v1/breach-policies/{{breach_policy_id}}",
                tests="\n".join([status(200), policy_keys])),
        request("List breach policies", "GET", "/api/v1/breach-policies?limit=50&offset=0",
                tests="\n".join([status(200), has_keys("total", "items")])),
        request("New policy version", "PUT", "/api/v1/breach-policies/{{breach_policy_id}}",
                body={"name": "Postman policy v2", "dscr": 1.0},
                tests="\n".join([
                    status(201),
                    'pm.test("links to the previous version", () => '
                    "pm.expect(pm.response.json().previous_id)"
                    '.to.eql(pm.environment.get("breach_policy_id")));',
                    save("breach_policy_v2_id", "pm.response.json().id"),
                ])),
        request("Version a superseded policy", "PUT",
                "/api/v1/breach-policies/{{breach_policy_id}}",
                body={"name": "stale", "dscr": 2.0}, tests=fails(409, "RUN_STATE_INVALID")),
        request("Create policy without thresholds", "POST", "/api/v1/breach-policies",
                body={"name": "empty"}, tests=fails(422, "VALIDATION_ERROR")),
        request("Create policy out of range", "POST", "/api/v1/breach-policies",
                body={"name": "bad", "dscr": -1}, tests=fails(422, "VALIDATION_ERROR")),
        request("Get policy as intruder", "GET", "/api/v1/breach-policies/{{breach_policy_v2_id}}",
                auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
    ])


def scenarios() -> dict[str, Any]:
    return folder("08 Scenarios", "Presets and scenarios added to a finished analysis.", [
        request("Scenario presets", "GET", "/api/v1/scenarios/presets", tests="\n".join([
            status(200),
            'pm.test("the frozen preset library", () => {',
            "  const ids = pm.response.json().map(p => p.preset_id);",
            '  pm.expect(ids).to.include.members(["recession", "rate_shock", "combined_stress"]);',
            "});",
        ])),
        request("Add params scenario", "POST", "/api/v1/analyses/{{analysis_id}}/scenarios",
                body={"mode": "params", "params": SHOCK}, tests="\n".join([
                    status(201), has_keys("scenario_id", "validated_params", "clamped"),
                    save("scenario_id", "pm.response.json().scenario_id"),
                ])),
        request("Add text scenario (fake LLM)", "POST",
                "/api/v1/analyses/{{analysis_id}}/scenarios",
                body={"mode": "text", "text": "Revenue drops about 12 percent"}, tests="\n".join([
                    status(201),
                    has_keys("scenario_id", "translated_params", "mapping_notes", "status"),
                    'pm.test("awaits confirmation", () => pm.expect(pm.response.json().status)'
                    '.to.eql("awaiting_confirmation"));',
                    save("ai_scenario_id", "pm.response.json().scenario_id"),
                ])),
        request("Stress test an unconfirmed AI scenario", "POST",
                "/api/v1/analyses/{{analysis_id}}/stress-tests",
                body='{\n  "scenario_id": "{{ai_scenario_id}}"\n}',
                tests=fails(409, "SCENARIO_PENDING_CONFIRM")),
        request("Confirm standalone AI scenario", "POST",
                "/api/v1/scenarios/{{ai_scenario_id}}/confirm", tests=status(200)),
        request("Add scenario out of bounds", "POST", "/api/v1/analyses/{{analysis_id}}/scenarios",
                body={"mode": "params", "params": {"name": "x", "revenue_change_pct": -500}},
                tests=fails(422, "SCENARIO_OUT_OF_BOUNDS")),
        request("Add scenario body/mode mismatch", "POST",
                "/api/v1/analyses/{{analysis_id}}/scenarios",
                body={"mode": "params", "text": "no params"}, tests=fails(422, "VALIDATION_ERROR")),
        request("Add scenario as intruder", "POST", "/api/v1/analyses/{{analysis_id}}/scenarios",
                auth=AUTH_INTRUDER, body={"mode": "params", "params": SHOCK},
                tests=fails(404, "NOT_FOUND")),
        request("List scenario history", "GET", "/api/v1/analyses/{{analysis_id}}/scenarios",
                tests="\n".join([
                    status(200), has_keys("total", "items"),
                    "const b = pm.response.json();",
                    'pm.test("both added scenarios are stored, newest first", () => {',
                    "  const ids = b.items.map(i => i.id);",
                    '  pm.expect(ids).to.include(pm.environment.get("scenario_id"));',
                    '  pm.expect(ids).to.include(pm.environment.get("ai_scenario_id"));',
                    "  const times = b.items.map(i => i.created_at);",
                    "  pm.expect(times).to.eql([...times].sort().reverse());",
                    "  pm.expect(b.total).to.eql(b.items.length);",
                    "});",
                    'pm.test("every item carries its parameters, status and origin", () => {',
                    "  b.items.forEach(i => {",
                    '    pm.expect(i).to.have.all.keys("id", "name", "type", "origin", "status", '
                    '"params", "clamped", "mapping_notes", "source_text", "created_at", "updated_at");',
                    '    pm.expect(i.params).to.be.an("object");',
                    "  });",
                    "});",
                    'pm.test("the confirmed AI scenario is validated and keeps its notes", () => {',
                    '  const ai = b.items.find(i => i.id === pm.environment.get("ai_scenario_id"));',
                    '  pm.expect(ai.type).to.eql("ai");',
                    '  pm.expect(ai.status).to.eql("validated");',
                    '  pm.expect(ai.origin).to.eql("standalone");',
                    "  pm.expect(ai.mapping_notes.length).to.be.above(0);",
                    "});",
                ])),
        request("List scenario history page", "GET",
                "/api/v1/analyses/{{analysis_id}}/scenarios?limit=1&offset=0",
                tests="\n".join([
                    status(200),
                    'pm.test("one item, with the full total", () => {',
                    "  const b = pm.response.json();",
                    "  pm.expect(b.items.length).to.eql(1);",
                    "  pm.expect(b.total).to.be.above(1);",
                    "});",
                ])),
        request("List scenario history bad limit", "GET",
                "/api/v1/analyses/{{analysis_id}}/scenarios?limit=0",
                tests=fails(422, "VALIDATION_ERROR")),
        request("List scenario history as intruder", "GET",
                "/api/v1/analyses/{{analysis_id}}/scenarios", auth=AUTH_INTRUDER,
                tests=fails(404, "NOT_FOUND")),
        request("List scenario history unknown analysis", "GET",
                f"/api/v1/analyses/{ZERO_UUID}/scenarios", tests=fails(404, "NOT_FOUND")),
    ])


def stress() -> dict[str, Any]:
    stress_keys = has_keys("id", "analysis_id", "scenario_id", "horizon_months", "baseline",
                           "stressed", "kpi_comparison", "breaches", "waterfall", "policy",
                           "result_hash")
    return folder("09 Stress tests", "Run a stress test with a policy and read it back.", [
        request("Run stress test", "POST", "/api/v1/analyses/{{analysis_id}}/stress-tests",
                body='{\n  "scenario_id": "{{scenario_id}}",\n'
                     '  "breach_policy_id": "{{breach_policy_v2_id}}"\n}',
                tests="\n".join([
                    status(200), stress_keys,
                    "const b = pm.response.json();",
                    'pm.test("baseline and stressed trajectories over the horizon", () => {',
                    "  for (const run of [b.baseline, b.stressed]) {",
                    "    pm.expect(run.trajectory).to.have.lengthOf(b.horizon_months);",
                    '    pm.expect(run.trajectory[0]).to.include.all.keys("revenue", "ebitda", '
                    '"cash", "debt", "dscr", "interest_coverage", "runway_months");',
                    "  }",
                    "});",
                    'pm.test("KPI comparison at trough and end", () => {',
                    "  const scopes = new Set(b.kpi_comparison.map(k => k.scope));",
                    '  pm.expect([...scopes].sort()).to.eql(["end", "trough"]);',
                    "});",
                    'pm.test("breach statuses are from the frozen set", () => {',
                    "  for (const r of b.breaches) pm.expect("
                    '["breached", "not_breached", "unevaluable"]).to.include(r.status);',
                    "});",
                    'pm.test("waterfall closes within 0.5%", () => {',
                    "  const sum = (xs) => xs.reduce((s, p) => s + p.ebitda, 0);",
                    "  const total = sum(b.stressed.trajectory) - sum(b.baseline.trajectory);",
                    "  const parts = b.waterfall.reduce((s, w) => s + w.delta_ebitda, 0);",
                    "  pm.expect(Math.abs(parts - total)).to.be.at.most(0.005 * Math.abs(total) + 1e-6);",
                    "});",
                    'pm.test("the policy thresholds were applied", () => {',
                    '  pm.expect(b.policy.breach_policy_id).to.eql(pm.environment.get("breach_policy_v2_id"));',
                    "  pm.expect(b.policy.thresholds.dscr).to.eql(1);",
                    "});",
                    save("stress_test_id", "b.id"),
                    save("stress_snapshot", "JSON.stringify(b)"),
                ])),
        request("Get stress test", "GET", "/api/v1/stress-tests/{{stress_test_id}}",
                tests="\n".join([
                    status(200),
                    'pm.test("identical to the created result", () => '
                    "pm.expect(pm.response.json())"
                    '.to.eql(JSON.parse(pm.environment.get("stress_snapshot"))));',
                ])),
        request("Stress test the confirmed AI scenario", "POST",
                "/api/v1/analyses/{{analysis_id}}/stress-tests",
                body='{\n  "scenario_id": "{{ai_scenario_id}}"\n}',
                tests="\n".join([status(200),
                                 'pm.test("default thresholds", () => pm.expect(pm.response.json()'
                                 ".policy.breach_policy_id).to.be.null);",
                                 save("ai_stress_test_id", "pm.response.json().id")])),
        request("Stress test unknown scenario", "POST",
                "/api/v1/analyses/{{analysis_id}}/stress-tests",
                body={"scenario_id": ZERO_UUID}, tests=fails(404, "NOT_FOUND")),
        request("Stress test superseded policy", "POST",
                "/api/v1/analyses/{{analysis_id}}/stress-tests",
                body='{\n  "scenario_id": "{{scenario_id}}",\n'
                     '  "breach_policy_id": "{{breach_policy_id}}"\n}',
                tests=fails(409, "RUN_STATE_INVALID")),
        request("Stress test scenario of another analysis", "POST",
                "/api/v1/analyses/{{plain_analysis_id}}/stress-tests",
                body='{\n  "scenario_id": "{{scenario_id}}"\n}', tests=fails(404, "NOT_FOUND")),
        request("Stress test missing scenario_id", "POST",
                "/api/v1/analyses/{{analysis_id}}/stress-tests", body={},
                tests=fails(422, "VALIDATION_ERROR")),
        request("Get stress test as intruder", "GET", "/api/v1/stress-tests/{{stress_test_id}}",
                auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
        request("Get stress test malformed id", "GET", "/api/v1/stress-tests/not-a-uuid",
                tests=fails(404, "NOT_FOUND")),
        request("List stress test history", "GET", "/api/v1/analyses/{{analysis_id}}/stress-tests",
                tests="\n".join([
                    status(200), has_keys("total", "items"),
                    "const b = pm.response.json();",
                    'pm.test("both stored stress tests are listed, newest first", () => {',
                    "  const ids = b.items.map(i => i.id);",
                    '  pm.expect(ids).to.include(pm.environment.get("stress_test_id"));',
                    '  pm.expect(ids).to.include(pm.environment.get("ai_stress_test_id"));',
                    "  const times = b.items.map(i => i.created_at);",
                    "  pm.expect(times).to.eql([...times].sort().reverse());",
                    "});",
                    'pm.test("items are summaries without trajectories", () => {',
                    "  b.items.forEach(i => {",
                    '    pm.expect(i).to.have.all.keys("id", "analysis_id", "scenario_id", '
                    '"scenario_name", "horizon_months", "breach_policy_id", "breached_rules", '
                    '"rules_evaluated", "result_hash", "created_at");',
                    "  });",
                    "});",
                    'pm.test("the policy run is recorded and matches the full result", () => {',
                    '  const s = b.items.find(i => i.id === pm.environment.get("stress_test_id"));',
                    '  pm.expect(s.breach_policy_id).to.eql(pm.environment.get("breach_policy_v2_id"));',
                    '  const full = JSON.parse(pm.environment.get("stress_snapshot"));',
                    "  pm.expect(s.result_hash).to.eql(full.result_hash);",
                    "  pm.expect(s.breached_rules).to.eql("
                    'full.breaches.filter(x => x.status === "breached").map(x => x.rule));',
                    "});",
                ])),
        request("List stress test history bad offset", "GET",
                "/api/v1/analyses/{{analysis_id}}/stress-tests?offset=-1",
                tests=fails(422, "VALIDATION_ERROR")),
        request("List stress test history as intruder", "GET",
                "/api/v1/analyses/{{analysis_id}}/stress-tests", auth=AUTH_INTRUDER,
                tests=fails(404, "NOT_FOUND")),
        request("List stress test history unknown analysis", "GET",
                f"/api/v1/analyses/{ZERO_UUID}/stress-tests", tests=fails(404, "NOT_FOUND")),
    ])


def trace() -> dict[str, Any]:
    return folder("10 Trace", "Persisted agent steps, LLM calls (fake provider) and usage.", [
        request("Trace", "GET", "/api/v1/analyses/{{analysis_id}}/trace", tests="\n".join([
            status(200), has_keys("run", "steps", "llm_calls", "guardrail_events", "usage"),
            "const b = pm.response.json();",
            'pm.test("one ordered run of steps", () => {',
            '  pm.expect(b.steps[0].node).to.eql("validate_data");',
            '  pm.expect(b.steps[b.steps.length - 1].node).to.eql("finalize");',
            "  b.steps.forEach((s, i) => pm.expect(s.seq).to.eql(i));",
            '  pm.expect(b.run.status).to.eql("completed");',
            "});",
            'pm.test("usage agrees with the listed calls", () => {',
            "  pm.expect(b.usage.instrumented).to.be.true;",
            "  pm.expect(b.usage.llm_calls).to.eql(b.llm_calls.length);",
            "  pm.expect(b.usage.steps).to.eql(b.steps.length);",
            "  const tin = b.llm_calls.reduce((s, c) => s + (c.tokens_in || 0), 0);",
            "  pm.expect(b.usage.tokens_in).to.eql(tin);",
            "});",
            'pm.test("LLM calls carry no prompt or response text", () => {',
            "  for (const c of b.llm_calls) pm.expect(c).to.have.all.keys("
            '"seq", "provider", "model", "purpose", "status", "tokens_in", "tokens_out", "latency_ms");',
            "});",
        ])),
        request("Trace of the confirmed run", "GET", "/api/v1/analyses/{{text_analysis_id}}/trace",
                tests="\n".join([
                    status(200),
                    "const b = pm.response.json();",
                    'pm.test("translator interrupted, then re-executed on resume", () => {',
                    '  const t = b.steps.filter(s => s.node === "scenario_translator").map(s => s.status);',
                    '  pm.expect(t).to.eql(["interrupted", "ok"]);',
                    "});",
                    'pm.test("both translation calls recorded", () => pm.expect(b.llm_calls'
                    '.filter(c => c.purpose === "scenario_translator")).to.have.lengthOf(2));',
                ])),
        request("Trace as intruder", "GET", "/api/v1/analyses/{{analysis_id}}/trace",
                auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
        request("Trace without token", "GET", "/api/v1/analyses/{{analysis_id}}/trace", auth=None,
                tests=fails(401, "UNAUTHORIZED")),
    ])


def progress() -> dict[str, Any]:
    """The progress journal: polling cursor, SSE replay, ownership (Stage 4C)."""
    ordered = "\n".join([
        "const b = pm.response.json();",
        'pm.test("events are ordered by a contiguous seq starting at 0", () => {',
        "  b.events.forEach((e, i) => pm.expect(e.seq).to.eql(i));",
        '  b.events.forEach(e => pm.expect(e).to.include.all.keys("analysis_id", "seq", "type", "ts"));',
        "});",
    ])
    sse_frames = "\n".join([
        'const frames = pm.response.text().split("\\n\\n").map(block => {',
        "  const f = {};",
        '  block.split("\\n").forEach(line => {',
        '    if (line.startsWith(":") || !line.trim()) return;',
        '    const i = line.indexOf(": ");',
        "    f[line.slice(0, i)] = line.slice(i + 2);",
        "  });",
        "  return f;",
        "}).filter(f => f.event);",
    ])
    sse_headers = "\n".join([
        'pm.test("an event stream", () => pm.expect(pm.response.headers.get("Content-Type"))'
        '.to.include("text/event-stream"));',
        'pm.test("not cached or buffered", () => {',
        '  pm.expect(pm.response.headers.get("Cache-Control")).to.eql("no-cache");',
        '  pm.expect(pm.response.headers.get("X-Accel-Buffering")).to.eql("no");',
        "});",
    ])
    return folder(
        "10a Progress journal",
        "Persistent progress events: /progress (cursor polling) and /events (SSE replay).",
        [
            request("Progress of a finished run", "GET",
                    "/api/v1/analyses/{{analysis_id}}/progress?limit=200", tests="\n".join([
                        status(200), has_keys("events", "last_seq", "status", "terminal"), ordered,
                        'pm.test("start, one terminal event, then nothing", () => {',
                        '  pm.expect(b.events[0].type).to.eql("run_started");',
                        '  const t = b.events.filter(e => ["completed", "failed", "cancelled"].includes(e.type));',
                        "  pm.expect(t).to.have.lengthOf(1);",
                        "  pm.expect(t[0]).to.eql(b.events[b.events.length - 1]);",
                        '  pm.expect(t[0].type).to.eql("completed");',
                        "  pm.expect(t[0].journal.recovered).to.be.false;",
                        "});",
                        'pm.test("terminal and agrees with the analysis status", () => {',
                        "  pm.expect(b.terminal).to.be.true;",
                        '  pm.expect(b.status).to.eql("completed");',
                        "  pm.expect(b.last_seq).to.eql(b.events.length - 1);",
                        "});",
                        'pm.test("node events pair up and carry no prompt text", () => {',
                        '  const s = b.events.filter(e => e.type === "node_started").map(e => e.node);',
                        '  const c = b.events.filter(e => e.type === "node_completed").map(e => e.node);',
                        "  pm.expect(c).to.eql(s);",
                        '  b.events.filter(e => e.type === "llm_call").forEach(e =>',
                        '    pm.expect(e).to.not.have.any.keys("prompt", "response", "text"));',
                        "});",
                        save("progress_last_seq", "b.last_seq"),
                    ])),
            request("Progress page by cursor", "GET",
                    "/api/v1/analyses/{{analysis_id}}/progress?after=2&limit=3", tests="\n".join([
                        status(200),
                        "const b = pm.response.json();",
                        'pm.test("after is a cursor: the next three events", () => {',
                        "  pm.expect(b.events.map(e => e.seq)).to.eql([3, 4, 5]);",
                        "  pm.expect(b.last_seq).to.eql(5);",
                        "  pm.expect(b.terminal).to.be.false;",
                        "});",
                    ])),
            request("Progress past the end", "GET",
                    "/api/v1/analyses/{{analysis_id}}/progress?after={{progress_last_seq}}",
                    tests="\n".join([
                        status(200),
                        "const b = pm.response.json();",
                        'pm.test("nothing newer, and nothing will follow", () => {',
                        "  pm.expect(b.events).to.eql([]);",
                        "  pm.expect(b.terminal).to.be.true;",
                        '  pm.expect(String(b.last_seq)).to.eql(pm.environment.get("progress_last_seq"));',
                        "});",
                    ])),
            request("Progress with an invalid cursor", "GET",
                    "/api/v1/analyses/{{analysis_id}}/progress?after=-5",
                    tests=fails(422, "VALIDATION_ERROR")),
            request("Progress with too large a page", "GET",
                    "/api/v1/analyses/{{analysis_id}}/progress?limit=500",
                    tests=fails(422, "VALIDATION_ERROR")),
            request("Progress of a paused-then-confirmed run", "GET",
                    "/api/v1/analyses/{{text_analysis_id}}/progress?limit=200", tests="\n".join([
                        status(200), ordered,
                        'pm.test("interrupted, paused, resumed, then one completed", () => {',
                        "  const t = b.events.map(e => e.type);",
                        '  pm.expect(t.indexOf("node_interrupted")).to.be.above(-1);',
                        '  pm.expect(t.indexOf("paused")).to.be.above(t.indexOf("node_interrupted"));',
                        '  pm.expect(t.indexOf("resumed")).to.be.above(t.indexOf("paused"));',
                        '  pm.expect(t.filter(x => x === "completed")).to.have.lengthOf(1);',
                        '  pm.expect(t[t.length - 1]).to.eql("completed");',
                        "});",
                    ])),
            request("Progress of a cancelled paused run", "GET",
                    "/api/v1/analyses/{{abort_text_analysis_id}}/progress?limit=200",
                    tests="\n".join([
                        status(200), ordered,
                        'pm.test("paused, then exactly one cancelled terminal event", () => {',
                        "  const t = b.events.map(e => e.type);",
                        '  pm.expect(t.slice(-2)).to.eql(["paused", "cancelled"]);',
                        '  pm.expect(t).to.not.include("resumed");',
                        "  pm.expect(b.terminal).to.be.true;",
                        '  pm.expect(b.status).to.eql("cancelled");',
                        "});",
                    ])),
            request("Progress as intruder", "GET", "/api/v1/analyses/{{analysis_id}}/progress",
                    auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
            request("Progress without token", "GET", "/api/v1/analyses/{{analysis_id}}/progress",
                    auth=None, tests=fails(401, "UNAUTHORIZED")),
            request("Event stream replay", "GET", "/api/v1/analyses/{{analysis_id}}/events",
                    tests="\n".join([
                        status(200), sse_headers, sse_frames,
                        'pm.test("replays the whole journal and ends at the terminal event", () => {',
                        '  pm.expect(pm.response.text().startsWith("retry: 3000")).to.be.true;',
                        "  frames.forEach((f, i) => pm.expect(Number(f.id)).to.eql(i));",
                        '  pm.expect(frames[0].event).to.eql("run_started");',
                        '  pm.expect(frames[frames.length - 1].event).to.eql("completed");',
                        '  pm.expect(frames.length - 1).to.eql(Number(pm.environment.get("progress_last_seq")));',
                        "});",
                        'pm.test("each frame is the same object /progress returns", () => {',
                        "  const e = JSON.parse(frames[2].data);",
                        '  pm.expect(e).to.include.all.keys("analysis_id", "seq", "type", "ts");',
                        "  pm.expect(e.seq).to.eql(2);",
                        "});",
                    ])),
            request("Event stream resumes after Last-Event-ID", "GET",
                    "/api/v1/analyses/{{analysis_id}}/events",
                    prerequest='pm.request.headers.add({key: "Last-Event-ID", value: "5"});',
                    tests="\n".join([
                        status(200), sse_frames,
                        'pm.test("only events after 5, nothing repeated", () => {',
                        "  pm.expect(Number(frames[0].id)).to.eql(6);",
                        "  frames.forEach((f, i) => pm.expect(Number(f.id)).to.eql(6 + i));",
                        '  pm.expect(frames[frames.length - 1].event).to.eql("completed");',
                        "});",
                    ])),
            request("Event stream after the terminal event", "GET",
                    "/api/v1/analyses/{{analysis_id}}/events",
                    prerequest=('pm.request.headers.add({key: "Last-Event-ID", value: '
                                'pm.environment.get("progress_last_seq")});'),
                    tests="\n".join([
                        status(200), sse_frames,
                        'pm.test("nothing left: the stream ends at once", () => '
                        "pm.expect(frames).to.have.lengthOf(0));",
                    ])),
            request("Event stream with an invalid Last-Event-ID", "GET",
                    "/api/v1/analyses/{{analysis_id}}/events",
                    prerequest='pm.request.headers.add({key: "Last-Event-ID", value: "abc"});',
                    tests=fails(422, "VALIDATION_ERROR")),
            request("Event stream as intruder", "GET", "/api/v1/analyses/{{analysis_id}}/events",
                    auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
            request("Event stream without token", "GET", "/api/v1/analyses/{{analysis_id}}/events",
                    auth=None, tests=fails(401, "UNAUTHORIZED")),
        ],
    )


def explanations() -> dict[str, Any]:
    return folder("11 Explanations", "Four layers; deterministic vs /risks, SHAP vs /anomalies.", [
        request("Explanations", "GET", "/api/v1/analyses/{{analysis_id}}/explanations",
                tests="\n".join([
                    status(200), has_keys("layers"),
                    "const layers = pm.response.json().layers;",
                    "const by = Object.fromEntries(layers.map(l => [l.layer, l]));",
                    'pm.test("four layers in the frozen order", () => pm.expect(layers.map(l => l.layer))'
                    '.to.eql(["deterministic", "shap", "counterfactual", "narrative"]));',
                    'pm.test("each layer is {layer, payload, caveats}", () => {',
                    '  for (const l of layers) pm.expect(l).to.have.all.keys("layer", "payload", "caveats");',
                    "});",
                    'pm.test("counterfactual and narrative are deferred", () => {',
                    "  for (const name of [\"counterfactual\", \"narrative\"]) {",
                    '    pm.expect(by[name].payload.status).to.eql("unavailable");',
                    '    pm.expect(by[name].payload.reason).to.include("deferred in M8 P1");',
                    "  }",
                    "});",
                    'pm.test("deterministic layer equals /risks and is exactly additive", () => {',
                    '  const risks = JSON.parse(pm.environment.get("risks_snapshot"));',
                    "  const d = by.deterministic.payload;",
                    '  pm.expect(d.status).to.eql("available");',
                    "  pm.expect(d.composite.score).to.eql(risks.composite.score);",
                    "  pm.expect(d.composite.severity).to.eql(risks.composite.severity);",
                    "  pm.expect(Math.abs(d.additivity.residual)).to.be.below(1e-9);",
                    "  for (const dim of d.dimensions) {",
                    "    pm.expect(dim.score).to.eql(risks.dimensions[dim.dimension].score);",
                    "    pm.expect(dim.contribution).to.eql(risks.composite.contributions[dim.dimension]);",
                    "  }",
                    "});",
                    'pm.test("SHAP layer equals /anomalies", () => {',
                    '  const anomalies = JSON.parse(pm.environment.get("anomalies_snapshot")).items;',
                    "  const s = by.shap.payload;",
                    '  pm.expect(s.status).to.eql("available");',
                    "  pm.expect(s.anomaly_count).to.eql(anomalies.length);",
                    "  const want = Object.fromEntries(anomalies.map(a => [a.period, a]));",
                    "  for (const a of s.anomalies) {",
                    "    pm.expect(a.score).to.eql(want[a.period].score);",
                    "    pm.expect(a.drivers.map(x => [x.feature, x.attribution]))"
                    ".to.eql(want[a.period].top_drivers.map(x => [x.feature, x.value]));",
                    "  }",
                    "});",
                    'pm.test("SHAP caveats state it is not causal", () => pm.expect(by.shap.caveats'
                    '.join(" ")).to.include("not causal"));',
                ])),
        request("Explanations without ML", "GET",
                "/api/v1/analyses/{{plain_analysis_id}}/explanations", tests="\n".join([
                    status(200),
                    'pm.test("SHAP unavailable with the reason", () => {',
                    "  const shap = pm.response.json().layers[1];",
                    '  pm.expect(shap.payload.status).to.eql("unavailable");',
                    '  pm.expect(shap.payload.reason).to.include("include_ml=false");',
                    "});",
                ])),
        request("Explanations of a cancelled analysis", "GET",
                "/api/v1/analyses/{{abort_text_analysis_id}}/explanations",
                tests=fails(409, "RUN_STATE_INVALID") + "\n"
                'pm.test("reports the cancelled status", () => pm.expect(pm.response.json()'
                '.error.details.status).to.eql("cancelled"));'),
        request("Explanations as intruder", "GET", "/api/v1/analyses/{{analysis_id}}/explanations",
                auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
        request("Explanations without token", "GET",
                "/api/v1/analyses/{{analysis_id}}/explanations", auth=None,
                tests=fails(401, "UNAUTHORIZED")),
        request("Explanations malformed id", "GET", "/api/v1/analyses/not-a-uuid/explanations",
                tests=fails(404, "NOT_FOUND")),
        *intelligence(),
    ])


def intelligence() -> list[dict[str, Any]]:
    """Specialist findings, the grounded explanation and the what-if endpoints."""
    base = "/api/v1/analyses/{{analysis_id}}"
    return [
        request("Specialist findings", "GET", base + "/findings", tests="\n".join([
            status(200), has_keys("items"),
            'pm.test("one finding per specialist, in order", () => pm.expect('
            'pm.response.json().items.map(i => i.agent))'
            '.to.eql(["financial", "market", "operational", "macro"]));',
        ])),
        request("Grounded explanation", "POST", base + "/ai-explanation", tests="\n".join([
            status(200), has_keys("source", "facts", "sections", "disclaimer"),
            'pm.test("AI text or the labelled fallback", () => pm.expect(["ai", "deterministic"])'
            ".to.include(pm.response.json().source));",
        ])),
        request("What-if options", "GET", base + "/counterfactuals",
                tests="\n".join([status(200), has_keys("levers", "baseline_breaches")])),
        request("What-if comparison", "POST", base + "/counterfactuals",
                body={"changes": {"opex_change_pct": -6}}, tests="\n".join([
                    status(200), has_keys("indicators", "warnings", "label"),
                ])),
        request("What-if outside the range", "POST", base + "/counterfactuals",
                body={"changes": {"opex_change_pct": -50}},
                tests=fails(422, "VALIDATION_ERROR")),
        request("Minimum intervention", "POST", base + "/minimum-intervention",
                body={"goal": {"type": "target", "metric": "final_cash", "value": 1e15}},
                tests="\n".join([
                    status(200), has_keys("status", "explanation", "method_note"),
                    'pm.test("an unreachable goal is not feasible", () => pm.expect('
                    'pm.response.json().status).to.eql("not_feasible"));',
                ])),
        request("Findings as intruder", "GET", base + "/findings", auth=AUTH_INTRUDER,
                tests=fails(404, "NOT_FOUND")),
    ]


def audit() -> dict[str, Any]:
    return folder("12 Audit", "Audit trail of the actions above.", [
        request("Audit for the stress test", "GET",
                "/api/v1/audit?object_type=stress_test&object_id={{stress_test_id}}",
                tests="\n".join([
                    status(200), has_keys("total", "items"),
                    'pm.test("one stress_test.create entry", () => {',
                    "  const items = pm.response.json().items;",
                    "  pm.expect(items).to.have.lengthOf(1);",
                    '  pm.expect(items[0].action).to.eql("stress_test.create");',
                    "});",
                ])),
        request("Audit (latest entries)", "GET", "/api/v1/audit?limit=20&offset=0",
                tests="\n".join([status(200),
                                 'pm.test("entries are listed", () => pm.expect(pm.response.json()'
                                 ".items.length).to.be.above(0));"])),
    ])


def cleanup() -> dict[str, Any]:
    return folder("13 Cleanup", "Deletes what the run created (test database only).", [
        request("Delete superseded policy version", "DELETE",
                "/api/v1/breach-policies/{{breach_policy_id}}", tests=fails(409, "RUN_STATE_INVALID")),
        request("Delete breach policy", "DELETE", "/api/v1/breach-policies/{{breach_policy_v2_id}}",
                tests=status(204)),
        request("Deleted policy is gone", "GET", "/api/v1/breach-policies/{{breach_policy_v2_id}}",
                tests=fails(404, "NOT_FOUND")),
        request("Stress result survives policy deletion", "GET",
                "/api/v1/stress-tests/{{stress_test_id}}", tests="\n".join([
                    status(200),
                    'pm.test("unchanged", () => pm.expect(pm.response.json())'
                    '.to.eql(JSON.parse(pm.environment.get("stress_snapshot"))));',
                ])),
        request("Delete company as intruder", "DELETE", "/api/v1/companies/{{company_id}}",
                auth=AUTH_INTRUDER, tests=fails(404, "NOT_FOUND")),
        request("Delete company", "DELETE", "/api/v1/companies/{{company_id}}", tests=status(204)),
        request("Deleted company is gone", "GET", "/api/v1/companies/{{company_id}}",
                tests=fails(404, "NOT_FOUND")),
        request("Its analyses are gone", "GET", "/api/v1/analyses/{{analysis_id}}",
                tests=fails(404, "NOT_FOUND")),
        request("Its stress tests are gone", "GET", "/api/v1/stress-tests/{{stress_test_id}}",
                tests=fails(404, "NOT_FOUND")),
        request("Delete manual company", "DELETE", "/api/v1/companies/{{manual_company_id}}",
                tests=status(204)),
    ])


def build_collection() -> dict[str, Any]:
    return {
        "info": {
            "name": "AI Business Risk M8 API",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
            "description": (
                "End-to-end tests of every implemented /api/v1 operation (M8 P1 step 8). Run "
                "top to bottom against an ISOLATED test server (scripts/run_postman.ps1): it "
                "registers throw-away users, creates its own data and deletes it at the end. "
                "The AI-scenario requests need the TEST-ONLY fake LLM provider "
                "(scripts/fake_llm_server.py). See docs/postman/README.md."
            ),
        },
        "item": [
            setup(), auth_negatives(), companies(), weights(), analyses(), paused_and_resume(),
            results(), policies(), scenarios(), stress(), trace(), progress(), explanations(), audit(),
            cleanup(),
        ],
    }


def build_environment() -> dict[str, Any]:
    values = [
        {"key": "base_url", "value": "http://127.0.0.1:8000", "type": "default", "enabled": True},
        {"key": "poll_interval_ms", "value": "500", "type": "default", "enabled": True},
        {"key": "poll_max_attempts", "value": "120", "type": "default", "enabled": True},
    ]
    values += [
        {"key": key, "value": "", "type": "secret" if "token" in key or "password" in key
         else "default", "enabled": True}
        for key in [*ENV_KEYS, "intruder_password", "stress_snapshot"]
    ]
    return {"name": "AI Business Risk M8 (local test)", "values": values,
            "_postman_variable_scope": "environment"}


def write(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    collection = build_collection()
    write(COLLECTION, collection)
    write(ENVIRONMENT, build_environment())
    requests = sum(len(f["item"]) for f in collection["item"])
    print(f"wrote {COLLECTION.relative_to(ROOT)} ({len(collection['item'])} folders, "
          f"{requests} requests) and {ENVIRONMENT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
