"use client";

import { useQuery } from "@tanstack/react-query";

import { articlesApi } from "@/lib/api/articles";
import type { SocialPlatformValue } from "@/lib/api/credentials";

export interface ReviewQueueItem {
  type: "article" | "social_post";
  articleId: string;
  articleTitle: string;
  socialPostId?: string;
  platform?: SocialPlatformValue;
}

/**
 * Assemble la file de revue depuis deux endpoints (aucune liste globale de
 * posts sociaux n'existe côté API — `05-revue-humaine.md#revue-de-l-article-obligatoire-en-premier`
 * impose de toute façon de traiter l'article avant ses posts) : les
 * articles `draft` (à revoir eux-mêmes) et, pour chaque article déjà
 * `approved`, ses posts sociaux encore `draft` (à revoir à leur tour). Le
 * nombre d'articles simultanément en jeu reste borné par la règle "un seul
 * run actif par utilisateur" (`10-orchestration-jobs.md#principes`).
 */
async function fetchReviewQueue(): Promise<ReviewQueueItem[]> {
  const [draftArticles, approvedArticles] = await Promise.all([
    articlesApi.list({ status: "draft", limit: 50 }),
    articlesApi.list({ status: "approved", limit: 50 }),
  ]);

  const articleItems: ReviewQueueItem[] = draftArticles.items.map(
    (article) => ({
      type: "article",
      articleId: article.id,
      articleTitle: article.title,
    }),
  );

  const postsPerArticle = await Promise.all(
    approvedArticles.items.map((article) =>
      articlesApi.socialPosts(article.id),
    ),
  );
  const postItems: ReviewQueueItem[] = approvedArticles.items.flatMap(
    (article, index) =>
      postsPerArticle[index]
        .filter((post) => post.status === "draft")
        .map((post) => ({
          type: "social_post" as const,
          articleId: article.id,
          articleTitle: article.title,
          socialPostId: post.id,
          platform: post.platform,
        })),
  );

  return [...articleItems, ...postItems];
}

export function useReviewQueue() {
  return useQuery({ queryKey: ["review-queue"], queryFn: fetchReviewQueue });
}
