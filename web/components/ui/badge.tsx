import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

/**
 * Terminal tags (terminal.html §2 `.tag`): square, hairline, mono,
 * uppercase. Colour never carries meaning alone — every tag also
 * carries its word. Variant NAMES are unchanged (default / accent /
 * warn / danger / info / muted / outline); only the rendering is
 * Terminal. Amber only for `accent` (EXACT); PARTIAL is `warn`;
 * UNKNOWN is grey (`muted`) — never red. VERIFIED is `verified`:
 * the existing semantic success/verified token (founder decision,
 * 4 Dec 2026 — --color-verified aliases --color-ok; no new green,
 * no hardcoded hex). VERIFIED means the evidence was checked
 * against its stated source and methodology — NOT that the broader
 * interpretation or conclusion is guaranteed true.
 */
const badgeVariants = cva(
  "inline-flex items-center border px-1.5 py-px font-mono text-[10px] uppercase leading-4 tracking-[0.08em] whitespace-nowrap",
  {
    variants: {
      variant: {
        default: "border-line-hard text-fg-muted",
        accent: "border-accent-dim text-accent",
        warn: "border-warn text-warn",
        danger: "border-danger text-danger",
        info: "border-info text-info",
        muted: "border-line text-fg-faint",
        outline: "border-line-strong text-fg-muted",
        violet: "border-violet text-violet",
        verified: "border-verified text-verified",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}

export { Badge, badgeVariants };
