import type { FieldSpec } from "@/lib/schema";
import { cn } from "@/lib/utils";
import { formatDefaultValue } from "@/lib/validation";
import type * as React from "react";

export interface FieldRowProps {
  field: FieldSpec;
  error: string | null;
  layout?: "split" | "stack";
  compact?: boolean;
  children: React.ReactNode;
}

export function FieldRow({
  field,
  error,
  layout = "split",
  compact = false,
  children,
}: FieldRowProps) {
  const fieldId = `field-${field.name}`;
  const descId = `desc-${field.name}`;
  const errId = `err-${field.name}`;

  const info = (
    <div className="flex min-w-0 flex-1 flex-col gap-1">
      <div className="hg-label-row flex flex-wrap items-center gap-1.5">
        <label
          id={`label-${field.name}`}
          htmlFor={fieldId}
          className="text-xs font-semibold leading-snug text-foreground"
        >
          {field.label}
        </label>
        <code className="hg-code rounded-sm border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] leading-none text-muted-foreground">
          {field.name}
        </code>
        <span
          className="hg-default-badge inline-flex items-center whitespace-nowrap rounded-sm border px-1.5 py-0.5 font-mono text-[10px] font-medium leading-none"
          data-default-for={field.name}
          style={{
            backgroundColor: "var(--hg-default-badge-bg)",
            borderColor: "var(--hg-default-badge-border)",
            color: "var(--hg-default-badge-fg)",
          }}
        >
          {`default: ${formatDefaultValue(field)}`}
        </span>
      </div>
      <p id={descId} className="text-[11px] leading-relaxed text-muted-foreground">
        {field.description}
      </p>
    </div>
  );

  return (
    <div className={cn("flex flex-col gap-1.5", compact ? "py-2.5" : "py-3")}>
      {layout === "split" ? (
        <div className="flex items-start justify-between gap-4">
          {info}
          <div className="flex shrink-0 items-center justify-end">{children}</div>
        </div>
      ) : (
        <>
          {info}
          {children}
        </>
      )}
      <p
        id={errId}
        role="alert"
        hidden={!error}
        className={cn(
          "text-[11px] font-medium leading-snug text-[var(--hg-error)]",
          !error && "hidden",
        )}
      >
        {error ?? ""}
      </p>
    </div>
  );
}
