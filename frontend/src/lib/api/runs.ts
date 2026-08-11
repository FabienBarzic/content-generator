import { api, unwrap } from "./client";
import type { components } from "./schema";

export type Run = components["schemas"]["RunResponse"];
export type RunList = components["schemas"]["RunListResponse"];

export const runsApi = {
  list: (params?: { limit?: number; offset?: number }) =>
    unwrap(api.GET("/runs", { params: { query: params } })),

  get: (runId: string) =>
    unwrap(api.GET("/runs/{run_id}", { params: { path: { run_id: runId } } })),

  trigger: () => unwrap(api.POST("/runs/trigger")),
};
