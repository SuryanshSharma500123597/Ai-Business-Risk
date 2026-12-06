import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "./client";
import type {
  AiExplanation,
  AnalysisAccepted,
  AnalysisCreateInput,
  AnalysisStatus,
  Anomalies,
  AuditEntry,
  BankruptcyModels,
  CompanyCreateInput,
  CompanyDetail,
  CompanySummary,
  CompanyUpdateInput,
  Counterfactual,
  CounterfactualInput,
  CounterfactualOptions,
  Explanations,
  FinancialsAdded,
  FinancialsInput,
  Findings,
  Health,
  Intervention,
  InterventionInput,
  Mitigation,
  Page,
  Preset,
  Report,
  Risks,
  ScenarioCancelled,
  ScenarioCreated,
  ScenarioHistoryItem,
  ScenarioValidated,
  StressTest,
  StressTestSummary,
  TokenResponse,
  Trace,
  User,
} from "./types";

/** Statuses in which a run is still moving: the UI polls until it leaves them. */
const ACTIVE_STATUSES = new Set(["pending", "running"]);
export const POLL_INTERVAL_MS = 2000;

export function isActive(status: string | undefined): boolean {
  return status !== undefined && ACTIVE_STATUSES.has(status);
}

/** Statuses for which result endpoints (risks, explanations, ...) hold data. */
export function hasResults(status: string | undefined): boolean {
  return status === "completed" || status === "needs_review";
}

// --- auth --------------------------------------------------------------------------------

export function login(email: string, password: string): Promise<TokenResponse> {
  return request<TokenResponse>("/auth/login", { method: "POST", body: { email, password }, anonymous: true });
}

export function register(email: string, password: string): Promise<TokenResponse> {
  return request<TokenResponse>("/auth/register", {
    method: "POST",
    body: { email, password },
    anonymous: true,
  });
}

export function fetchMe(): Promise<User> {
  return request<User>("/auth/me");
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => request<Health>("/health", { anonymous: true }),
    staleTime: 30_000,
    retry: false,
  });
}

// --- companies ---------------------------------------------------------------------------

export function useCompanies() {
  return useQuery({
    queryKey: ["companies"],
    queryFn: () => request<Page<CompanySummary>>("/companies", { query: { limit: 200 } }),
  });
}

export function useCompany(companyId: string | undefined) {
  return useQuery({
    queryKey: ["company", companyId],
    queryFn: () => request<CompanyDetail>(`/companies/${companyId}`),
    enabled: Boolean(companyId),
  });
}

export function useCreateCompany() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: CompanyCreateInput) =>
      request<CompanyDetail>("/companies", { method: "POST", body: input }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["companies"] }),
  });
}

export function useAddFinancials(companyId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: FinancialsInput) =>
      request<FinancialsAdded>(`/companies/${companyId}/financials`, { method: "POST", body: input }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["company", companyId] }),
  });
}

export interface ExtractedFigures {
  file_type: string;
  months: string[];
  values: Record<string, Record<string, number>>;
  matched: { label: string; field: string }[];
  unmapped: string[];
  warnings: string[];
}

/** Reads a CSV/XLSX on the server and returns proposed figures; nothing is stored. */
export function useExtractDocument(companyId: string) {
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return request<ExtractedFigures>(`/companies/${companyId}/documents/extract`, { method: "POST", body: form });
    },
  });
}

/** Same as above, before a company exists. */
export function useExtractDocumentStandalone() {
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return request<ExtractedFigures>("/documents/extract", { method: "POST", body: form });
    },
  });
}

export function useUpdateCompany(companyId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: CompanyUpdateInput) =>
      request<CompanyDetail>(`/companies/${companyId}`, { method: "PUT", body: input }),
    onSuccess: (company) => {
      client.setQueryData(["company", companyId], company);
      void client.invalidateQueries({ queryKey: ["companies"] });
    },
  });
}

export function useDeleteCompany() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (companyId: string) => request<void>(`/companies/${companyId}`, { method: "DELETE" }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["companies"] });
      void client.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });
}

// --- analyses ----------------------------------------------------------------------------

export function useCompanyAnalyses(companyId: string | undefined) {
  return useQuery({
    queryKey: ["analyses", companyId],
    queryFn: () => request<Page<AnalysisStatus>>(`/companies/${companyId}/analyses`, { query: { limit: 50 } }),
    enabled: Boolean(companyId),
    refetchInterval: (query) =>
      query.state.data?.items.some((a) => isActive(a.status)) ? POLL_INTERVAL_MS : false,
  });
}

/** Analyses of every company (the API has no cross-company list: one request per company). */
export function useAllAnalyses(companies: CompanySummary[] | undefined) {
  const ids = (companies ?? []).map((c) => c.id);
  return useQuery({
    queryKey: ["dashboard", "analyses", ids],
    queryFn: async () => {
      const pages = await Promise.all(
        ids.map((id) =>
          request<Page<AnalysisStatus>>(`/companies/${id}/analyses`, { query: { limit: 50 } }),
        ),
      );
      return pages.flatMap((p) => p.items);
    },
    enabled: companies !== undefined,
    refetchInterval: (query) =>
      query.state.data?.some((a) => isActive(a.status)) ? POLL_INTERVAL_MS : false,
  });
}

export function useStartAnalysis(companyId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: AnalysisCreateInput) =>
      request<AnalysisAccepted>(`/companies/${companyId}/analyses`, { method: "POST", body: input }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["analyses", companyId] });
      void client.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });
}

/** The analysis status, polled every 2 s while the run is pending or running. */
export function useAnalysis(analysisId: string | undefined) {
  return useQuery({
    queryKey: ["analysis", analysisId],
    queryFn: () => request<AnalysisStatus>(`/analyses/${analysisId}`),
    enabled: Boolean(analysisId),
    refetchInterval: (query) => (isActive(query.state.data?.status) ? POLL_INTERVAL_MS : false),
  });
}

export function useCancelAnalysis(analysisId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => request<AnalysisStatus>(`/analyses/${analysisId}/cancel`, { method: "POST" }),
    onSuccess: (data) => {
      client.setQueryData(["analysis", analysisId], data);
      void client.invalidateQueries({ queryKey: ["analyses"] });
      void client.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });
}

function resultQuery<T>(name: string, analysisId: string | undefined, enabled: boolean) {
  return {
    queryKey: [name, analysisId],
    queryFn: () => request<T>(`/analyses/${analysisId}/${name}`),
    enabled: Boolean(analysisId) && enabled,
    retry: false,
  };
}

export const useRisks = (id: string | undefined, enabled: boolean) =>
  useQuery(resultQuery<Risks>("risks", id, enabled));
export const useExplanations = (id: string | undefined, enabled: boolean) =>
  useQuery(resultQuery<Explanations>("explanations", id, enabled));
export const useAnomalies = (id: string | undefined, enabled: boolean) =>
  useQuery(resultQuery<Anomalies>("anomalies", id, enabled));
export const useBankruptcyModels = (id: string | undefined) =>
  useQuery(resultQuery<BankruptcyModels>("bankruptcy-models", id, true));
export const useMitigations = (id: string | undefined, enabled: boolean) =>
  useQuery(resultQuery<{ items: Mitigation[] }>("mitigations", id, enabled));
/** 404 is normal here: only scenario runs produce a report. */
export const useReport = (id: string | undefined, enabled: boolean) =>
  useQuery(resultQuery<Report>("report", id, enabled));

export function useTrace(analysisId: string | undefined, enabled: boolean) {
  return useQuery({
    ...resultQuery<Trace>("trace", analysisId, enabled),
  });
}

// --- scenarios ---------------------------------------------------------------------------

export function usePresets() {
  return useQuery({
    queryKey: ["presets"],
    queryFn: () => request<Preset[]>("/scenarios/presets"),
    staleTime: Infinity,
  });
}

/** Every stored scenario of the analysis, newest first (the server keeps the history). */
export function useScenarioHistory(analysisId: string | undefined) {
  return useQuery({
    queryKey: ["scenarios", analysisId],
    queryFn: () => request<Page<ScenarioHistoryItem>>(`/analyses/${analysisId}/scenarios`, { query: { limit: 200 } }),
    enabled: Boolean(analysisId),
  });
}

export function useCreateScenario(analysisId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { mode: "text"; text: string } | { mode: "params"; params: Record<string, unknown> }) =>
      request<ScenarioCreated>(`/analyses/${analysisId}/scenarios`, { method: "POST", body }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["scenarios", analysisId] }),
  });
}

export function useConfirmScenario() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (scenarioId: string) =>
      request<ScenarioValidated>(`/scenarios/${scenarioId}/confirm`, { method: "POST" }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["analysis"] });
      void client.invalidateQueries({ queryKey: ["scenarios"] });
    },
  });
}

export function useCancelScenario() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (scenarioId: string) =>
      request<ScenarioCancelled>(`/scenarios/${scenarioId}/cancel`, { method: "POST" }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["analysis"] });
      void client.invalidateQueries({ queryKey: ["scenarios"] });
    },
  });
}

// --- stress tests ------------------------------------------------------------------------

/** Every stored stress test of the analysis (summaries, newest first). */
export function useStressHistory(analysisId: string | undefined) {
  return useQuery({
    queryKey: ["stress-tests", analysisId],
    queryFn: () => request<Page<StressTestSummary>>(`/analyses/${analysisId}/stress-tests`, { query: { limit: 200 } }),
    enabled: Boolean(analysisId),
  });
}

export function useRunStressTest(analysisId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (scenarioId: string) =>
      request<StressTest>(`/analyses/${analysisId}/stress-tests`, {
        method: "POST",
        body: { scenario_id: scenarioId },
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["stress-tests", analysisId] }),
  });
}

export function useStressTest(stressTestId: string | undefined) {
  return useQuery({
    queryKey: ["stress-test", stressTestId],
    queryFn: () => request<StressTest>(`/stress-tests/${stressTestId}`),
    enabled: Boolean(stressTestId),
    retry: false,
    staleTime: Infinity,
  });
}

// --- audit -------------------------------------------------------------------------------

export function useAudit(filters: { object_type?: string; limit: number; offset: number }) {
  return useQuery({
    queryKey: ["audit", filters],
    queryFn: () =>
      request<Page<AuditEntry>>("/audit", {
        query: {
          object_type: filters.object_type || undefined,
          limit: filters.limit,
          offset: filters.offset,
        },
      }),
  });
}

// --- specialist findings, grounded explanation, what-if ------------------------------------

export function useFindings(analysisId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["findings", analysisId],
    queryFn: () => request<Findings>(`/analyses/${analysisId}/findings`),
    enabled,
    retry: false,
  });
}

/** Runs only when the user asks: it may call the configured LLM. Nothing is stored. */
export function useAiExplanation(analysisId: string) {
  return useMutation({
    mutationFn: () => request<AiExplanation>(`/analyses/${analysisId}/ai-explanation`, { method: "POST" }),
  });
}

export function useCounterfactualOptions(analysisId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["counterfactual-options", analysisId],
    queryFn: () => request<CounterfactualOptions>(`/analyses/${analysisId}/counterfactuals`),
    enabled,
    retry: false,
  });
}

export function useCounterfactual(analysisId: string) {
  return useMutation({
    mutationFn: (input: CounterfactualInput) =>
      request<Counterfactual>(`/analyses/${analysisId}/counterfactuals`, { method: "POST", body: input }),
  });
}

export function useMinimumIntervention(analysisId: string) {
  return useMutation({
    mutationFn: (input: InterventionInput) =>
      request<Intervention>(`/analyses/${analysisId}/minimum-intervention`, { method: "POST", body: input }),
  });
}
