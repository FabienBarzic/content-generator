"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";

import { EmptyState } from "@/components/empty-state";
import { FormError } from "@/components/form-error";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { LinkButton } from "@/components/ui/link-button";
import { Skeleton } from "@/components/ui/skeleton";
import { useReviewQueue } from "@/hooks/use-review-queue";
import { editorialTopicsApi } from "@/lib/api/editorial-topics";
import { metricsApi } from "@/lib/api/metrics";
import { runsApi } from "@/lib/api/runs";
import { runStatusMeta } from "@/lib/status";

export default function DashboardPage() {
  const queryClient = useQueryClient();

  const latestRuns = useQuery({
    queryKey: ["runs", "recent"],
    queryFn: () => runsApi.list({ limit: 5 }),
  });
  const reviewQueue = useReviewQueue();
  const topics = useQuery({
    queryKey: ["editorial-topics", "a_traiter"],
    queryFn: () => editorialTopicsApi.list({ status: "a_traiter" }),
  });
  const metricsSummary = useQuery({
    queryKey: ["metrics-summary", "dashboard"],
    queryFn: () => metricsApi.summary(),
  });
  const llmUsage = useQuery({
    queryKey: ["llm-usage-summary", "dashboard"],
    queryFn: () => metricsApi.llmUsageSummary(),
  });

  const triggerRun = useMutation({
    mutationFn: runsApi.trigger,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["runs"] }),
  });

  const latestRun = latestRuns.data?.items[0];
  const pendingCount = reviewQueue.data?.length ?? 0;

  return (
    <div className="flex flex-col gap-8">
      <h1 className="text-2xl font-semibold">Tableau de bord</h1>

      {/* Au-dessus de la ligne de flottaison : statut du run + CTA de revue
       * (`12-frontend-web.md#tableau-de-bord-parcours`, point 1). */}
      <section>
        {latestRuns.isPending ? (
          <Skeleton className="h-32 w-full" />
        ) : !latestRun ? (
          <EmptyState
            title="Aucun run pour le moment"
            description="Le premier run se déclenchera automatiquement lors du prochain cycle hebdomadaire, ou lancez-le dès maintenant."
            action={
              <div className="flex flex-col items-center gap-2">
                <Button
                  onClick={() => triggerRun.mutate()}
                  disabled={triggerRun.isPending}
                >
                  {triggerRun.isPending ? "Déclenchement…" : "Lancer un run"}
                </Button>
                <FormError error={triggerRun.error} />
              </div>
            }
          />
        ) : (
          <Card
            className={
              pendingCount > 0
                ? "border-status-warning"
                : latestRun.status === "failed"
                  ? "border-status-danger"
                  : undefined
            }
          >
            <CardContent className="flex items-center justify-between py-6">
              <div className="flex flex-col gap-1">
                <div className="flex items-center gap-2">
                  <span className="text-muted-foreground text-sm">
                    Dernier run
                  </span>
                  <StatusBadge {...runStatusMeta(latestRun.status)} />
                </div>
                {latestRun.status === "failed" && latestRun.error_message && (
                  <p className="text-status-danger text-sm">
                    {latestRun.error_message}
                  </p>
                )}
                {pendingCount > 0 && (
                  <p className="text-sm font-medium">
                    {pendingCount} contenu{pendingCount > 1 ? "s" : ""} en
                    attente de votre revue
                  </p>
                )}
              </div>
              {pendingCount > 0 ? (
                <LinkButton
                  href="/review"
                  className="flex items-center gap-1.5"
                >
                  Revoir maintenant
                  <ArrowRight className="size-4" />
                </LinkButton>
              ) : (
                latestRun.status !== "waiting_review" && (
                  <div className="flex flex-col items-end gap-2">
                    <Button
                      variant="outline"
                      onClick={() => triggerRun.mutate()}
                      disabled={triggerRun.isPending}
                    >
                      {triggerRun.isPending
                        ? "Déclenchement…"
                        : "Déclencher un run manuel"}
                    </Button>
                    <FormError error={triggerRun.error} />
                  </div>
                )
              )}
            </CardContent>
          </Card>
        )}
      </section>

      {/* Niveau secondaire : calendrier éditorial + historique des runs. */}
      <section className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Calendrier éditorial — à traiter
            </CardTitle>
          </CardHeader>
          <CardContent>
            {topics.isPending ? (
              <Skeleton className="h-20 w-full" />
            ) : topics.data?.length === 0 ? (
              <p className="text-muted-foreground text-sm">
                Aucun sujet en réserve.
              </p>
            ) : (
              <ul className="flex flex-col gap-2">
                {topics.data?.slice(0, 5).map((topic) => (
                  <li key={topic.id} className="truncate text-sm">
                    {topic.angle_label}
                  </li>
                ))}
              </ul>
            )}
            <LinkButton
              href="/calendar"
              variant="link"
              className="mt-2 h-auto p-0"
            >
              Voir le calendrier
            </LinkButton>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Historique des runs</CardTitle>
          </CardHeader>
          <CardContent>
            {latestRuns.isPending ? (
              <Skeleton className="h-20 w-full" />
            ) : latestRuns.data?.items.length === 0 ? (
              <p className="text-muted-foreground text-sm">Aucun run.</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {latestRuns.data?.items.map((run) => (
                  <li
                    key={run.id}
                    className="flex items-center justify-between text-sm"
                  >
                    <span className="text-muted-foreground">
                      {run.started_at
                        ? new Date(run.started_at).toLocaleDateString("fr-FR")
                        : "—"}
                    </span>
                    <StatusBadge {...runStatusMeta(run.status)} />
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </section>

      {/* Niveau tertiaire : aperçu performance/coût, ne doit jamais
       * concurrencer visuellement l'appel à l'action de revue ci-dessus. */}
      <section className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-muted-foreground text-sm">
              Engagement (période)
            </CardTitle>
          </CardHeader>
          <CardContent>
            {metricsSummary.isPending ? (
              <Skeleton className="h-6 w-24" />
            ) : (
              <p className="text-lg font-semibold">
                {metricsSummary.data?.impressions ?? 0} impressions
              </p>
            )}
            <LinkButton
              href="/performance"
              variant="link"
              className="mt-1 h-auto p-0"
            >
              Voir le détail
            </LinkButton>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-muted-foreground text-sm">
              Coût LLM (période)
            </CardTitle>
          </CardHeader>
          <CardContent>
            {llmUsage.isPending ? (
              <Skeleton className="h-6 w-24" />
            ) : (
              <p className="text-lg font-semibold">
                {llmUsage.data?.cost_estimate
                  ? `${Number(llmUsage.data.cost_estimate).toFixed(2)} ${llmUsage.data.currency}`
                  : "—"}
              </p>
            )}
            <LinkButton
              href="/llm-costs"
              variant="link"
              className="mt-1 h-auto p-0"
            >
              Voir le détail
            </LinkButton>
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
