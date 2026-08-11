"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { EmptyState } from "@/components/empty-state";
import { LinkButton } from "@/components/ui/link-button";
import {
  ReviewPanel,
  type ReviewSubmission,
} from "@/components/review/review-panel";
import {
  ReviewProgress,
  type ReviewStep,
} from "@/components/review/review-progress";
import { SourcesPanel } from "@/components/review/sources-panel";
import { TechnicalInfoPanel } from "@/components/review/technical-info-panel";
import { Skeleton } from "@/components/ui/skeleton";
import { articlesApi } from "@/lib/api/articles";
import { socialPostsApi } from "@/lib/api/social-posts";

const PLATFORM_LABELS: Record<string, string> = {
  linkedin: "LinkedIn",
  twitter: "Twitter/X",
};

export default function ArticleReviewSequencePage() {
  const { articleId } = useParams<{ articleId: string }>();
  const queryClient = useQueryClient();

  const article = useQuery({
    queryKey: ["articles", articleId],
    queryFn: () => articlesApi.get(articleId),
  });
  const posts = useQuery({
    queryKey: ["articles", articleId, "social-posts"],
    queryFn: () => articlesApi.socialPosts(articleId),
    enabled: article.data?.status === "approved",
  });

  async function invalidateAll() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["articles", articleId] }),
      queryClient.invalidateQueries({ queryKey: ["review-queue"] }),
      queryClient.invalidateQueries({ queryKey: ["runs"] }),
    ]);
  }

  const reviewArticle = useMutation({
    mutationFn: (submission: ReviewSubmission) =>
      articlesApi.review(articleId, submission),
    onSuccess: invalidateAll,
  });

  const currentPost = posts.data?.find((post) => post.status === "draft");

  const reviewPost = useMutation({
    mutationFn: (submission: ReviewSubmission) =>
      socialPostsApi.review(currentPost!.id, submission),
    onSuccess: invalidateAll,
  });

  if (article.isPending) {
    return <Skeleton className="h-96 w-full" />;
  }
  if (!article.data) {
    return <EmptyState title="Article introuvable" />;
  }

  const data = article.data;

  if (data.status === "rejected") {
    return (
      <div className="mx-auto flex max-w-2xl flex-col items-center gap-4 py-16 text-center">
        <h1 className="text-xl font-semibold">Article rejeté</h1>
        <p className="text-muted-foreground">
          Cet article a été rejeté. Les posts sociaux dérivés ont
          automatiquement été rejetés à leur tour — aucune action supplémentaire
          n&apos;est nécessaire.
        </p>
        <LinkButton href="/review">Retour à la file de revue</LinkButton>
      </div>
    );
  }

  const steps: ReviewStep[] = [
    {
      label: "Article",
      state: data.status === "draft" ? "current" : "done",
    },
    ...(posts.data ?? []).map((post) => ({
      label: PLATFORM_LABELS[post.platform] ?? post.platform,
      state:
        post.status === "draft"
          ? post.id === currentPost?.id
            ? ("current" as const)
            : ("upcoming" as const)
          : ("done" as const),
    })),
  ];

  if (data.status === "draft") {
    return (
      <div className="mx-auto flex max-w-3xl flex-col gap-6">
        <ReviewProgress steps={steps} />
        <div>
          <h1 className="text-xl font-semibold">{data.title}</h1>
        </div>
        <SourcesPanel sources={data.sources} />
        <ReviewPanel
          variant="markdown"
          content={data.body_markdown}
          isPending={reviewArticle.isPending}
          error={reviewArticle.error}
          onSubmit={(submission) => reviewArticle.mutate(submission)}
        />
        <TechnicalInfoPanel
          fields={[
            { label: "Fournisseur LLM", value: data.llm_provider_used },
            { label: "Version de prompt", value: data.prompt_version_id },
          ]}
        />
      </div>
    );
  }

  // `data.status === "approved"` à ce stade.
  if (posts.isPending) {
    return <Skeleton className="h-72 w-full" />;
  }

  if (!currentPost) {
    return (
      <div className="mx-auto flex max-w-2xl flex-col items-center gap-4 py-16 text-center">
        <h1 className="text-xl font-semibold">Revue terminée</h1>
        <p className="text-muted-foreground">
          L&apos;article et tous ses posts sociaux ont été revus.
        </p>
        <LinkButton href="/">Retour au tableau de bord</LinkButton>
      </div>
    );
  }

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6">
      <ReviewProgress steps={steps} />
      <div>
        <h1 className="text-xl font-semibold">
          Post {PLATFORM_LABELS[currentPost.platform] ?? currentPost.platform}
        </h1>
        <p className="text-muted-foreground text-sm">{data.title}</p>
      </div>
      <ReviewPanel
        variant="plain"
        content={currentPost.content}
        isPending={reviewPost.isPending}
        error={reviewPost.error}
        onSubmit={(submission) => reviewPost.mutate(submission)}
      />
      <TechnicalInfoPanel
        fields={[
          { label: "Version de prompt", value: currentPost.prompt_version_id },
        ]}
      />
    </div>
  );
}
