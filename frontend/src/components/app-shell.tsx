"use client";

import {
  BarChart3,
  Calendar,
  ClipboardCheck,
  Coins,
  History,
  LayoutDashboard,
  LogOut,
  Settings,
} from "lucide-react";

import { NavLink } from "@/components/nav-link";
import { Button } from "@/components/ui/button";
import { useLogout } from "@/hooks/use-logout";
import type { Profile } from "@/lib/api/profile";

const NAV_ITEMS = [
  { href: "/", label: "Tableau de bord", icon: LayoutDashboard },
  { href: "/review", label: "Revue humaine", icon: ClipboardCheck },
  { href: "/calendar", label: "Calendrier éditorial", icon: Calendar },
  { href: "/performance", label: "Performance", icon: BarChart3 },
  { href: "/llm-costs", label: "Coûts LLM", icon: Coins },
  { href: "/post-mortem", label: "Post-mortem", icon: History },
  { href: "/settings", label: "Paramètres", icon: Settings },
];

/**
 * Coquille de navigation partagée par tous les écrans authentifiés — un
 * seul point d'ajout d'écran (`17-pratiques-ingenierie.md#composants-pour-eviter-la-duplication-de-comportement`).
 */
export function AppShell({
  profile,
  children,
}: {
  profile: Profile;
  children: React.ReactNode;
}) {
  const logout = useLogout();

  return (
    <div className="flex min-h-full flex-1">
      <aside className="border-border bg-card flex w-60 shrink-0 flex-col border-r px-3 py-4">
        <div className="px-2 pb-4 text-sm font-semibold">
          Contenu marketing IA
        </div>
        <nav className="flex flex-1 flex-col gap-1">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => (
            <NavLink key={href} href={href} className="flex items-center gap-2">
              <Icon className="size-4" />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="border-border border-t pt-3">
          <p className="text-muted-foreground truncate px-2 pb-2 text-xs">
            {profile.email}
          </p>
          <Button
            variant="ghost"
            size="sm"
            className="w-full justify-start gap-2"
            onClick={() => logout.mutate()}
            disabled={logout.isPending}
          >
            <LogOut className="size-4" />
            Déconnexion
          </Button>
        </div>
      </aside>
      <main className="flex-1 overflow-y-auto px-8 py-6">{children}</main>
    </div>
  );
}
