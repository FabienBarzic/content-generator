import { api, unwrap } from "./client";
import type { components } from "./schema";

export type SocialPostUpdate = components["schemas"]["SocialPostUpdate"];
export type Publication = components["schemas"]["PublicationResponse"];
export type Metric = components["schemas"]["MetricResponse"];

export const socialPostsApi = {
  get: (postId: string) =>
    unwrap(
      api.GET("/social-posts/{social_post_id}", {
        params: { path: { social_post_id: postId } },
      }),
    ),

  update: (postId: string, body: SocialPostUpdate) =>
    unwrap(
      api.PATCH("/social-posts/{social_post_id}", {
        params: { path: { social_post_id: postId } },
        body,
      }),
    ),

  review: (postId: string, body: components["schemas"]["ReviewCreate"]) =>
    unwrap(
      api.POST("/social-posts/{social_post_id}/review", {
        params: { path: { social_post_id: postId } },
        body,
      }),
    ),

  publication: (postId: string) =>
    unwrap(
      api.GET("/social-posts/{social_post_id}/publication", {
        params: { path: { social_post_id: postId } },
      }),
    ),

  metrics: (postId: string) =>
    unwrap(
      api.GET("/social-posts/{social_post_id}/metrics", {
        params: { path: { social_post_id: postId } },
      }),
    ),

  publish: (postId: string) =>
    unwrap(
      api.POST("/social-posts/{social_post_id}/publish", {
        params: { path: { social_post_id: postId } },
      }),
    ),
};
