"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { EmptyState } from "@/components/empty-state";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { correctionsApi } from "@/lib/api/corrections";
import type { CorrectionTypeValue } from "@/lib/api/corrections";

const CORRECTION_LABELS: Record<CorrectionTypeValue, string> = {
  ton: "Ton",
  fait_errone: "Fait erroné",
  structure: "Structure",
  accroche: "Accroche",
  sourcing: "Sourcing",
  autre: "Autre",
};

/**
 * Journal des corrections (`08-post-mortem.md#mecanique`) — lecture seule,
 * les corrections sont créées par les écrans de revue, jamais ici.
 */
export default function PostMortemPage() {
  const [correctionType, setCorrectionType] = useState<
    CorrectionTypeValue | "all"
  >("all");

  const corrections = useQuery({
    queryKey: ["corrections", correctionType],
    queryFn: () =>
      correctionsApi.list(
        correctionType === "all"
          ? undefined
          : { correction_type: correctionType },
      ),
  });

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Post-mortem</h1>
        <Select
          value={correctionType}
          onValueChange={(value) =>
            setCorrectionType(value as CorrectionTypeValue | "all")
          }
        >
          <SelectTrigger className="w-48">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Tous les types</SelectItem>
            {Object.entries(CORRECTION_LABELS).map(([value, label]) => (
              <SelectItem key={value} value={value}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {corrections.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : corrections.data?.length === 0 ? (
        <EmptyState
          title="Aucune correction journalisée"
          description="Les corrections apparaissent ici lorsqu'un rejet ou une édition est qualifié pendant la revue."
        />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Type</TableHead>
              <TableHead>Résumé</TableHead>
              <TableHead>Date</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {corrections.data?.map((correction) => (
              <TableRow key={correction.id}>
                <TableCell>
                  {CORRECTION_LABELS[correction.correction_type]}
                </TableCell>
                <TableCell>{correction.summary}</TableCell>
                <TableCell className="text-muted-foreground">
                  {new Date(correction.created_at).toLocaleDateString("fr-FR")}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
