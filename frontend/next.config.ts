import type { NextConfig } from "next";

// Architecture "meme origine, routage par chemin" (jalon 10,
// specs/coherence-log.md) : le frontend et le backend partagent une seule
// origine du point de vue du navigateur, `/api/*` etant proxie vers le
// backend. Ce choix preserve la politique de cookies `SameSite=Strict` deja
// en place et auditee (`13-auth-multi-tenant.md#connexion`) sans avoir a
// l'affaiblir ni a introduire de middleware CORS.
//
// `BACKEND_INTERNAL_URL` pointe vers le backend joignable depuis le process
// Next.js (localhost en developpement ; adresse interne du container en
// production, cf. jalon de deploiement — la reecriture ci-dessous n'a pas a
// changer, seule la valeur de cette variable differe par environnement).
const backendInternalUrl =
  process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${backendInternalUrl}/:path*`,
      },
    ];
  },
  async headers() {
    return [
      {
        // Toutes les routes : defense en profondeur derriere la
        // sanitization deja en place a l'affichage (`react-markdown` sans
        // `rehype-raw`, aucun `dangerouslySetInnerHTML`) — pas de CSP ici,
        // qui exigerait un audit dedie des sources (fonts/styles inline de
        // Tailwind et Base UI) pour ne pas casser l'app silencieusement
        // (audit de securite, jalon 10 ; a affiner au jalon de deploiement).
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "X-Frame-Options", value: "DENY" },
        ],
      },
    ];
  },
};

export default nextConfig;
