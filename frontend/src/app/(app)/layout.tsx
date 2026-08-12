"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { AppShell } from "@/components/app-shell";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/hooks/use-session";

/**
 * Coquille des écrans authentifiés : verifie la session (`useSession`) et
 * redirige vers `/login` ou `/onboarding` selon l'état du profil. `proxy.ts`
 * fait déjà un premier filtre grossier par présence de cookie ; ce layout
 * gère le cas où le cookie est présent mais invalide/expiré, ainsi que la
 * redirection fonctionnelle vers l'onboarding tant qu'il n'est pas complet
 * (`13-auth-multi-tenant.md#inscription-onboarding`).
 */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { data: profile, isPending, isError } = useSession();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (isError) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
      return;
    }
    if (!profile) return;

    const onOnboarding = pathname === "/onboarding";
    if (!profile.onboarding_complete && !onOnboarding) {
      router.replace("/onboarding");
    } else if (profile.onboarding_complete && onOnboarding) {
      router.replace("/");
    }
  }, [isError, profile, pathname, router]);

  if (isPending || isError || !profile) {
    return (
      <div className="flex min-h-full flex-1 items-center justify-center">
        <Skeleton className="h-8 w-48" />
      </div>
    );
  }

  // L'onboarding gère sa propre mise en page pleine largeur, sans la
  // navigation laterale (pas encore pertinente avant sa completion).
  if (pathname === "/onboarding") {
    return <>{children}</>;
  }

  return <AppShell profile={profile}>{children}</AppShell>;
}
