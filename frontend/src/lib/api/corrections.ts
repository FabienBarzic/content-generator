import { api, unwrap } from "./client";
import type { components } from "./schema";

export type Correction = components["schemas"]["CorrectionResponse"];
export type CorrectionTypeValue = components["schemas"]["CorrectionType"];

export const correctionsApi = {
  list: (params?: { correction_type?: CorrectionTypeValue }) =>
    unwrap(api.GET("/corrections", { params: { query: params } })),
};
