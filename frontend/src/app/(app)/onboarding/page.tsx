"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ExternalLink } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormError } from "@/components/form-error";
import { ProviderPicker } from "@/components/provider-picker";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ME_QUERY_KEY } from "@/hooks/use-session";
import { credentialsApi } from "@/lib/api/credentials";
import type { LLMProviderValue } from "@/lib/api/credentials";
import { profileApi } from "@/lib/api/profile";
import { cn } from "@/lib/utils";

type Step = 1 | 2 | 3 | 4;

/**
 * Onboarding en étapes courtes plutôt qu'un formulaire unique
 * (`12-frontend-web.md#onboarding-parcours`) : chaque étape correspond à
 * une décision distincte. `onboarding_complete` (calculé par le backend)
 * n'est relu qu'à la toute dernière étape — le relire plus tôt ferait
 * rediriger `(app)/layout.tsx` vers le tableau de bord dès que la
 * thématique et le fournisseur LLM sont enregistrés (fin de l'étape 2),
 * avant que l'utilisateur n'ait vu les étapes 3 et 4.
 */
export default function OnboardingPage() {
  const [step, setStep] = useState<Step>(1);
  const [themeLabel, setThemeLabel] = useState("");
  const [provider, setProvider] = useState<LLMProviderValue>("anthropic");
  const [apiKey, setApiKey] = useState("");
  const [modelName, setModelName] = useState("claude-sonnet-5");

  const router = useRouter();
  const queryClient = useQueryClient();

  const saveTheme = useMutation({
    mutationFn: () => profileApi.updateTheme({ theme_label: themeLabel }),
    onSuccess: () => setStep(2),
  });

  const saveCredential = useMutation({
    mutationFn: () =>
      credentialsApi.createLlm({
        provider,
        api_key: apiKey,
        model_name: modelName,
      }),
    onSuccess: () => {
      // La cle ne sert plus a rien une fois le credential cree cote backend
      // — inutile de la garder dans l'etat du composant (audit de securite,
      // jalon 10 ; meme reflexe que `settings/page.tsx`).
      setApiKey("");
      setStep(3);
    },
  });

  const startOAuth = useMutation({
    mutationFn: credentialsApi.startOAuth,
    onSuccess: (data) => {
      // Redirige le navigateur vers la plateforme : le retour se fait sur
      // `/settings` (`app/routers/credentials.py:oauth_callback`), jamais ici
      // — l'onboarding n'a de toute façon plus rien à faire une fois la
      // thématique et le fournisseur LLM enregistrés (`onboarding_complete`
      // n'inclut pas les réseaux sociaux), donc continuer vers les
      // paramètres après une connexion sociale est cohérent.
      window.location.href = data.authorization_url;
    },
  });

  async function finish() {
    await queryClient.invalidateQueries({ queryKey: ME_QUERY_KEY });
    router.push("/");
  }

  return (
    <div className="mx-auto flex min-h-full max-w-md flex-col justify-center px-4 py-12">
      <ol className="text-muted-foreground mb-6 flex justify-center gap-2 text-xs">
        {([1, 2, 3, 4] as const).map((n) => (
          <li
            key={n}
            className={cn(
              "flex size-6 items-center justify-center rounded-full border",
              n === step
                ? "border-primary bg-primary text-primary-foreground"
                : n < step
                  ? "border-status-success bg-status-success-bg text-status-success"
                  : "border-border",
            )}
          >
            {n}
          </li>
        ))}
      </ol>

      {step === 1 && (
        <Card>
          <CardHeader>
            <CardTitle>Quelle est votre thématique ?</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-muted-foreground mb-4 text-sm">
              Chaque semaine, une veille est réalisée sur ce sujet pour proposer
              un article et ses déclinaisons sur les réseaux sociaux.
            </p>
            <form
              className="flex flex-col gap-4"
              onSubmit={(event) => {
                event.preventDefault();
                saveTheme.mutate();
              }}
            >
              <FormError error={saveTheme.error} />
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="theme">Thématique</Label>
                <Input
                  id="theme"
                  required
                  placeholder="L'IA et son adoption en entreprise"
                  value={themeLabel}
                  onChange={(event) => setThemeLabel(event.target.value)}
                />
              </div>
              <Button type="submit" disabled={saveTheme.isPending}>
                {saveTheme.isPending ? "Enregistrement…" : "Continuer"}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      {step === 2 && (
        <Card>
          <CardHeader>
            <CardTitle>Fournisseur LLM</CardTitle>
          </CardHeader>
          <CardContent>
            <form
              className="flex flex-col gap-4"
              onSubmit={(event) => {
                event.preventDefault();
                saveCredential.mutate();
              }}
            >
              <FormError error={saveCredential.error} />
              <div className="flex flex-col gap-1.5">
                <Label>Fournisseur</Label>
                <ProviderPicker value={provider} onChange={setProvider} />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="api-key">Clé API</Label>
                <Input
                  id="api-key"
                  type="password"
                  required
                  autoComplete="off"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="model-name">Modèle</Label>
                <Input
                  id="model-name"
                  required
                  value={modelName}
                  onChange={(event) => setModelName(event.target.value)}
                />
              </div>
              <Button type="submit" disabled={saveCredential.isPending}>
                {saveCredential.isPending
                  ? "Vérification de la clé…"
                  : "Valider et continuer"}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      {step === 3 && (
        <Card>
          <CardHeader>
            <CardTitle>Réseaux sociaux</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-muted-foreground mb-4 text-sm">
              Optionnel : vous pouvez connecter vos comptes maintenant, ou plus
              tard depuis les paramètres.
            </p>
            <div className="flex flex-col gap-2">
              <Button
                type="button"
                variant="outline"
                className="justify-start gap-2"
                disabled={startOAuth.isPending}
                onClick={() => startOAuth.mutate("linkedin")}
              >
                <ExternalLink className="size-4" />
                Connecter LinkedIn
              </Button>
              <Button
                type="button"
                variant="outline"
                className="justify-start gap-2"
                disabled={startOAuth.isPending}
                onClick={() => startOAuth.mutate("twitter")}
              >
                <ExternalLink className="size-4" />
                Connecter Twitter/X
              </Button>
              <FormError error={startOAuth.error} />
            </div>
            <Button
              variant="ghost"
              className="mt-6 w-full"
              onClick={() => setStep(4)}
            >
              Passer cette étape
            </Button>
          </CardContent>
        </Card>
      )}

      {step === 4 && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <CheckCircle2 className="text-status-success size-5" />
              Tout est prêt
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <p className="text-muted-foreground text-sm">
              Votre premier article sera généré automatiquement lors du prochain
              cycle hebdomadaire. Vous pourrez le relire et l&apos;approuver
              avant toute publication — rien n&apos;est publié sans votre
              validation.
            </p>
            <Button onClick={finish}>Aller au tableau de bord</Button>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
