"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { FormError } from "@/components/form-error";
import { ProviderPicker } from "@/components/provider-picker";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { ME_QUERY_KEY, useSession } from "@/hooks/use-session";
import { credentialsApi } from "@/lib/api/credentials";
import type {
  Credential,
  LLMProviderValue,
  SocialPlatformValue,
} from "@/lib/api/credentials";
import { profileApi } from "@/lib/api/profile";

const PLATFORM_LABELS: Record<SocialPlatformValue, string> = {
  linkedin: "LinkedIn",
  twitter: "Twitter/X",
};
const ALL_PLATFORMS: SocialPlatformValue[] = ["linkedin", "twitter"];

function credentialStatusTone(status: string) {
  if (status === "valid") return { label: "Valide", tone: "success" as const };
  if (status === "expired")
    return { label: "Expiré", tone: "warning" as const };
  return { label: "Révoqué", tone: "neutral" as const };
}

function OAuthConnectedToast() {
  const searchParams = useSearchParams();
  useEffect(() => {
    const connected = searchParams.get("oauth_connected");
    if (connected) {
      toast.success(
        `${PLATFORM_LABELS[connected as SocialPlatformValue] ?? connected} connecté avec succès.`,
      );
    }
  }, [searchParams]);
  return null;
}

export default function SettingsPage() {
  const queryClient = useQueryClient();
  const session = useSession();
  const credentials = useQuery({
    queryKey: ["credentials"],
    queryFn: credentialsApi.list,
  });
  const [addCredentialOpen, setAddCredentialOpen] = useState(false);

  function invalidateCredentials() {
    return queryClient.invalidateQueries({ queryKey: ["credentials"] });
  }

  const revoke = useMutation({
    mutationFn: credentialsApi.revoke,
    onSuccess: invalidateCredentials,
  });

  const startOAuth = useMutation({
    mutationFn: credentialsApi.startOAuth,
    onSuccess: (data) => {
      window.location.href = data.authorization_url;
    },
  });

  const updateDefaultProvider = useMutation({
    mutationFn: profileApi.updateDefaultProvider,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ME_QUERY_KEY }),
  });

  const llmCredentials =
    credentials.data?.filter((c) => c.purpose.startsWith("llm_")) ?? [];
  const socialCredentials =
    credentials.data?.filter((c) => c.purpose.endsWith("_oauth")) ?? [];
  const validLlmProviders = llmCredentials
    .filter((c) => c.status === "valid")
    .map((c) => c.purpose.replace(/^llm_/, "") as LLMProviderValue);

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-8">
      <Suspense>
        <OAuthConnectedToast />
      </Suspense>
      <h1 className="text-2xl font-semibold">Paramètres</h1>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Fournisseur LLM par défaut
          </CardTitle>
        </CardHeader>
        <CardContent>
          {session.isPending ? (
            <Skeleton className="h-9 w-48" />
          ) : validLlmProviders.length === 0 ? (
            <p className="text-muted-foreground text-sm">
              Ajoutez une clé API valide pour choisir un fournisseur par défaut.
            </p>
          ) : (
            <Select
              value={session.data?.default_llm_provider}
              onValueChange={(value) =>
                updateDefaultProvider.mutate({
                  provider: value as LLMProviderValue,
                })
              }
            >
              <SelectTrigger className="w-48">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {validLlmProviders.map((provider) => (
                  <SelectItem key={provider} value={provider}>
                    {provider}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
          <FormError error={updateDefaultProvider.error} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-base">Clés API LLM</CardTitle>
          <Button
            size="sm"
            className="gap-1.5"
            onClick={() => setAddCredentialOpen(true)}
          >
            <Plus className="size-4" />
            Ajouter
          </Button>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          {credentials.isPending ? (
            <Skeleton className="h-16 w-full" />
          ) : llmCredentials.length === 0 ? (
            <p className="text-muted-foreground text-sm">
              Aucune clé configurée.
            </p>
          ) : (
            llmCredentials.map((credential) => (
              <CredentialRow
                key={credential.id}
                credential={credential}
                label={credential.purpose.replace(/^llm_/, "")}
                onRevoke={() => revoke.mutate(credential.id)}
                isPending={revoke.isPending}
              />
            ))
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Réseaux sociaux</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          {credentials.isPending ? (
            <Skeleton className="h-16 w-full" />
          ) : (
            ALL_PLATFORMS.map((platform) => {
              const credential = socialCredentials.find(
                (c) => c.purpose === `${platform}_oauth`,
              );
              return (
                <div
                  key={platform}
                  className="border-border flex items-center justify-between rounded-md border px-3 py-2"
                >
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium">
                      {PLATFORM_LABELS[platform]}
                    </span>
                    {credential && (
                      <StatusBadge
                        {...credentialStatusTone(credential.status)}
                      />
                    )}
                  </div>
                  {credential ? (
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label={`Révoquer ${PLATFORM_LABELS[platform]}`}
                      onClick={() => {
                        if (window.confirm("Révoquer cette connexion ?")) {
                          revoke.mutate(credential.id);
                        }
                      }}
                    >
                      <Trash2 className="size-4" />
                    </Button>
                  ) : (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={startOAuth.isPending}
                      onClick={() => startOAuth.mutate(platform)}
                    >
                      Connecter
                    </Button>
                  )}
                </div>
              );
            })
          )}
          <FormError error={startOAuth.error} />
        </CardContent>
      </Card>

      <AddCredentialDialog
        open={addCredentialOpen}
        onOpenChange={setAddCredentialOpen}
        onCreated={invalidateCredentials}
      />
    </div>
  );
}

function CredentialRow({
  credential,
  label,
  onRevoke,
  isPending,
}: {
  credential: Credential;
  label: string;
  onRevoke: () => void;
  isPending: boolean;
}) {
  return (
    <div className="border-border flex items-center justify-between rounded-md border px-3 py-2">
      <div className="flex items-center gap-2">
        <span className="text-sm font-medium">{label}</span>
        <StatusBadge {...credentialStatusTone(credential.status)} />
      </div>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={`Révoquer ${label}`}
        disabled={isPending}
        onClick={() => {
          if (window.confirm("Révoquer cette clé ?")) onRevoke();
        }}
      >
        <Trash2 className="size-4" />
      </Button>
    </div>
  );
}

function AddCredentialDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
}) {
  const [provider, setProvider] = useState<LLMProviderValue>("anthropic");
  const [apiKey, setApiKey] = useState("");
  const [modelName, setModelName] = useState("claude-sonnet-5");

  const create = useMutation({
    mutationFn: () =>
      credentialsApi.createLlm({
        provider,
        api_key: apiKey,
        model_name: modelName,
      }),
    onSuccess: () => {
      onCreated();
      onOpenChange(false);
      setApiKey("");
    },
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Ajouter une clé API LLM</DialogTitle>
        </DialogHeader>
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <FormError error={create.error} />
          <div className="flex flex-col gap-1.5">
            <Label>Fournisseur</Label>
            <ProviderPicker value={provider} onChange={setProvider} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="settings-api-key">Clé API</Label>
            <Input
              id="settings-api-key"
              type="password"
              required
              autoComplete="off"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="settings-model-name">Modèle</Label>
            <Input
              id="settings-model-name"
              required
              value={modelName}
              onChange={(event) => setModelName(event.target.value)}
            />
          </div>
          <DialogFooter>
            <Button type="submit" disabled={create.isPending}>
              {create.isPending ? "Vérification…" : "Enregistrer"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
