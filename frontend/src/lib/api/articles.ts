import { api, unwrap } from "./client";
import type { components } from "./schema";

export type Article = components["schemas"]["ArticleResponse"];
export type ArticleList = components["schemas"]["ArticleListResponse"];
export type ArticleUpdate = components["schemas"]["ArticleUpdate"];
export type SocialPost = components["schemas"]["SocialPostResponse"];

export const articlesApi = {
  list: (params?: {
    status?: Article["status"];
    limit?: number;
    offset?: number;
  }) => unwrap(api.GET("/articles", { params: { query: params } })),

  get: (articleId: string) =>
    unwrap(
      api.GET("/articles/{article_id}", {
        params: { path: { article_id: articleId } },
      }),
    ),

  update: (articleId: string, body: ArticleUpdate) =>
    unwrap(
      api.PATCH("/articles/{article_id}", {
        params: { path: { article_id: articleId } },
        body,
      }),
    ),

  socialPosts: (articleId: string) =>
    unwrap(
      api.GET("/articles/{article_id}/social-posts", {
        params: { path: { article_id: articleId } },
      }),
    ),

  review: (articleId: string, body: components["schemas"]["ReviewCreate"]) =>
    unwrap(
      api.POST("/articles/{article_id}/review", {
        params: { path: { article_id: articleId } },
        body,
      }),
    ),
};
