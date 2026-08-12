"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { FormError } from "@/components/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { authApi } from "@/lib/api/auth";

function ResetPasswordForm() {
  const [password, setPassword] = useState("");
  const searchParams = useSearchParams();
  const router = useRouter();
  const token = searchParams.get("token") ?? "";

  const confirmReset = useMutation({
    mutationFn: authApi.confirmPasswordReset,
    onSuccess: () => router.push("/login"),
  });

  if (!token) {
    return (
      <FormError
        error={new Error("Lien de réinitialisation invalide ou incomplet.")}
      />
    );
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        confirmReset.mutate({ token, password });
      }}
    >
      <FormError error={confirmReset.error} />
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="password">Nouveau mot de passe</Label>
        <Input
          id="password"
          type="password"
          autoComplete="new-password"
          required
          minLength={12}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <p className="text-muted-foreground text-xs">12 caractères minimum.</p>
      </div>
      <Button type="submit" disabled={confirmReset.isPending}>
        {confirmReset.isPending ? "Enregistrement…" : "Réinitialiser"}
      </Button>
      <div className="text-muted-foreground text-sm">
        <Link href="/login" className="hover:text-foreground">
          Retour à la connexion
        </Link>
      </div>
    </form>
  );
}

export default function ResetPasswordPage() {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Réinitialiser le mot de passe</CardTitle>
      </CardHeader>
      <CardContent>
        <Suspense>
          <ResetPasswordForm />
        </Suspense>
      </CardContent>
    </Card>
  );
}
