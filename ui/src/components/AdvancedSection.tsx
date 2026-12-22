import { FieldRow } from "@/components/FieldRow";
import { Badge } from "@/components/ui/badge";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import type { FieldSpec } from "@/lib/schema";
import { cn } from "@/lib/utils";
import { ChevronDown } from "lucide-react";

const GROUP_ORDER = ["Flow & Resync", "Detection Thresholds", "Diagnostics", "Expert / Caution"];

export interface AdvancedSectionProps {
  fields: FieldSpec[];
  values: Record<string, unknown>;
  loadedErrors: Record<string, string>;
  errors: Record<string, string>;
  disabled: boolean;
  open: boolean;
  customizedCount: number;
  errorCount: number;
  onOpenChange: (open: boolean) => void;
  onFieldChange: (name: string, nextValue: unknown) => void;
}

export function AdvancedSection({
  fields,
  values,
  loadedErrors,
  errors,
  disabled,
  open,
  customizedCount,
  errorCount,
  onOpenChange,
  onFieldChange,
}: AdvancedSectionProps) {
  const grouped = new Map<string, FieldSpec[]>();
  for (const name of GROUP_ORDER) {
    grouped.set(name, []);
  }
  for (const field of fields) {
    const list = grouped.get(field.group) ?? [];
    list.push(field);
    grouped.set(field.group, list);
  }

  const renderFieldControl = (field: FieldSpec, compact: boolean) => {
    const error = errors[field.name] ?? null;
    const descId = `desc-${field.name}`;
    const errId = `err-${field.name}`;
    const describedBy = error ? `${descId} ${errId}` : descId;
    const fieldId = `field-${field.name}`;
    const rawVal = values[field.name];

    if (field.kind === "bool") {
      const checked = !loadedErrors[field.name] && Boolean(rawVal);
      return (
        <FieldRow key={field.name} field={field} error={error} compact={compact}>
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

    if (field.kind === "enum") {
      const choices = field.choices ?? [];
      const selectValue = loadedErrors[field.name] ? "" : String(rawVal ?? "");
      return (
        <FieldRow key={field.name} field={field} error={error} compact={compact}>
          <Select
            value={selectValue}
            disabled={disabled}
            onValueChange={(nextVal) => onFieldChange(field.name, nextVal)}
          >
            <SelectTrigger
              id={fieldId}
              aria-describedby={describedBy}
              aria-invalid={error ? "true" : undefined}
            >
              <SelectValue placeholder="Invalid value (choose an option)" />
            </SelectTrigger>
            <SelectContent>
              {choices.map((choice) => (
                <SelectItem key={choice.value} value={choice.value}>
                  {choice.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </FieldRow>
      );
    }

    if (field.kind === "str_list") {
      const textVal = Array.isArray(rawVal) ? rawVal.join("\n") : String(rawVal ?? "");
      return (
        <FieldRow key={field.name} field={field} error={error} layout="stack" compact={false}>
          <Textarea
            id={fieldId}
            name={field.name}
            rows={3}
            autoCorrect="off"
            autoCapitalize="none"
            spellCheck={false}
            disabled={disabled}
            value={textVal}
            aria-describedby={describedBy}
            aria-invalid={error ? "true" : undefined}
            onChange={(e) => onFieldChange(field.name, e.target.value)}
          />
        </FieldRow>
      );
    }

    return (
      <FieldRow key={field.name} field={field} error={error} compact={compact}>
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
  };

  return (
    <Collapsible
      id="advanced-details"
      open={open}
      onOpenChange={onOpenChange}
      className="rounded-lg border border-border bg-card"
    >
      <CollapsibleTrigger
        id="advanced-details-trigger"
        type="button"
        aria-expanded={open}
        className={cn(
          "flex w-full cursor-pointer items-center justify-between gap-3 rounded-lg bg-muted px-4 py-2.5 text-left outline-none transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
          open && "rounded-b-none border-b border-border",
        )}
      >
        <div className="flex items-center gap-2">
          <ChevronDown
            aria-hidden="true"
            className={cn(
              "size-4 shrink-0 text-muted-foreground transition-transform",
              open && "rotate-180",
            )}
          />
          <span className="text-xs font-semibold text-accent-foreground">
            {`Advanced Settings (${fields.length})`}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <Badge
            id="badge-advanced-errors"
            variant="error"
            hidden={errorCount === 0}
            className={cn(errorCount === 0 && "hidden")}
          >
            {errorCount === 1 ? "1 error" : `${errorCount} errors`}
          </Badge>
          <Badge
            id="badge-customized-count"
            variant="customized"
            hidden={customizedCount === 0}
            className={cn(customizedCount === 0 && "hidden")}
          >
            {`${customizedCount} customized`}
          </Badge>
        </div>
      </CollapsibleTrigger>

      <CollapsibleContent>
        <div id="advanced-groups" className="divide-y divide-border px-4 py-2">
          {GROUP_ORDER.map((groupName) => {
            const groupFields = grouped.get(groupName) ?? [];
            if (groupFields.length === 0) {
              return null;
            }

            if (groupName === "Expert / Caution") {
              return (
                <div key={groupName} className="py-3">
                  <div
                    className="flex flex-col gap-2.5 rounded-md border border-[var(--hg-caution-accent)] border-l-[3px] border-l-[var(--hg-caution-copper)] p-3"
                    style={{ backgroundColor: "var(--hg-caution-bg)" }}
                  >
                    <Badge variant="caution" className="w-fit">
                      EXPERT / CAUTION
                    </Badge>
                    <p
                      className="text-[11px] leading-relaxed"
                      style={{ color: "var(--hg-caution-ink)" }}
                    >
                      {groupFields[0]?.caution ?? ""}
                    </p>
                    <div className="flex flex-col divide-y divide-border/40">
                      {groupFields.map((field) => renderFieldControl(field, false))}
                    </div>
                  </div>
                </div>
              );
            }

            return (
              <div key={groupName} className="py-2">
                <h3 className="py-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                  {groupName}
                </h3>
                <div className="divide-y divide-border">
                  {groupFields.map((field) => renderFieldControl(field, true))}
                </div>
              </div>
            );
          })}
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}
