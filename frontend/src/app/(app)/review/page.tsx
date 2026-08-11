"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useReviewQueue } from "@/hooks/use-review-queue";

/**
 * File de revue : point d'entrée mené depuis le compteur du tableau de bord
 * (`12-frontend-web.md#revue-humaine-parcours`, point 1). Regroupée par
 * article — chaque entrée mène à la séquence complète (article puis ses
 * posts sociaux) via `/review/{articleId}`.
 */
export default function ReviewQueuePage() {
  const queue = useReviewQueue();

  const byArticle = new Map<
    string,
    { articleTitle: string; needsArticleReview: boolean; pendingPosts: number }
  >();
  for (const item of queue.data ?? []) {
    const existing = byArticle.get(item.articleId) ?? {
      articleTitle: item.articleTitle,
      needsArticleReview: false,
      pendingPosts: 0,
    };
    if (item.type === "article") {
      existing.needsArticleReview = true;
    } else {
      existing.pendingPosts += 1;
    }
    byArticle.set(item.articleId, existing);
  }

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold">Revue humaine</h1>

      {queue.isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : byArticle.size === 0 ? (
        <EmptyState
          title="Rien à revoir pour le moment"
          description="Vous serez averti dès qu'un nouveau contenu sera prêt."
        />
      ) : (
        <div className="flex flex-col gap-3">
          {Array.from(byArticle.entries()).map(([articleId, entry]) => (
            <Link key={articleId} href={`/review/${articleId}`}>
              <Card className="hover:bg-muted/50 transition-colors">
                <CardContent className="flex items-center justify-between py-4">
                  <div>
                    <p className="font-medium">{entry.articleTitle}</p>
                    <p className="text-muted-foreground text-sm">
                      {entry.needsArticleReview
                        ? "Article en attente de revue"
                        : `${entry.pendingPosts} post${entry.pendingPosts > 1 ? "s" : ""} social${entry.pendingPosts > 1 ? "aux" : ""} en attente`}
                    </p>
                  </div>
                  <ChevronRight className="text-muted-foreground size-5" />
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
