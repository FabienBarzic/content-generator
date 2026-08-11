"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { EmptyState } from "@/components/empty-state";
import { SourcesPanel } from "@/components/review/sources-panel";
import { TechnicalInfoPanel } from "@/components/review/technical-info-panel";
import { StatusBadge } from "@/components/status-badge";
import { Card, CardContent } from "@/components/ui/card";
import { MarkdownContent } from "@/components/ui/markdown-content";
import { Skeleton } from "@/components/ui/skeleton";
import { articlesApi } from "@/lib/api/articles";
import { contentStatusMeta } from "@/lib/status";

const PLATFORM_LABELS: Record<string, string> = {
  linkedin: "LinkedIn",
  twitter: "Twitter/X",
};

/**
 * Détail article : contenu, sources citées, version de prompt, fournisseur
 * LLM utilisé (`12-frontend-web.md#ecrans-principaux`).
 */
export default function ArticleDetailPage() {
  const { articleId } = useParams<{ articleId: string }>();

  const article = useQuery({
    queryKey: ["articles", articleId],
    queryFn: () => articlesApi.get(articleId),
  });
  const posts = useQuery({
    queryKey: ["articles", articleId, "social-posts"],
    queryFn: () => articlesApi.socialPosts(articleId),
  });

  if (article.isPending) {
    return <Skeleton className="h-96 w-full" />;
  }
  if (!article.data) {
    return <EmptyState title="Article introuvable" />;
  }

  const data = article.data;

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">{data.title}</h1>
        <StatusBadge {...contentStatusMeta(data.status)} />
      </div>

      <SourcesPanel sources={data.sources} />

      <MarkdownContent content={data.body_markdown} />

      <TechnicalInfoPanel
        fields={[
          { label: "Fournisseur LLM", value: data.llm_provider_used },
          { label: "Version de prompt", value: data.prompt_version_id },
          {
            label: "Créé le",
            value: new Date(data.created_at).toLocaleString("fr-FR"),
          },
        ]}
      />

      {posts.data && posts.data.length > 0 && (
        <div className="flex flex-col gap-2">
          <h2 className="text-muted-foreground text-sm font-medium">
            Posts sociaux dérivés
          </h2>
          {posts.data.map((post) => (
            <Link key={post.id} href={`/posts/${post.id}`}>
              <Card className="hover:bg-muted/50 transition-colors">
                <CardContent className="flex items-center justify-between py-3">
                  <div className="flex items-center gap-3">
                    <span className="text-sm font-medium">
                      {PLATFORM_LABELS[post.platform] ?? post.platform}
                    </span>
                    <StatusBadge {...contentStatusMeta(post.status)} />
                  </div>
                  <ChevronRight className="text-muted-foreground size-4" />
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
