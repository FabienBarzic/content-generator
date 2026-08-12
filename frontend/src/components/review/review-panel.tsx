"use client";

import { Check, Pencil, X } from "lucide-react";
import { useState } from "react";

import { CorrectionFields } from "@/components/review/correction-fields";
import { FormError } from "@/components/form-error";
import { Button } from "@/components/ui/button";
import { MarkdownContent } from "@/components/ui/markdown-content";
import { Textarea } from "@/components/ui/textarea";
import type { CorrectionTypeValue } from "@/lib/api/corrections";
import type { ReviewAction } from "@/lib/api/review";

export interface ReviewSubmission {
  action: ReviewAction;
  edited_content?: string;
  correction_type?: CorrectionTypeValue;
  summary?: string;
}

/**
 * Panneau de revue partagé par l'article et les posts sociaux — trois
 * actions toujours visibles, poids visuel distinct (approuver = action
 * primaire, rejeter = destructive, éditer = neutre), jamais noyées dans un
 * menu secondaire (`12-frontend-web.md#revue-humaine-parcours`, point 5).
 */
export function ReviewPanel({
  content,
  variant,
  onSubmit,
  isPending,
  error,
}: {
  content: string;
  variant: "markdown" | "plain";
  onSubmit: (submission: ReviewSubmission) => void;
  isPending: boolean;
  error: unknown;
}) {
  const [mode, setMode] = useState<"view" | "edit" | "reject">("view");
  const [editedContent, setEditedContent] = useState(content);
  const [correctionType, setCorrectionType] = useState<
    CorrectionTypeValue | undefined
  >();
  const [summary, setSummary] = useState("");

  function submitCorrection(
    action: "rejected" | "edited",
    editedValue?: string,
  ) {
    onSubmit({
      action,
      edited_content: editedValue,
      correction_type: correctionType,
      summary: summary || undefined,
    });
  }

  return (
    <div className="flex flex-col gap-4">
      <FormError error={error} />

      {mode === "edit" ? (
        <Textarea
          value={editedContent}
          onChange={(event) => setEditedContent(event.target.value)}
          rows={variant === "markdown" ? 20 : 4}
          className="font-mono text-sm"
        />
      ) : variant === "markdown" ? (
        <MarkdownContent content={content} />
      ) : (
        <p className="text-base leading-relaxed whitespace-pre-wrap">
          {content}
        </p>
      )}

      {mode === "reject" && (
        <CorrectionFields
          correctionType={correctionType}
          onCorrectionTypeChange={setCorrectionType}
          summary={summary}
          onSummaryChange={setSummary}
        />
      )}

      <div className="flex items-center gap-2">
        {mode === "view" && (
          <>
            <Button
              className="gap-1.5"
              disabled={isPending}
              onClick={() => onSubmit({ action: "approved" })}
            >
              <Check className="size-4" />
              Approuver
            </Button>
            <Button
              variant="outline"
              className="gap-1.5"
              disabled={isPending}
              onClick={() => setMode("edit")}
            >
              <Pencil className="size-4" />
              Éditer
            </Button>
            <Button
              variant="destructive"
              className="ml-auto gap-1.5"
              disabled={isPending}
              onClick={() => setMode("reject")}
            >
              <X className="size-4" />
              Rejeter
            </Button>
          </>
        )}

        {mode === "edit" && (
          <>
            <Button
              className="gap-1.5"
              disabled={isPending || editedContent.trim().length === 0}
              onClick={() => submitCorrection("edited", editedContent)}
            >
              <Check className="size-4" />
              Enregistrer et approuver
            </Button>
            <Button
              variant="ghost"
              disabled={isPending}
              onClick={() => {
                setEditedContent(content);
                setMode("view");
              }}
            >
              Annuler
            </Button>
          </>
        )}

        {mode === "reject" && (
          <>
            <Button
              variant="destructive"
              className="gap-1.5"
              disabled={isPending}
              onClick={() => submitCorrection("rejected")}
            >
              <X className="size-4" />
              Confirmer le rejet
            </Button>
            <Button
              variant="ghost"
              disabled={isPending}
              onClick={() => setMode("view")}
            >
              Annuler
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
