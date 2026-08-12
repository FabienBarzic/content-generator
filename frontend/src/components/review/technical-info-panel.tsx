"use client";

import { ChevronDown } from "lucide-react";

import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";

/**
 * Informations techniques (fournisseur LLM, version de prompt) — jamais au
 * même niveau d'attention que le contenu à évaluer
 * (`12-frontend-web.md#revue-humaine-parcours`, point 9).
 */
export function TechnicalInfoPanel({
  fields,
}: {
  fields: { label: string; value: string }[];
}) {
  return (
    <Collapsible className="border-border rounded-md border">
      <CollapsibleTrigger className="text-muted-foreground flex w-full items-center justify-between px-3 py-2 text-xs font-medium">
        Informations techniques
        <ChevronDown className="size-4" />
      </CollapsibleTrigger>
      <CollapsibleContent className="text-muted-foreground flex flex-col gap-1 px-3 pb-3 text-xs">
        {fields.map((field) => (
          <div key={field.label} className="flex justify-between gap-4">
            <span>{field.label}</span>
            <span className="truncate font-mono">{field.value}</span>
          </div>
        ))}
      </CollapsibleContent>
    </Collapsible>
  );
}
