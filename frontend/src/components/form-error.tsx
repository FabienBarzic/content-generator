import { AlertCircle } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { ApiError } from "@/lib/api/error";

/**
 * Affichage homogène d'une erreur de mutation — évite de retester `error
 * instanceof ApiError` dans chaque formulaire.
 */
export function FormError({ error }: { error: unknown }) {
  if (!error) return null;

  const message =
    error instanceof ApiError || error instanceof Error
      ? error.message
      : "Une erreur inattendue est survenue.";

  return (
    <Alert variant="destructive">
      <AlertCircle className="size-4" />
      <AlertDescription>{message}</AlertDescription>
    </Alert>
  );
}
