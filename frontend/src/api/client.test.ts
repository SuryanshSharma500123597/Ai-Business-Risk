import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, describeError, getToken, request, setToken, setUnauthorizedHandler } from "./client";
import { envelope, mockApi } from "../test/utils";

afterEach(() => {
  setToken(null);
  setUnauthorizedHandler(null);
  vi.unstubAllGlobals();
});

describe("request", () => {
  it("sends the bearer token and a JSON body", async () => {
    const { calls } = mockApi({ "POST /api/v1/companies": { status: 201, body: { id: "c1" } } });
    setToken("tok123");
    const result = await request<{ id: string }>("/companies", { method: "POST", body: { name: "x" } });
    expect(result.id).toBe("c1");
    const headers = calls[0]?.init?.headers as Record<string, string>;
    expect(headers["Authorization"]).toBe("Bearer tok123");
    expect(headers["Content-Type"]).toBe("application/json");
    expect(calls[0]?.init?.body).toBe(JSON.stringify({ name: "x" }));
  });

  it("sends no token for anonymous requests", async () => {
    const { calls } = mockApi({ "POST /api/v1/auth/login": { body: {} } });
    setToken("tok123");
    await request("/auth/login", { method: "POST", body: {}, anonymous: true });
    expect((calls[0]?.init?.headers as Record<string, string>)["Authorization"]).toBeUndefined();
  });

  it("turns the backend error envelope into an ApiError", async () => {
    mockApi({ "GET /api/v1/analyses/x": { status: 404, body: envelope("NOT_FOUND", "analysis not found") } });
    await expect(request("/analyses/x")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      code: "NOT_FOUND",
      message: "analysis not found",
    });
  });

  it("calls the unauthorized handler on a 401, but not for anonymous requests", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    mockApi({
      "GET /api/v1/companies": { status: 401, body: envelope("UNAUTHORIZED", "expired") },
      "POST /api/v1/auth/login": { status: 401, body: envelope("UNAUTHORIZED", "bad credentials") },
    });
    await expect(request("/companies")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
    await expect(request("/auth/login", { method: "POST", body: {}, anonymous: true })).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("reports an unreachable backend", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("failed")));
    await expect(request("/health")).rejects.toMatchObject({ code: "NETWORK_ERROR", status: 0 });
  });

  it("returns undefined for 204 and tolerates non-JSON error bodies", async () => {
    mockApi({ "DELETE /api/v1/companies/c1": { status: 204 } });
    await expect(request("/companies/c1", { method: "DELETE" })).resolves.toBeUndefined();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>bad gateway</html>", { status: 502 })));
    await expect(request("/health")).rejects.toMatchObject({ status: 502, code: "HTTP_502" });
  });

  it("builds the query string and skips undefined values", async () => {
    const { fetchMock } = mockApi({ "GET /api/v1/audit": { body: { total: 0, items: [] } } });
    await request("/audit", { query: { limit: 25, offset: 0, object_type: undefined } });
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe("/api/v1/audit?limit=25&offset=0");
  });
});

describe("token storage", () => {
  it("round-trips through sessionStorage and clears", () => {
    setToken("abc");
    expect(getToken()).toBe("abc");
    expect(window.sessionStorage.getItem("abr.token")).toBe("abc");
    setToken(null);
    expect(getToken()).toBeNull();
  });
});

describe("describeError", () => {
  it("lists the first field problems of a validation error", () => {
    const error = new ApiError(422, "VALIDATION_ERROR", "request validation failed", {
      errors: [{ loc: ["body", "name"], msg: "Field required" }],
    });
    expect(describeError(error)).toBe("request validation failed (name: Field required)");
  });

  it("includes the retry hint of a rate limit", () => {
    const error = new ApiError(429, "RATE_LIMITED", "Too many attempts.", { retry_after_seconds: 30 });
    expect(describeError(error)).toBe("Too many attempts. Try again in 30s.");
  });

  it("handles plain errors and unknown values", () => {
    expect(describeError(new Error("boom"))).toBe("boom");
    expect(describeError(42)).toBe("Something went wrong.");
  });
});
