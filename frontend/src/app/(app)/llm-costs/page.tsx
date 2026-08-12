"use client";

import { useQuery } from "@tanstack/react-query";

import { StatCard } from "@/components/stat-card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { metricsApi } from "@/lib/api/metrics";

export default function LlmCostsPage() {
  const summary = useQuery({
    queryKey: ["llm-usage-summary"],
    queryFn: () => metricsApi.llmUsageSummary(),
  });

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold">Coûts LLM</h1>

      {summary.isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Appels" value={summary.data?.call_count ?? 0} />
            <StatCard
              label="Tokens totaux"
              value={summary.data?.total_tokens ?? 0}
            />
            <StatCard
              label="Coût estimé"
              value={
                summary.data?.cost_estimate
                  ? `${Number(summary.data.cost_estimate).toFixed(2)} ${summary.data.currency}`
                  : "—"
              }
            />
            <StatCard
              label="Tokens (entrée / sortie)"
              value={`${summary.data?.input_tokens ?? 0} / ${summary.data?.output_tokens ?? 0}`}
            />
          </div>
          <p className="text-muted-foreground text-xs">
            Estimation calculée depuis une grille tarifaire de configuration,
            pas récupérée en temps réel auprès du fournisseur.
          </p>

          {summary.data && summary.data.by_component.length > 0 && (
            <div className="flex flex-col gap-2">
              <h2 className="text-muted-foreground text-sm font-medium">
                Par composant
              </h2>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Composant</TableHead>
                    <TableHead>Appels</TableHead>
                    <TableHead>Tokens</TableHead>
                    <TableHead>Coût estimé</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {summary.data.by_component.map((row) => (
                    <TableRow key={row.component}>
                      <TableCell>{row.component}</TableCell>
                      <TableCell>{row.call_count}</TableCell>
                      <TableCell>{row.total_tokens}</TableCell>
                      <TableCell>
                        {row.cost_estimate
                          ? `${Number(row.cost_estimate).toFixed(4)} ${summary.data?.currency}`
                          : "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}

          {summary.data && summary.data.by_provider.length > 0 && (
            <div className="flex flex-col gap-2">
              <h2 className="text-muted-foreground text-sm font-medium">
                Par fournisseur
              </h2>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Fournisseur</TableHead>
                    <TableHead>Appels</TableHead>
                    <TableHead>Tokens</TableHead>
                    <TableHead>Coût estimé</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {summary.data.by_provider.map((row) => (
                    <TableRow key={row.provider}>
                      <TableCell>{row.provider}</TableCell>
                      <TableCell>{row.call_count}</TableCell>
                      <TableCell>{row.total_tokens}</TableCell>
                      <TableCell>
                        {row.cost_estimate
                          ? `${Number(row.cost_estimate).toFixed(4)} ${summary.data?.currency}`
                          : "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
