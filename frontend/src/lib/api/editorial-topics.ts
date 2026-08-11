import { api, unwrap } from "./client";
import type { components } from "./schema";

export type Topic = components["schemas"]["TopicResponse"];
export type TopicCreate = components["schemas"]["TopicCreate"];
export type TopicUpdate = components["schemas"]["TopicUpdate"];
export type TopicStatus = components["schemas"]["TopicStatus"];

export const editorialTopicsApi = {
  list: (params?: { status?: TopicStatus }) =>
    unwrap(api.GET("/editorial-topics", { params: { query: params } })),

  create: (body: TopicCreate) =>
    unwrap(api.POST("/editorial-topics", { body })),

  update: (topicId: string, body: TopicUpdate) =>
    unwrap(
      api.PATCH("/editorial-topics/{topic_id}", {
        params: { path: { topic_id: topicId } },
        body,
      }),
    ),

  remove: (topicId: string) =>
    unwrap(
      api.DELETE("/editorial-topics/{topic_id}", {
        params: { path: { topic_id: topicId } },
      }),
    ),
};
