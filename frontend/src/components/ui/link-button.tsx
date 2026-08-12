import Link from "next/link";
import type { ComponentProps } from "react";

import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Lien stylé comme un bouton. Base UI expose un `render` prop plutôt que le
 * `asChild` de Radix (`node_modules/@base-ui/react/internals/types.d.ts`) —
 * plutôt que composer `render={<Link .../>}` à chaque appel, ce wrapper
 * applique directement `buttonVariants` sur un `<Link>`
 * (`17-pratiques-ingenierie.md#wrapper-des-composants-externes`).
 */
export function LinkButton({
  className,
  variant,
  size,
  ...props
}: ComponentProps<typeof Link> & Parameters<typeof buttonVariants>[0]) {
  return (
    <Link
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  );
}
