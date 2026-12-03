// Types mirror the backend Pydantic schemas (backend/app/schemas/*, backend/app/api/*).
// Fields the backend types as free-form dicts stay loosely typed here and are read defensively.

export interface User {
  id: string;
  email: string;
  role: string;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface Health {
  status: string;
  db: boolean;
  llm: string;
  version: string;
}

// --- companies ---------------------------------------------------------------------------

export const SECTORS = ["manufacturing", "retail", "services_saas"] as const;
export const SIZES = ["small", "medium", "large"] as const;
export const HEALTH_STATES = ["healthy", "stable", "stressed"] as const;
export const CONCENTRATIONS = ["dispersed", "moderate", "concentrated"] as const;
export const CURRENCIES = ["INR", "USD", "EUR"] as const;
export const FREQUENCIES = ["monthly", "annual"] as const;

export interface GeneratorConfigInput {
  size: (typeof SIZES)[number];
  health: (typeof HEALTH_STATES)[number];
  periods: number;
  frequency: (typeof FREQUENCIES)[number];
  growth_drift_monthly_pct: number;
  concentration: (typeof CONCENTRATIONS)[number];
  seed: number;
}

export interface CompanyCreateInput {
  name: string;
  sector: string;
  currency: string;
  description?: string;
  data_origin: "synthetic";
  generator_config: GeneratorConfigInput;
}

export interface CompanySummary {
  id: string;
  name: string;
  sector: string;
  currency: string;
  data_origin: string;
  created_at: string;
}

export interface Page<T> {
  total: number;
  items: T[];
}

export interface CoverageReport {
  required_pct: number;
  optional_pct: number;
  missing_required: string[];
  warnings: string[];
}

export interface PeriodSummary {
  period_start: string;
  period_end: string;
  fiscal_year: number | null;
  quarter: number | null;
  frequency: string;
  source: string;
}

export interface CompanyDetail extends CompanySummary {
  description: string | null;
  generator_config: Record<string, unknown> | null;
  updated_at: string;
  period_count: number;
  periods: PeriodSummary[];
  coverage_report: CoverageReport | null;
}

// --- analyses ----------------------------------------------------------------------------

export type ScenarioSpec =
  | { mode: "none" }
  | { mode: "text"; text: string }
  | { mode: "params"; params: Record<string, unknown> }
  | { mode: "preset"; preset_id: string };

export interface AnalysisCreateInput {
  include_ml: boolean;
  seed?: number;
  scenario: ScenarioSpec;
}

export interface AnalysisAccepted {
  analysis_id: string;
  status: string;
  scenario_confirmation_required: boolean;
}

export type AnalysisState =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "needs_review"
  | "cancelled";

export interface ApiErrorBody {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface AnalysisStatus {
  id: string;
  company_id: string;
  status: AnalysisState | string;
  composite_score: number | null;
  severity: string | null;
  engine_version: string | null;
  registry_version: string | null;
  graph_version: string | null;
  started_at: string | null;
  finished_at: string | null;
  error: Record<string, unknown> | null;
  pending_scenario_id: string | null;
}

export interface MetricScore {
  formula_id: string;
  value: number | null;
  score: number;
  band_source: string | null;
  contribution: number | null;
}

export interface Dimension {
  score: number;
  severity: string;
  metrics: MetricScore[];
}

export interface WeightSensitivity {
  dimension: string;
  minus20: number | null;
  plus20: number | null;
}

export interface RankStability {
  method: string;
  perturbation: string;
  scenarios_evaluated: number;
  scenarios_excluded: number;
  spearman_mean: number | null;
  spearman_min: number | null;
  top_driver_consistency: number | null;
  severity_band_consistency: number | null;
  top_drivers_baseline: string[] | null;
  caveats: string[];
}

export interface Risks {
  detail_available: boolean;
  dimensions: Record<string, Dimension>;
  composite: {
    score: number;
    severity: string;
    weights_used: Record<string, number>;
    weights_version: string;
    contributions: Record<string, number>;
    sensitivity: {
      per_weight: WeightSensitivity[];
      score_range: number | null;
      rank_stability: RankStability | null;
    };
  };
  factors: {
    dimension: string;
    factor: string;
    formula_id: string | null;
    value: number | null;
    score: number | null;
    severity: string | null;
    explanation: string | null;
  }[];
}

export interface Anomalies {
  enabled: boolean;
  items: {
    period: string;
    score: number;
    top_drivers: Record<string, unknown>[];
    explainer?: "shap_permutation" | "permutation_importance" | null;
    explainer_version?: string | null;
  }[];
  status?: "not_requested" | "completed" | "skipped" | "failed";
  reason?: string | null;
  run?: (Record<string, unknown> & { unscored_periods?: { period: string }[] }) | null;
}

export interface Mitigation {
  id: string;
  risk_addressed: string;
  library_id: string;
  action: string;
  expected_effect: string;
  assumptions: string[];
  trade_offs: string[];
  confidence: number;
  verified_numbers: boolean;
}

export interface Report {
  status: string;
  summary: string;
  sections: { title: string; body_md: string; figures_ref?: string[] }[];
  disclaimers: string[];
  result_pack_ref: string | null;
  verification: { passed: boolean; mismatches: string[]; attempts: number } | null;
  stress: Record<string, unknown> | null;
}

export interface ExplanationLayer {
  layer: "deterministic" | "shap" | "counterfactual" | "narrative";
  payload: Record<string, unknown> & { status?: string; reason?: string };
  caveats: string[];
}

export interface Explanations {
  layers: ExplanationLayer[];
}

export interface TraceStep {
  seq: number;
  node: string;
  agent: string | null;
  status: string;
  /** Free-form: the backend returns a string or a small JSON object. */
  input_summary: unknown;
  output_summary: unknown;
  tool_calls: unknown[];
  latency_ms: number | null;
  error: unknown;
}

export interface Trace {
  run: {
    id: string;
    graph_version: string | null;
    status: string;
    started_at: string | null;
    ended_at: string | null;
  };
  steps: TraceStep[];
  llm_calls: {
    seq: number;
    provider: string | null;
    model: string | null;
    purpose: string | null;
    status: string;
    tokens_in: number | null;
    tokens_out: number | null;
    latency_ms: number | null;
  }[];
  guardrail_events: {
    seq: number;
    rule: string;
    severity: string;
    action: string;
    detail: unknown;
  }[];
  usage: Record<string, number | boolean>;
}

// --- scenarios ---------------------------------------------------------------------------

export interface Preset {
  preset_id: string;
  name: string;
  params: Record<string, number>;
  description: string;
}

/** Scenario parameters accepted by the engine (backend/simulation/scenarios.py). */
export interface ScenarioParamsInput {
  name: string;
  horizon_months: number;
  ramp_months: number;
  revenue_change_pct: number;
  cogs_change_pct: number;
  opex_change_pct: number;
  interest_rate_change_pp: number;
  fx_change_pct: number;
  commodity_price_change_pct: number;
  supplier_disruption_pct: number;
  capex_change_pct: number;
  ar_days_change: number;
  one_off_cost: number;
}

export interface ScenarioValidated {
  scenario_id: string;
  validated_params: Record<string, unknown>;
  clamped: string[];
}

export interface ScenarioTranslated {
  scenario_id: string;
  translated_params: Record<string, unknown>;
  mapping_notes: string[];
  status: "awaiting_confirmation";
}

export type ScenarioCreated = ScenarioValidated | ScenarioTranslated;

export interface ScenarioCancelled {
  scenario_id: string;
  status: "cancelled";
}

/** One stored scenario of an analysis (GET /analyses/{id}/scenarios). */
export interface ScenarioHistoryItem {
  id: string;
  name: string | null;
  type: "preset" | "form" | "ai";
  /** "run": sent with the analysis (or created by its confirmation pause); "standalone": added later. */
  origin: "run" | "standalone";
  status: "validated" | "awaiting_confirmation" | "cancelled";
  /** Validated parameters; for awaiting_confirmation, the translated parameters to review. */
  params: Record<string, unknown>;
  clamped: string[];
  mapping_notes: string[];
  source_text: string | null;
  created_at: string;
  updated_at: string;
}

// --- stress tests ------------------------------------------------------------------------

export interface KPIImpact {
  metric: string;
  scope: string;
  baseline: number | null;
  stressed: number | null;
  delta_absolute: number | null;
  delta_pct: number | null;
  delta_pct_reason: string;
  unit: string;
  higher_better: boolean;
}

export interface Breach {
  rule: string;
  metric: string;
  threshold: number | null;
  observed: number | null;
  periods: number[];
  status: string;
  reason: string;
}

export interface WaterfallComponent {
  component: string;
  delta_ebitda: number;
  delta_ni: number | null;
  note: string;
}

export interface TrajectoryPoint {
  period_index: number;
  period_end: string;
  revenue: number;
  gross_profit: number;
  ebitda: number;
  ebit: number;
  net_income: number;
  cash: number;
  debt: number;
  receivables: number;
  inventory: number;
  payables: number;
  dscr: number | null;
  interest_coverage: number | null;
  runway_months: number | null;
  funding_gap: boolean;
}

export interface Simulation {
  trajectory: TrajectoryPoint[];
  kpis: Record<string, unknown>;
}

export interface StressTest {
  id: string;
  analysis_id: string;
  scenario_id: string;
  scenario_name: string;
  horizon_months: number;
  policy: { breach_policy_id: string | null; thresholds: Record<string, number> };
  baseline: Simulation;
  stressed: Simulation;
  kpi_comparison: KPIImpact[];
  breaches: Breach[];
  waterfall: WaterfallComponent[];
  below_bridge: WaterfallComponent[];
  interaction_residual: number;
  dimension_deltas: unknown;
  dimension_deltas_note: Record<string, unknown> | null;
  versions: Record<string, string>;
  notes: Record<string, string>;
  dataset_sha256: string;
  result_hash: string;
  created_at: string;
}

/** One stored stress test without trajectories (GET /analyses/{id}/stress-tests). */
export interface StressTestSummary {
  id: string;
  analysis_id: string;
  scenario_id: string;
  scenario_name: string;
  horizon_months: number;
  breach_policy_id: string | null;
  breached_rules: string[];
  rules_evaluated: number;
  result_hash: string;
  created_at: string;
}

// --- audit -------------------------------------------------------------------------------

export interface AuditEntry {
  id: number;
  ts: string;
  actor: string | null;
  action: string;
  object_type: string | null;
  object_id: string | null;
  payload: Record<string, unknown> | null;
}
