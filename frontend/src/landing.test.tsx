import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LandingPage } from "./pages/LandingPage";
import { dimensions, composite, severity } from "./pages/landing/content";
import { renderWithProviders } from "./test/utils";

afterEach(() => vi.unstubAllGlobals());
const row = (name: RegExp) => within(screen.getByRole("row", { name })).getAllByRole("cell");

describe("landing page", () => {
  it("has one main heading and leads to sign-in", () => {
    renderWithProviders(<LandingPage />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    // Once at the top of the page and once at the end.
    const open = screen.getAllByRole("link", { name: "Open the platform" });
    expect(open).toHaveLength(2);
    open.forEach((link) => expect(link).toHaveAttribute("href", "/login"));
    expect(screen.getByText(/not investment or financial advice/)).toBeInTheDocument();
  });

  it("shows the engine's figures for the chosen shock", async () => {
    renderWithProviders(<LandingPage />);
    await userEvent.click(screen.getByRole("radio", { name: /Demand collapse/ }));
    expect(row(/EBITDA/)[1]).toHaveTextContent("−₹12.6m");
    expect(row(/Cash runway/)[1]).toHaveTextContent("4 of 12 months");
    expect(row(/Cash runway/)[1]).toHaveClass("worse");
  });

  it("does not blame a shock for a limit that was already broken", async () => {
    renderWithProviders(<LandingPage />);
    await userEvent.click(screen.getByRole("radio", { name: /Rate shock/ }));
    const [before, after] = row(/Debt service cover/);
    expect(before).toHaveTextContent("3 of 12 months");
    expect(after).toHaveTextContent("3 of 12 months");
    expect(after).not.toHaveClass("worse");
  });

  it("opens the Product menu from the keyboard and returns focus on Escape", async () => {
    renderWithProviders(<LandingPage />);
    const trigger = within(screen.getByRole("navigation", { name: "Main" })).getByRole("button", { name: "Product" });
    trigger.focus();
    await userEvent.keyboard("{Enter}");
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    await userEvent.keyboard("{Escape}");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveFocus();
  });

  it("keeps the published scores consistent", () => {
    const mean = dimensions.reduce((sum, d) => sum + d.score, 0) / dimensions.length;
    expect(mean).toBeCloseTo(composite, 1);
    expect(severity(composite)).toBe("Moderate");
    expect(dimensions.flatMap((d) => [...d.metrics, ...d.pending])).toHaveLength(40);
    expect(dimensions.flatMap((d) => d.pending)).toHaveLength(8);
  });
});
