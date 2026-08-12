import type { StatusTone } from "@/lib/status";
import { cn } from "@/lib/utils";

const TONE_CLASSES: Record<StatusTone, string> = {
  neutral: "bg-status-neutral-bg text-status-neutral",
  info: "bg-status-info-bg text-status-info",
  success: "bg-status-success-bg text-status-success",
  warning: "bg-status-warning-bg text-status-warning",
  danger: "bg-status-danger-bg text-status-danger",
};

/**
 * Badge de statut generique — le seul endroit ou un ton de statut se
 * traduit en classes de couleur (`17-pratiques-ingenierie.md#composants-pour-eviter-la-duplication-de-comportement`).
 * Les ecrans passent un `label`/`tone` deja resolus par `lib/status.ts`,
 * jamais une couleur brute.
 */
export function StatusBadge({
  label,
  tone,
  className,
}: {
  label: string;
  tone: StatusTone;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium",
        TONE_CLASSES[tone],
        className,
      )}
    >
      {label}
    </span>
  );
}
