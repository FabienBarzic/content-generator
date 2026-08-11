"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { metricsApi } from "@/lib/api/metrics";
import type { components } from "@/lib/api/schema";

type PlatformFilter = components["schemas"]["SocialPlatform"] | "all";

const PLATFORM_LABELS: Record<string, string> = {
  linkedin: "LinkedIn",
  twitter: "Twitter/X",
};

export default function PerformancePage() {
  const [platform, setPlatform] = useState<PlatformFilter>("all");

  const summary = useQuery({
    queryKey: ["metrics-summary", platform],
    queryFn: () =>
      metricsApi.summary(platform === "all" ? undefined : { platform }),
  });

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Performance</h1>
        <Select
          value={platform}
          onValueChange={(value) => setPlatform(value as PlatformFilter)}
        >
          <SelectTrigger className="w-40">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Toutes plateformes</SelectItem>
            <SelectItem value="linkedin">LinkedIn</SelectItem>
            <SelectItem value="twitter">Twitter/X</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {summary.isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
            <StatCard
              label="Impressions"
              value={summary.data?.impressions ?? 0}
            />
            <StatCard label="Likes" value={summary.data?.likes ?? 0} />
            <StatCard
              label="Commentaires"
              value={summary.data?.comments ?? 0}
            />
            <StatCard label="Partages" value={summary.data?.shares ?? 0} />
            <StatCard label="Clics" value={summary.data?.clicks ?? 0} />
            <StatCard
              label="Engagement moyen"
              value={
                summary.data?.average_engagement_rate
                  ? `${(Number(summary.data.average_engagement_rate) * 100).toFixed(1)}%`
                  : "—"
              }
            />
          </div>

          {summary.data && summary.data.by_platform.length > 0 && (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Plateforme</TableHead>
                  <TableHead>Relevés</TableHead>
                  <TableHead>Impressions</TableHead>
                  <TableHead>Likes</TableHead>
                  <TableHead>Engagement moyen</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {summary.data.by_platform.map((row) => (
                  <TableRow key={row.platform}>
                    <TableCell>
                      {PLATFORM_LABELS[row.platform] ?? row.platform}
                    </TableCell>
                    <TableCell>{row.collections_count}</TableCell>
                    <TableCell>{row.impressions}</TableCell>
                    <TableCell>{row.likes}</TableCell>
                    <TableCell>
                      {row.average_engagement_rate
                        ? `${(Number(row.average_engagement_rate) * 100).toFixed(1)}%`
                        : "—"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </>
      )}
    </div>
  );
}
