import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Valide une destination de redirection post-connexion (paramètre `next`,
 * `(auth)/login/page.tsx`) : un chemin interne uniquement, jamais une URL
 * absolue ni une écriture `//host` ou `/\host` que le navigateur résout
 * comme protocole-relative — sans quoi `?next=` devient un open redirect
 * juste après une authentification réussie.
 */
export function safeInternalPath(value: string | null): string {
  if (!value) return "/";
  if (!value.startsWith("/")) return "/";
  if (value.startsWith("//") || value.startsWith("/\\")) return "/";
  return value;
}
