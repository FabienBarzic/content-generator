"use client";

import { useQuery } from "@tanstack/react-query";

import { authApi } from "@/lib/api/auth";

/** Clé de requête partagée : toute mutation qui modifie le profil doit
 * invalider `["me"]` pour que l'UI reflète l'état réel du backend. */
export const ME_QUERY_KEY = ["me"] as const;

/**
 * Session courante — source unique de vérité pour `onboarding_complete`
 * (calculé par le backend, jamais redérivé côté frontend) et le profil
 * affiché dans la navigation.
 */
export function useSession() {
  return useQuery({
    queryKey: ME_QUERY_KEY,
    queryFn: authApi.me,
    // Un cookie de session absent/expiré produit un 401 attendu, pas une
    // erreur à retenter (déjà couvert par `defaultOptions.queries.retry`,
    // `app/providers.tsx`) — laisser l'appelant décider de rediriger.
  });
}
