import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface FooterProps {
  restoreLabel: string;
  restoreDisabled: boolean;
  saveDisabled: boolean;
  statusText: string;
  statusTone: "muted" | "error" | "success";
  onRestoreClick: () => void;
}

export function Footer({
  restoreLabel,
  restoreDisabled,
  saveDisabled,
  statusText,
  statusTone,
  onRestoreClick,
}: FooterProps) {
  return (
    <footer
      className="sticky bottom-0 z-10 border-t border-border"
      style={{ backgroundColor: "var(--hg-surface-low)" }}
    >
      <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 px-4 py-2.5">
        <Button
          id="btn-restore"
          type="button"
          variant="secondary"
          disabled={restoreDisabled}
          onClick={onRestoreClick}
        >
          {restoreLabel}
        </Button>

        <div className="flex items-center gap-3">
          <span
            id="status-caption"
            role="status"
            aria-live="polite"
            data-tone={statusTone}
            className={cn(
              "text-xs",
              statusTone === "error" && "font-medium text-[var(--hg-error)]",
              statusTone === "success" && "font-medium text-[var(--hg-accent-ink)]",
              statusTone === "muted" && "text-muted-foreground",
            )}
          >
            {statusText}
          </span>
          <Button id="btn-save" type="submit" form="hullguard-form" disabled={saveDisabled}>
            Save
          </Button>
        </div>
      </div>
    </footer>
  );
}
