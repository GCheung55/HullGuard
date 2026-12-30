import { Button } from "@/components/ui/button";
import type { HostContext } from "@/lib/orcaBridge";
import { AlertTriangle, Info, Lock } from "lucide-react";

export interface BannerNotice {
  variant: "caution" | "error";
  text: string;
}

export interface BannersProps {
  schemaFatalMessage: string | null;
  hostContext: HostContext;
  migrationBanner: BannerNotice | null;
  showUndoBanner: boolean;
  inactiveNotice: string | null;
  onUndoRestore: () => void;
}

export function Banners({
  schemaFatalMessage,
  hostContext,
  migrationBanner,
  showUndoBanner,
  inactiveNotice,
  onUndoRestore,
}: BannersProps) {
  return (
    <section
      id="banners-region"
      aria-label="Status notices"
      aria-live="polite"
      className="flex flex-col gap-2"
    >
      {schemaFatalMessage ? (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-md border border-[var(--hg-error)] border-l-[3px] px-3 py-2 text-xs text-[var(--hg-error)]"
          style={{ backgroundColor: "var(--hg-error-bg)" }}
        >
          <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>{schemaFatalMessage}</span>
        </div>
      ) : (
        <>
          {hostContext.readOnly ? (
            <div className="flex items-start gap-2 rounded-md border border-border bg-muted px-3 py-2 text-xs text-foreground">
              <Lock aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <span>
                Read-only system preset — settings are view-only. Save a custom user preset in
                OrcaSlicer to edit HullGuard overrides.
              </span>
            </div>
          ) : hostContext.scope === "preset" ? (
            <div className="flex items-start gap-2 rounded-md border border-border bg-muted px-3 py-2 text-xs text-foreground">
              <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <span>
                Editing preset-specific overrides — changes apply only to this preset. Click Reset
                Preset Override to inherit global plugin settings.
              </span>
            </div>
          ) : null}

          {migrationBanner ? (
            <div
              className={
                migrationBanner.variant === "error"
                  ? "flex items-start gap-2 rounded-md border border-[var(--hg-error)] border-l-[3px] px-3 py-2 text-xs text-[var(--hg-error)]"
                  : "flex items-start gap-2 rounded-md border border-[var(--hg-caution-accent)] border-l-[3px] px-3 py-2 text-xs"
              }
              style={{
                backgroundColor:
                  migrationBanner.variant === "error"
                    ? "var(--hg-error-bg)"
                    : "var(--hg-caution-bg)",
                color:
                  migrationBanner.variant === "error" ? "var(--hg-error)" : "var(--hg-caution-ink)",
              }}
            >
              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <span>{migrationBanner.text}</span>
            </div>
          ) : null}

          {showUndoBanner && !hostContext.readOnly ? (
            <div className="flex items-center justify-between gap-3 rounded-md border border-border bg-muted px-3 py-2 text-xs text-foreground">
              <div className="flex items-start gap-2">
                <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                <span>Defaults loaded — click Save to apply.</span>
              </div>
              <Button id="btn-undo-restore" variant="ghost" size="sm" onClick={onUndoRestore}>
                Undo
              </Button>
            </div>
          ) : null}

          {inactiveNotice ? (
            <div className="flex items-start gap-2 rounded-md border border-border bg-muted px-3 py-2 text-xs text-foreground">
              <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <span>{inactiveNotice}</span>
            </div>
          ) : null}
        </>
      )}
    </section>
  );
}
