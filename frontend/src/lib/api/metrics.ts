import { api, unwrap } from "./client";
import type { components } from "./schema";

export type MetricsSummary = components["schemas"]["MetricsSummaryResponse"];
export type LLMUsageSummary = components["schemas"]["LLMUsageSummaryResponse"];

export const metricsApi = {
  summary: (params?: {
    since?: string;
    until?: string;
    platform?: components["schemas"]["SocialPlatform"];
  }) => unwrap(api.GET("/metrics/summary", { params: { query: params } })),

  llmUsageSummary: (params?: { since?: string; until?: string }) =>
    unwrap(api.GET("/llm-usage/summary", { params: { query: params } })),
};
