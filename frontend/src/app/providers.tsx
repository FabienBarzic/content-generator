"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";

import { TooltipProvider } from "@/components/ui/tooltip";
import { Toaster } from "@/components/ui/sonner";
import { ApiError } from "@/lib/api/error";

/**
 * Racine des providers cote client — QueryClient neuf par montage (evite de
 * partager du cache entre requetes serveur si ce composant venait a etre
 * rendu plusieurs fois, meme si en pratique tout ce module est "use client").
 */
export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            // Un 401/403/404 ne doit jamais etre rejoue automatiquement —
            // seule une erreur reseau/5xx transitoire le justifie.
            retry: (failureCount, error) => {
              if (
                error instanceof ApiError &&
                [401, 403, 404, 409, 422].includes(error.status)
              ) {
                return false;
              }
              return failureCount < 2;
            },
            staleTime: 15_000,
          },
        },
      }),
  );

  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        {children}
        <Toaster />
      </TooltipProvider>
    </QueryClientProvider>
  );
}
