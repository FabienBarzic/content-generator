import ReactMarkdown from "react-markdown";

import { cn } from "@/lib/utils";

/**
 * Rendu Markdown sûr du contenu généré (article, post social) — jamais de
 * `dangerouslySetInnerHTML` : `react-markdown` construit des éléments React,
 * pas du HTML injecté brut, ce qui neutralise toute tentative d'injection
 * qui aurait partiellement traversé la génération
 * (`12-frontend-web.md#principes`, `16-securite-transverse.md#synthese-des-risques-et-mitigations`).
 * Wrapping de la bibliothèque externe, jamais importée directement ailleurs
 * (`17-pratiques-ingenierie.md#wrapper-des-composants-externes`).
 */
export function MarkdownContent({
  content,
  className,
}: {
  content: string;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "prose prose-sm text-foreground prose-headings:font-semibold prose-a:text-primary max-w-none",
        className,
      )}
    >
      <ReactMarkdown>{content}</ReactMarkdown>
    </div>
  );
}
