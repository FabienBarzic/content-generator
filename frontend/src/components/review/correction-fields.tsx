"use client";

import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import type { CorrectionTypeValue } from "@/lib/api/corrections";

const CORRECTION_TYPES: { value: CorrectionTypeValue; label: string }[] = [
  { value: "ton", label: "Ton" },
  { value: "fait_errone", label: "Fait erroné" },
  { value: "structure", label: "Structure" },
  { value: "accroche", label: "Accroche" },
  { value: "sourcing", label: "Sourcing" },
  { value: "autre", label: "Autre" },
];

/**
 * Saisie optionnelle du post-mortem (`08-post-mortem.md#statut-v1-saisie-optionnelle`) :
 * tout ou rien, jamais bloquante. Partagée entre la revue d'article et de
 * post social (`17-pratiques-ingenierie.md#composants-pour-eviter-la-duplication-de-comportement`).
 */
export function CorrectionFields({
  correctionType,
  onCorrectionTypeChange,
  summary,
  onSummaryChange,
}: {
  correctionType: CorrectionTypeValue | undefined;
  onCorrectionTypeChange: (value: CorrectionTypeValue | undefined) => void;
  summary: string;
  onSummaryChange: (value: string) => void;
}) {
  return (
    <div className="border-border flex flex-col gap-2 rounded-md border border-dashed p-3">
      <p className="text-muted-foreground text-xs">
        Optionnel — aide à améliorer les prochaines générations.
      </p>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="correction-type">Type de correction</Label>
        <Select
          value={correctionType}
          onValueChange={(value) =>
            onCorrectionTypeChange(value as CorrectionTypeValue)
          }
        >
          <SelectTrigger id="correction-type">
            <SelectValue placeholder="Sélectionner…" />
          </SelectTrigger>
          <SelectContent>
            {CORRECTION_TYPES.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="correction-summary">Résumé</Label>
        <Textarea
          id="correction-summary"
          rows={2}
          value={summary}
          onChange={(event) => onSummaryChange(event.target.value)}
        />
      </div>
    </div>
  );
}
