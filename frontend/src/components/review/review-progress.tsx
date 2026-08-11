import { Check } from "lucide-react";

import { cn } from "@/lib/utils";

export interface ReviewStep {
  label: string;
  state: "done" | "current" | "upcoming";
}

/**
 * Indicateur de progression simple ("Article ✓ → LinkedIn → Twitter") pour
 * situer l'utilisateur dans la séquence de revue
 * (`12-frontend-web.md#revue-humaine-parcours`, point 7).
 */
export function ReviewProgress({ steps }: { steps: ReviewStep[] }) {
  return (
    <ol className="flex items-center gap-2 text-sm">
      {steps.map((step, index) => (
        <li key={step.label} className="flex items-center gap-2">
          <span
            className={cn(
              "flex items-center gap-1 rounded-full px-2.5 py-1",
              step.state === "done" &&
                "bg-status-success-bg text-status-success",
              step.state === "current" && "bg-secondary font-medium",
              step.state === "upcoming" && "text-muted-foreground",
            )}
          >
            {step.state === "done" && <Check className="size-3.5" />}
            {step.label}
          </span>
          {index < steps.length - 1 && (
            <span className="text-muted-foreground">→</span>
          )}
        </li>
      ))}
    </ol>
  );
}
