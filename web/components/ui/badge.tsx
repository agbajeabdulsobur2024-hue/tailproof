import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

/**
 * Light-theme classification chips: tinted, light background, dark
 * text, pill shape. Colour never carries meaning alone — every chip
 * also carries its word. Variant NAMES are unchanged (default /
 * accent / warn / danger / info / muted / outline / violet /
 * verified) so existing call sites keep working; only the rendering
 * changed.
 *
 * Mapping to the classification tints: `accent` is EXACT (amber
 * tint); `warn` is PARTIAL (same amber tint); `info` is OBSERVED
 * (blue tint); `verified` is VERIFIED (green tint); `violet` is
 * INFERRED (violet tint); `muted` / `default` are UNKNOWN /
 * neutral; `danger` is an actual failure (red tint, never UNKNOWN).
 * VERIFIED means the evidence was checked against its stated source
 * and methodology — NOT that the broader interpretation or
 * conclusion is guaranteed true.
 */
const badgeVariants = cva(
  "inline-flex items-center rounded-full border px-2 py-px font-mono text-[10px] uppercase leading-4 tracking-[0.08em] whitespace-nowrap",
  {
    variants: {
      variant: {
        default: "border-line bg-surface-3 text-fg-muted",
        accent: "border-[#fde68a] bg-[#fffbeb] text-[#92400e]",
        warn: "border-[#fde68a] bg-[#fffbeb] text-[#92400e]",
        danger: "border-[#fecaca] bg-[#fef2f2] text-[#dc2626]",
        info: "border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]",
        muted: "border-line bg-[#f5f5f4] text-[#57534e]",
        outline: "border-line-strong bg-surface text-fg-muted",
        violet: "border-[#ddd6fe] bg-[#f5f3ff] text-[#5b21b6]",
        verified: "border-[#a7f3d0] bg-[#ecfdf5] text-[#065f46]",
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
