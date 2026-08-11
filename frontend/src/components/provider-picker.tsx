"use client";

import { Check } from "lucide-react";

import { cn } from "@/lib/utils";
import type { LLMProviderValue } from "@/lib/api/credentials";

// Seul `anthropic` est réellement branché derrière l'interface LLM en v1
// (`03-generation-article.md#gestion-multi-fournisseur`, rappelé dans la
// description de l'enum `LLMProvider` du schéma généré) — les autres
// valeurs existent pour que l'ajout d'un fournisseur ne demande pas de
// migration d'enum, mais choisir laisserait tout run futur échouer.
// Marquées indisponibles ici plutôt que masquées, pour rester honnête sur
// ce que l'enum décrit sans dupliquer de nouvelle logique métier.
const PROVIDERS: {
  value: LLMProviderValue;
  label: string;
  available: boolean;
}[] = [
  { value: "anthropic", label: "Anthropic (Claude)", available: true },
  { value: "openai", label: "OpenAI", available: false },
  { value: "deepseek", label: "DeepSeek", available: false },
  { value: "mistral", label: "Mistral", available: false },
];

export function ProviderPicker({
  value,
  onChange,
}: {
  value: LLMProviderValue;
  onChange: (provider: LLMProviderValue) => void;
}) {
  return (
    <div className="grid grid-cols-2 gap-2">
      {PROVIDERS.map((provider) => (
        <button
          key={provider.value}
          type="button"
          disabled={!provider.available}
          onClick={() => onChange(provider.value)}
          className={cn(
            "flex items-center justify-between rounded-lg border px-3 py-2 text-left text-sm transition-colors",
            value === provider.value
              ? "border-primary bg-secondary"
              : "border-border hover:bg-muted",
            !provider.available && "cursor-not-allowed opacity-50",
          )}
        >
          <span>
            {provider.label}
            {!provider.available && (
              <span className="text-muted-foreground block text-xs">
                Bientôt disponible
              </span>
            )}
          </span>
          {value === provider.value && (
            <Check className="text-primary size-4" />
          )}
        </button>
      ))}
    </div>
  );
}
