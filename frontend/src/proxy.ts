import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// `proxy.ts` remplace `middleware.ts` depuis Next.js 16 (meme mecanisme,
// nouveau nom — cf. node_modules/next/dist/docs .../proxy.md).
//
// Garde-fou grossier, pas une verification de session complete : seule la
// **presence** du cookie `access_token` est testee, jamais sa validite (le
// JWT n'est jamais decode ici). Verifier la signature dupliquerait la
// logique d'authentification du backend cote frontend, ce que
// `12-frontend-web.md#principes` interdit explicitement ("aucune logique
// metier n'est dupliquee cote frontend : le backend reste la seule source
// de verite"). Un cookie present mais expire/invalide produit un 401 sur le
// premier appel API du client, gere par `useSession` (redirection cote
// composant) — cette double couche est volontaire, pas redondante : le
// proxy evite un flash de contenu protege avant meme le premier rendu, le
// hook gere le cas ou la session expire pendant la navigation.
const PUBLIC_PATHS = [
  "/login",
  "/register",
  "/forgot-password",
  "/reset-password",
];

const SESSION_COOKIE = "access_token";

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;

  const isPublic = PUBLIC_PATHS.some(
    (path) => pathname === path || pathname.startsWith(`${path}/`),
  );
  if (isPublic) {
    return NextResponse.next();
  }

  if (!request.cookies.has(SESSION_COOKIE)) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("next", pathname);
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    // Exclut les assets Next internes et `/api/*` : ce dernier est reecrit
    // vers le backend (`next.config.ts`) et ne doit jamais recevoir une
    // redirection HTML — le backend gere deja son propre 401 homogene.
    "/((?!_next/static|_next/image|favicon.ico|api/).*)",
  ],
};
