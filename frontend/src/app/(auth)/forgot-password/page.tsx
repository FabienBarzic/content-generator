"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { FormError } from "@/components/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { authApi } from "@/lib/api/auth";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");

  const requestReset = useMutation({
    mutationFn: authApi.requestPasswordReset,
  });

  if (requestReset.isSuccess) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Vérifiez votre boîte mail</CardTitle>
        </CardHeader>
        <CardContent className="text-muted-foreground text-sm">
          Si un compte existe pour cette adresse, un email avec les instructions
          de réinitialisation vient de vous être envoyé.
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Mot de passe oublié</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            requestReset.mutate({ email });
          }}
        >
          <FormError error={requestReset.error} />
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
          <Button type="submit" disabled={requestReset.isPending}>
            {requestReset.isPending ? "Envoi…" : "Envoyer le lien"}
          </Button>
          <div className="text-muted-foreground text-sm">
            <Link href="/login" className="hover:text-foreground">
              Retour à la connexion
            </Link>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
