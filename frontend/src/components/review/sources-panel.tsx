"use client";

import { ChevronDown } from "lucide-react";

import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import type { components } from "@/lib/api/schema";

type ArticleSource = components["schemas"]["ArticleSourceOut"];

/**
 * Sources citées, visibles mais secondaires : dépliable, sans quitter
 * l'écran (`12-frontend-web.md#revue-humaine-parcours`, point 3).
 */
export function SourcesPanel({ sources }: { sources: ArticleSource[] }) {
  if (sources.length === 0) return null;

  return (
    <Collapsible className="border-border rounded-md border">
      <CollapsibleTrigger className="flex w-full items-center justify-between px-3 py-2 text-sm font-medium">
        Sources citées ({sources.length})
        <ChevronDown className="size-4" />
      </CollapsibleTrigger>
      <CollapsibleContent className="flex flex-col gap-1.5 px-3 pb-3">
        {sources.map((source) => (
          <a
            key={source.id}
            href={source.url}
            target="_blank"
            rel="noreferrer noopener"
            className="text-primary truncate text-sm hover:underline"
          >
            {source.title}
          </a>
        ))}
      </CollapsibleContent>
    </Collapsible>
  );
}
