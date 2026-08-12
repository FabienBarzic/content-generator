"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormError } from "@/components/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ME_QUERY_KEY } from "@/hooks/use-session";
import { authApi } from "@/lib/api/auth";

export default function RegisterPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const router = useRouter();
  const queryClient = useQueryClient();

  const register = useMutation({
    mutationFn: async (body: { email: string; password: string }) => {
      await authApi.register(body);
      // L'inscription ne connecte pas automatiquement — enchaîner sur la
      // connexion pour que l'onboarding démarre avec un cookie de session.
      return authApi.login(body);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ME_QUERY_KEY });
      router.push("/onboarding");
    },
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle>Créer un compte</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            register.mutate({ email, password });
          }}
        >
          <FormError error={register.error} />
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="password">Mot de passe</Label>
            <Input
              id="password"
              type="password"
              autoComplete="new-password"
              required
              minLength={12}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            <p className="text-muted-foreground text-xs">
              12 caractères minimum.
            </p>
          </div>
          <Button type="submit" disabled={register.isPending}>
            {register.isPending ? "Création…" : "Créer mon compte"}
          </Button>
          <div className="text-muted-foreground text-sm">
            <Link href="/login" className="hover:text-foreground">
              Déjà un compte ? Se connecter
            </Link>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
