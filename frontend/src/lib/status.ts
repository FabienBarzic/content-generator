import type { components } from "@/lib/api/schema";

export type ContentStatus = components["schemas"]["ContentStatusOut"];
export type RunStatus = components["schemas"]["RunStatus"];
export type PublicationStatusValue = components["schemas"]["PublicationStatus"];
export type TopicStatusValue = components["schemas"]["TopicStatus"];

/** Ton semantique porte par un badge — voir les tokens `--status-*` (globals.css). */
export type StatusTone = "neutral" | "info" | "success" | "warning" | "danger";

interface StatusMeta {
  label: string;
  tone: StatusTone;
}

// Libelles et tons centralises une seule fois par domaine — jamais
// redefinis par ecran (17-pratiques-ingenierie.md#css-centralise applique
// au vocabulaire fonctionnel, pas seulement aux couleurs).
const CONTENT_STATUS: Record<ContentStatus, StatusMeta> = {
  draft: { label: "Brouillon", tone: "neutral" },
  in_review: { label: "En revue", tone: "info" },
  approved: { label: "Approuvé", tone: "success" },
  rejected: { label: "Rejeté", tone: "danger" },
};

const RUN_STATUS: Record<RunStatus, StatusMeta> = {
  pending: { label: "En attente", tone: "neutral" },
  running: { label: "En cours", tone: "info" },
  waiting_review: { label: "Revue en attente", tone: "warning" },
  completed: { label: "Terminé", tone: "success" },
  failed: { label: "Échec", tone: "danger" },
};

const PUBLICATION_STATUS: Record<PublicationStatusValue, StatusMeta> = {
  pending: { label: "En attente", tone: "neutral" },
  published: { label: "Publié", tone: "success" },
  failed: { label: "Échec", tone: "danger" },
};

const TOPIC_STATUS: Record<TopicStatusValue, StatusMeta> = {
  a_traiter: { label: "À traiter", tone: "neutral" },
  planifie: { label: "Planifié", tone: "info" },
  traite: { label: "Traité", tone: "success" },
};

export function contentStatusMeta(status: ContentStatus): StatusMeta {
  return CONTENT_STATUS[status];
}

export function runStatusMeta(status: RunStatus): StatusMeta {
  return RUN_STATUS[status];
}

export function publicationStatusMeta(
  status: PublicationStatusValue,
): StatusMeta {
  return PUBLICATION_STATUS[status];
}

export function topicStatusMeta(status: TopicStatusValue): StatusMeta {
  return TOPIC_STATUS[status];
}
