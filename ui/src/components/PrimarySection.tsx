import { FieldRow } from "@/components/FieldRow";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import type { FieldSpec } from "@/lib/schema";
import { formatFlowReliefBadge } from "@/lib/validation";

export interface PrimarySectionProps {
  fields: FieldSpec[];
  values: Record<string, unknown>;
  loadedErrors: Record<string, string>;
  errors: Record<string, string>;
  disabled: boolean;
  sliderValue: number;
  onFieldChange: (name: string, nextValue: unknown) => void;
  onFlowSliderChange: (nextVal: number) => void;
}

export function PrimarySection({
  fields,
  values,
  loadedErrors,
  errors,
  disabled,
  sliderValue,
  onFieldChange,
  onFlowSliderChange,
}: PrimarySectionProps) {
  return (
    <section aria-labelledby="primary-heading" className="rounded-lg border border-border bg-card">
      <div className="border-b border-border px-4 py-3">
        <h2 id="primary-heading" className="text-xs font-semibold tracking-tight text-foreground">
          Primary Tuning
        </h2>
        <p className="mt-0.5 text-[11px] text-muted-foreground">
          Everyday settings adjusted between test prints.
        </p>
      </div>

      <div id="primary-fields" className="divide-y divide-border px-4">
        {fields.map((field) => {
          const error = errors[field.name] ?? null;
          const descId = `desc-${field.name}`;
          const errId = `err-${field.name}`;
          const describedBy = error ? `${descId} ${errId}` : descId;
          const fieldId = `field-${field.name}`;
          const rawVal = values[field.name];

          if (field.kind === "bool") {
            const checked = !loadedErrors[field.name] && Boolean(rawVal);
            return (
              <FieldRow key={field.name} field={field} error={error}>
                <Switch
                  id={fieldId}
                  checked={checked}
                  disabled={disabled}
                  aria-describedby={describedBy}
                  aria-invalid={error ? "true" : undefined}
                  onCheckedChange={(nextChecked) => onFieldChange(field.name, nextChecked)}
                />
              </FieldRow>
            );
          }

          if (field.name === "solid_flow_mult") {
            const textVal = rawVal == null ? "" : String(rawVal);
            const minVal = field.min_val ?? 0.75;
            const maxVal = field.max_val ?? 1.0;
            const step = field.step ?? 0.01;
            const badgeText = formatFlowReliefBadge(rawVal, Boolean(loadedErrors[field.name]));
            const clampedSlider = Math.min(maxVal, Math.max(minVal, sliderValue));

            return (
              <FieldRow key={field.name} field={field} error={error} layout="stack">
                <div className="flex items-center gap-3 pt-1">
                  <div className="flex-1">
                    <Slider
                      value={[clampedSlider]}
                      min={minVal}
                      max={maxVal}
                      step={step}
                      disabled={disabled}
                      thumbId={`slider-${field.name}`}
                      thumbAriaLabelledBy={`label-${field.name}`}
                      thumbAriaDescribedBy={describedBy}
                      onValueChange={(vals) => {
                        const first = vals[0];
                        if (typeof first === "number" && Number.isFinite(first)) {
                          onFlowSliderChange(first);
                        }
                      }}
                    />
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <Input
                      id={fieldId}
                      name={field.name}
                      type="text"
                      inputMode="decimal"
                      autoCorrect="off"
                      autoCapitalize="none"
                      spellCheck={false}
                      disabled={disabled}
                      value={textVal}
                      aria-describedby={describedBy}
                      aria-invalid={error ? "true" : undefined}
                      className="w-20 text-right"
                      onChange={(e) => onFieldChange(field.name, e.target.value)}
                    />
                    <Badge variant="flow" className="hg-flow-badge min-w-[74px] justify-center">
                      {badgeText}
                    </Badge>
                  </div>
                </div>
              </FieldRow>
            );
          }

          return (
            <FieldRow key={field.name} field={field} error={error}>
              <Input
                id={fieldId}
                name={field.name}
                type="text"
                inputMode={field.kind === "int" ? "numeric" : "decimal"}
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                disabled={disabled}
                value={rawVal == null ? "" : String(rawVal)}
                aria-describedby={describedBy}
                aria-invalid={error ? "true" : undefined}
                className="w-24 text-right"
                onChange={(e) => onFieldChange(field.name, e.target.value)}
              />
            </FieldRow>
          );
        })}
      </div>
    </section>
  );
}
