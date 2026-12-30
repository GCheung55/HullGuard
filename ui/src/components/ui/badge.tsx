import { cn } from "@/lib/utils";
import { type VariantProps, cva } from "class-variance-authority";
import type * as React from "react";

const badgeVariants = cva(
  "inline-flex items-center whitespace-nowrap rounded-lg border px-2 py-0.5 text-[11px] font-medium leading-tight",
  {
    variants: {
      variant: {
        default: "border-border bg-muted text-foreground",
        customized:
          "border-[var(--hg-accent-ink)] bg-[var(--hg-accent-tint)] text-[var(--hg-accent-ink)]",
        error: "border-[var(--hg-error)] bg-[var(--hg-error-bg)] text-[var(--hg-error)]",
        caution:
          "border-[var(--hg-caution-accent)] bg-[var(--hg-caution-badge-bg)] text-[var(--hg-caution-badge-fg)] font-semibold tracking-wide",
        preview:
          "border-[var(--hg-caution-accent)] bg-[var(--hg-caution-bg)] text-[var(--hg-caution-ink)]",
        flow: "border-border bg-muted font-mono text-foreground",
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

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { badgeVariants };
