import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";

export interface MockReply {
  status?: number;
  body?: unknown;
}
export type MockHandler = MockReply | ((init: RequestInit | undefined) => MockReply);

/** Replace global fetch with a router keyed by "METHOD /path" (query string ignored). */
export function mockApi(routes: Record<string, MockHandler>) {
  const calls: { key: string; init?: RequestInit }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const key = `${init?.method ?? "GET"} ${url.pathname}`;
    calls.push({ key, init });
    const handler = routes[key];
    if (!handler) {
      return new Response(JSON.stringify({ error: { code: "NOT_FOUND", message: `no mock for ${key}`, details: {} } }), {
        status: 404,
      });
    }
    const reply = typeof handler === "function" ? handler(init) : handler;
    const status = reply.status ?? 200;
    return new Response(status === 204 ? null : JSON.stringify(reply.body ?? {}), { status });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, calls };
}

export function envelope(code: string, message: string, details: Record<string, unknown> = {}) {
  return { error: { code, message, details } };
}

export function renderWithProviders(ui: ReactElement, route = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <AuthProvider>{ui}</AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

export const USER = { id: "u1", email: "analyst@example.com", role: "analyst", created_at: "2026-12-01T00:00:00Z" };
