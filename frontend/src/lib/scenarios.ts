import type { ScenarioHistoryItem } from "../api/types";

export type ScenarioDisplayStatus = "validated" | "confirmed" | "awaiting_confirmation" | "cancelled";

/**
 * The status a person sees. The server stores validated / awaiting_confirmation / cancelled; an
 * AI-translated scenario that is validated has been confirmed by the user.
 */
export function scenarioDisplayStatus(item: Pick<ScenarioHistoryItem, "type" | "status">): ScenarioDisplayStatus {
  if (item.status === "validated" && item.type === "ai") return "confirmed";
  return item.status;
}

/** Whether a stress test can run on it (validated, including confirmed AI scenarios). */
export function canStressTest(item: Pick<ScenarioHistoryItem, "status">): boolean {
  return item.status === "validated";
}

export function scenarioTitle(item: Pick<ScenarioHistoryItem, "name" | "id">): string {
  return item.name?.trim() || `Scenario ${item.id.slice(0, 8)}`;
}

const ORIGIN_LABELS = {
  run: "Created with the analysis",
  standalone: "Added after the analysis",
} as const;

export function originLabel(origin: ScenarioHistoryItem["origin"]): string {
  return ORIGIN_LABELS[origin];
}

const TYPE_LABELS = { preset: "Preset", form: "Form", ai: "AI-translated" } as const;

export function typeLabel(type: ScenarioHistoryItem["type"]): string {
  return TYPE_LABELS[type];
}
