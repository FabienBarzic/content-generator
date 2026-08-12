"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { EmptyState } from "@/components/empty-state";
import { FormError } from "@/components/form-error";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { socialPostsApi } from "@/lib/api/social-posts";
import { ApiError } from "@/lib/api/error";
import { contentStatusMeta, publicationStatusMeta } from "@/lib/status";

const PLATFORM_LABELS: Record<string, string> = {
  linkedin: "LinkedIn",
  twitter: "Twitter/X",
};

/**
 * Statut de publication (`12-frontend-web.md#ecrans-principaux`) — regroupé
 * avec l'historique de métriques de ce post précis
 * (`/social-posts/{id}/metrics`), les deux portant sur la même ressource.
 */
export default function SocialPostDetailPage() {
  const { postId } = useParams<{ postId: string }>();
  const queryClient = useQueryClient();

  const post = useQuery({
    queryKey: ["social-posts", postId],
    queryFn: () => socialPostsApi.get(postId),
  });
  const publication = useQuery({
    queryKey: ["social-posts", postId, "publication"],
    queryFn: () => socialPostsApi.publication(postId),
    retry: false,
  });
  const metrics = useQuery({
    queryKey: ["social-posts", postId, "metrics"],
    queryFn: () => socialPostsApi.metrics(postId),
    enabled: publication.isSuccess,
  });

  const publish = useMutation({
    mutationFn: () => socialPostsApi.publish(postId),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: ["social-posts", postId, "publication"],
      }),
  });

  if (post.isPending) {
    return <Skeleton className="h-72 w-full" />;
  }
  if (!post.data) {
    return <EmptyState title="Post introuvable" />;
  }

  const data = post.data;
  const publicationMissing =
    publication.error instanceof ApiError && publication.error.status === 404;

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">
          Post {PLATFORM_LABELS[data.platform] ?? data.platform}
        </h1>
        <StatusBadge {...contentStatusMeta(data.status)} />
      </div>

      <p className="border-border rounded-md border p-4 text-sm whitespace-pre-wrap">
        {data.content}
      </p>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Statut de publication</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {publication.isPending ? (
            <Skeleton className="h-6 w-32" />
          ) : publicationMissing ? (
            <>
              <p className="text-muted-foreground text-sm">
                Ce post n&apos;a pas encore été publié.
              </p>
              {data.status === "approved" && (
                <div>
                  <Button
                    onClick={() => publish.mutate()}
                    disabled={publish.isPending}
                  >
                    {publish.isPending ? "Déclenchement…" : "Publier"}
                  </Button>
                  <FormError error={publish.error} />
                </div>
              )}
            </>
          ) : publication.data ? (
            <>
              <StatusBadge
                {...publicationStatusMeta(publication.data.status)}
              />
              {publication.data.external_post_id && (
                <p className="text-muted-foreground text-sm">
                  Identifiant externe : {publication.data.external_post_id}
                </p>
              )}
              {publication.data.published_at && (
                <p className="text-muted-foreground text-sm">
                  Publié le{" "}
                  {new Date(publication.data.published_at).toLocaleString(
                    "fr-FR",
                  )}
                </p>
              )}
              {publication.data.error_message && (
                <p className="text-status-danger text-sm">
                  {publication.data.error_message}
                </p>
              )}
            </>
          ) : null}
        </CardContent>
      </Card>

      {metrics.data && metrics.data.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Historique des métriques
            </CardTitle>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Date</TableHead>
                  <TableHead>Impressions</TableHead>
                  <TableHead>Likes</TableHead>
                  <TableHead>Commentaires</TableHead>
                  <TableHead>Partages</TableHead>
                  <TableHead>Clics</TableHead>
                  <TableHead>Taux d&apos;engagement</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {metrics.data.map((metric) => (
                  <TableRow key={metric.id}>
                    <TableCell>
                      {new Date(metric.collected_at).toLocaleDateString(
                        "fr-FR",
                      )}
                    </TableCell>
                    <TableCell>{metric.impressions ?? "—"}</TableCell>
                    <TableCell>{metric.likes ?? "—"}</TableCell>
                    <TableCell>{metric.comments ?? "—"}</TableCell>
                    <TableCell>{metric.shares ?? "—"}</TableCell>
                    <TableCell>{metric.clicks ?? "—"}</TableCell>
                    <TableCell>
                      {metric.engagement_rate
                        ? `${(Number(metric.engagement_rate) * 100).toFixed(1)}%`
                        : "—"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
