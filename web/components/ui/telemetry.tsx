"use client";

import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import { Check, Copy } from "lucide-react";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/* -------------------------------------------------------------------------- */
/* 1. Button (8px radius, crisp 2px accent focus ring, zero glow)             */
/* -------------------------------------------------------------------------- */
const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-[var(--radius-control)] text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:pointer-events-none disabled:opacity-50 cursor-pointer",
  {
    variants: {
      variant: {
        primary: "bg-accent text-white hover:bg-accent-hover",
        secondary:
          "border border-border bg-ground text-ink hover:bg-surface hover:border-border-strong",
        surface:
          "border border-border bg-surface text-ink hover:bg-surface-hover hover:border-border-strong",
        ghost: "text-muted hover:bg-surface hover:text-ink",
      },
      size: {
        sm: "h-8 px-3 text-xs",
        md: "h-9 px-3.5 text-sm",
        lg: "h-10 px-4 text-sm",
        icon: "h-9 w-9",
      },
    },
    defaultVariants: {
      variant: "secondary",
      size: "md",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp
        ref={ref}
        className={cn(buttonVariants({ variant, size }), className)}
        {...props}
      />
    );
  }
);
Button.displayName = "Button";

/* -------------------------------------------------------------------------- */
/* 2. ClassificationPill (Pill radius, word always carries meaning)           */
/* -------------------------------------------------------------------------- */
const chipVariants = cva(
  "inline-flex items-center gap-1.5 rounded-[var(--radius-chip)] border px-2.5 py-1 font-mono text-[11px] font-medium uppercase tracking-wider leading-none select-none",
  {
    variants: {
      tone: {
        exact:
          "bg-chip-exact-bg text-chip-exact-text border-chip-exact-border",
        partial:
          "bg-chip-partial-bg text-chip-partial-text border-chip-partial-border",
        neutral:
          "bg-chip-neutral-bg text-chip-neutral-text border-chip-neutral-border",
        alert:
          "bg-chip-alert-bg text-chip-alert-text border-chip-alert-border",
        accent:
          "bg-accent-tint text-accent border-accent/25",
      },
    },
    defaultVariants: {
      tone: "neutral",
    },
  }
);

export interface ClassificationPillProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof chipVariants> {
  label: string;
}

export function ClassificationPill({
  label,
  tone,
  className,
  ...props
}: ClassificationPillProps) {
  return (
    <span className={cn(chipVariants({ tone }), className)} {...props}>
      {label}
    </span>
  );
}

/* -------------------------------------------------------------------------- */
/* 3. SurfaceCard (12px radius, #F8F8F7 section fill, #E7E5E4 hairline)       */
/* -------------------------------------------------------------------------- */
export function SurfaceCard({
  className,
  children,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-[var(--radius-card)] border border-border bg-surface p-4 sm:p-5",
        className
      )}
      {...props}
    >
      {children}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* 4. CopyHashPill (One-click copy with tactile checkmark confirmation)       */
/* -------------------------------------------------------------------------- */
export function CopyHashPill({
  value,
  shortValue,
  prefix,
  className,
}: {
  value: string;
  shortValue?: string;
  prefix?: string;
  className?: string;
}) {
  const [copied, setCopied] = React.useState(false);

  const onCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard fallback silent
    }
  };

  return (
    <button
      type="button"
      onClick={onCopy}
      title={`Copy ${prefix ? `${prefix}: ` : ""}${value}`}
      className={cn(
        "group inline-flex items-center gap-1.5 rounded-[var(--radius-control)] border border-border bg-surface px-2.5 py-1 font-mono text-xs text-muted transition-colors hover:border-border-strong hover:bg-surface-hover hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent cursor-pointer",
        className
      )}
    >
      {prefix && <span className="text-faint">{prefix}</span>}
      <span className="tabular-data truncate max-w-[160px] sm:max-w-none">
        {shortValue ?? value}
      </span>
      {copied ? (
        <Check className="h-3.5 w-3.5 shrink-0 text-chip-exact-text" aria-hidden="true" />
      ) : (
        <Copy className="h-3.5 w-3.5 shrink-0 text-dim transition-colors group-hover:text-ink" aria-hidden="true" />
      )}
    </button>
  );
}

/* -------------------------------------------------------------------------- */
/* 5. EyebrowLabel (Consistent 11px uppercase section label)                  */
/* -------------------------------------------------------------------------- */
export function EyebrowLabel({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-faint",
        className
      )}
    >
      {children}
    </div>
  );
}
