import type { FieldSpec, UiSchema } from "./schema";

export interface MigrationBanner {
  variant: "caution";
  text: string;
}

export interface MigrationResult {
  values: Record<string, unknown>;
  loadedErrors: Record<string, string>;
  dirty: boolean;
  migrationBanner: MigrationBanner | null;
}

export interface ValidationResult {
  fieldErrors: Record<string, string>;
  crossFieldErrors: Record<string, string>;
  allErrors: Record<string, string>;
  totalErrors: number;
  advancedErrors: number;
}

const INT_RE = /^[+-]?\d+$/;

export function isPlainObject(val: unknown): val is Record<string, unknown> {
  return typeof val === "object" && val !== null && !Array.isArray(val);
}

export function cloneValue<T>(val: T): T {
  return (Array.isArray(val) ? val.slice() : val) as T;
}

export function valuesEqual(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i += 1) {
      if (a[i] !== b[i]) return false;
    }
    return true;
  }
  return a === b;
}

export function parseStringListText(text: unknown): string[] {
  return String(text ?? "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

export function formatBound(field: Pick<FieldSpec, "name">, val: unknown): string {
  if (field.name === "solid_flow_mult" && typeof val === "number") {
    return val.toFixed(2);
  }
  return String(val);
}

export function formatDefaultValue(field: FieldSpec): string {
  if (field.kind === "bool") {
    return field.default ? "true" : "false";
  }
  if (field.kind === "int") {
    return String(field.default);
  }
  if (field.kind === "float") {
    if (field.name === "solid_flow_mult") {
      return Number(field.default).toFixed(2);
    }
    return Number.isInteger(field.default)
      ? Number(field.default).toFixed(1)
      : String(field.default);
  }
  if (field.kind === "str_list") {
    return Array.isArray(field.default) ? field.default.join(", ") : String(field.default);
  }
  return String(field.default);
}

export function formatFlowReliefBadge(rawVal: unknown, hasLoadedError = false): string {
  if (hasLoadedError) {
    return "invalid";
  }
  const flowStr = String(rawVal == null ? "" : rawVal).trim();
  const flowVal = flowStr ? Number(flowStr) : Number.NaN;
  if (!flowStr || !Number.isFinite(flowVal)) {
    return "invalid";
  }
  const pct = Math.round((flowVal - 1.0) * 100);
  return `${pct === 0 ? "0" : String(pct)}% flow`;
}

export function isExpectedLoadedType(field: FieldSpec, val: unknown): boolean {
  if (field.kind === "bool") return typeof val === "boolean";
  if (field.kind === "int") return typeof val === "number" && Number.isSafeInteger(val);
  if (field.kind === "float") return typeof val === "number" && Number.isFinite(val);
  if (field.kind === "enum") return typeof val === "string";
  if (field.kind === "str_list") {
    return (
      Array.isArray(val) &&
      val.every(
        (item) => typeof item === "string" && item.trim().length > 0 && item === item.trim(),
      )
    );
  }
  return false;
}

function formatUnexpectedTypeError(field: FieldSpec, loadedVal: unknown): string {
  const actualType = Array.isArray(loadedVal) ? "array" : typeof loadedVal;
  return `Loaded value has unexpected type (expected ${field.kind}, got ${actualType}). Edit or restore defaults to fix.`;
}

export function detectWrongLoadedTypes(
  schema: UiSchema,
  configObj: Record<string, unknown>,
): Record<string, string> {
  const errors: Record<string, string> = Object.create(null) as Record<string, string>;
  for (const field of schema.fields) {
    if (!Object.hasOwn(configObj, field.name)) {
      continue;
    }
    const loadedVal = configObj[field.name];
    if (!isExpectedLoadedType(field, loadedVal)) {
      errors[field.name] = formatUnexpectedTypeError(field, loadedVal);
    }
  }
  return errors;
}

export function migrateLoadedConfig(
  schema: UiSchema,
  fieldByName: Record<string, FieldSpec>,
  rawPayload: unknown,
): MigrationResult {
  let sourceObj: Record<string, unknown>;
  let migrationBanner: MigrationBanner | null = null;
  const loadedErrors: Record<string, string> = Object.create(null) as Record<string, string>;
  const values: Record<string, unknown> = Object.create(null) as Record<string, unknown>;
  let dirty = false;

  if (rawPayload == null || rawPayload === "") {
    sourceObj = {};
  } else if (typeof rawPayload === "string") {
    const trimmedPayload = rawPayload.trim();
    if (!trimmedPayload) {
      sourceObj = {};
    } else {
      try {
        const decoded: unknown = JSON.parse(trimmedPayload);
        if (isPlainObject(decoded)) {
          sourceObj = decoded;
        } else {
          sourceObj = {};
          dirty = true;
          migrationBanner = {
            variant: "caution",
            text: "Recovered from non-object saved configuration — loaded defaults. Click Save to overwrite.",
          };
        }
      } catch {
        sourceObj = {};
        dirty = true;
        migrationBanner = {
          variant: "caution",
          text: "Recovered from malformed saved JSON configuration — loaded defaults. Click Save to overwrite.",
        };
      }
    }
  } else if (isPlainObject(rawPayload)) {
    sourceObj = rawPayload;
  } else {
    sourceObj = {};
    dirty = true;
    migrationBanner = {
      variant: "caution",
      text: "Recovered from non-object saved configuration — loaded defaults. Click Save to overwrite.",
    };
  }

  const working: Record<string, unknown> = { ...sourceObj };
  const foldedDisabled = working.enable_flow_attenuation === false;
  if (foldedDisabled) {
    working.enabled = false;
  }

  const strippedKeys: string[] = [];
  for (const key of Object.keys(working)) {
    if (!Object.hasOwn(fieldByName, key)) {
      strippedKeys.push(key);
      delete working[key];
    }
  }
  strippedKeys.sort();

  if (strippedKeys.length > 0) {
    dirty = true;
    let notice = `Migrated legacy or unrecognized config key(s): removed ${strippedKeys.join(", ")}.`;
    if (foldedDisabled) {
      notice += " Folded enable_flow_attenuation: false -> enabled: false.";
    }
    notice += " Click Save to persist cleaned settings.";
    migrationBanner = { variant: "caution", text: notice };
  }

  for (const field of schema.fields) {
    if (!Object.hasOwn(working, field.name)) {
      values[field.name] = cloneValue(field.default);
      continue;
    }
    const loadedVal = working[field.name];
    if (!isExpectedLoadedType(field, loadedVal)) {
      loadedErrors[field.name] = formatUnexpectedTypeError(field, loadedVal);
      if (field.kind === "str_list") {
        values[field.name] = Array.isArray(loadedVal)
          ? loadedVal.map(String).join("\n")
          : String(loadedVal);
      } else {
        values[field.name] = loadedVal;
      }
    } else {
      values[field.name] = cloneValue(loadedVal);
    }
  }

  return { values, loadedErrors, dirty, migrationBanner };
}

export function validateField(
  field: FieldSpec,
  rawVal: unknown,
  loadedErrors?: Record<string, string>,
): string | null {
  const loadedErr = loadedErrors?.[field.name];
  if (loadedErr) {
    return loadedErr;
  }
  if (field.kind === "bool") {
    if (typeof rawVal !== "boolean") {
      return "Must be true or false.";
    }
    return null;
  }
  if (field.kind === "int") {
    const intStr =
      typeof rawVal === "number" ? String(rawVal) : String(rawVal == null ? "" : rawVal).trim();
    const minVal = field.min_val ?? Number.MIN_SAFE_INTEGER;
    const maxVal = field.max_val ?? Number.MAX_SAFE_INTEGER;
    if (!intStr || !INT_RE.test(intStr)) {
      return `Must be a whole number between ${minVal} and ${maxVal}.`;
    }
    const intNum = Number(intStr);
    if (!Number.isSafeInteger(intNum) || intNum < minVal || intNum > maxVal) {
      return `Must be between ${minVal} and ${maxVal}.`;
    }
    return null;
  }
  if (field.kind === "float") {
    const fltStr =
      typeof rawVal === "number" ? String(rawVal) : String(rawVal == null ? "" : rawVal).trim();
    const minVal = field.min_val ?? Number.NEGATIVE_INFINITY;
    const maxVal = field.max_val ?? Number.POSITIVE_INFINITY;
    const minLabel = formatBound(field, minVal);
    const maxLabel = formatBound(field, maxVal);
    if (!fltStr) {
      return `Must be a number between ${minLabel} and ${maxLabel}.`;
    }
    const fltNum = Number(fltStr);
    if (!Number.isFinite(fltNum) || fltNum < minVal || fltNum > maxVal) {
      return `Must be between ${minLabel} and ${maxLabel}.`;
    }
    return null;
  }
  if (field.kind === "enum") {
    const choices = Array.isArray(field.choices) ? field.choices : [];
    for (const choice of choices) {
      if (choice.value === rawVal) {
        return null;
      }
    }
    return "Select a valid option.";
  }
  if (field.kind === "str_list") {
    const items = Array.isArray(rawVal) ? rawVal : parseStringListText(rawVal);
    if (!field.allow_empty && items.length === 0) {
      return "Must contain at least one entry.";
    }
    return null;
  }
  return "Unsupported field kind.";
}

function computeCrossFieldErrors(
  schema: UiSchema,
  values: Record<string, unknown>,
  loadedErrors?: Record<string, string>,
): Record<string, string> {
  const errs: Record<string, string> = Object.create(null) as Record<string, string>;
  if (!Array.isArray(schema.cross_field_rules)) {
    return errs;
  }

  for (const rule of schema.cross_field_rules) {
    if (rule.rule !== "disjoint_casefold" || rule.fields.length !== 2) {
      continue;
    }
    const nameA = rule.fields[0];
    const nameB = rule.fields[1];
    if (!nameA || !nameB) {
      continue;
    }
    if (loadedErrors?.[nameA] || loadedErrors?.[nameB]) {
      continue;
    }
    const listA = Array.isArray(values[nameA]) ? values[nameA] : parseStringListText(values[nameA]);
    const listB = Array.isArray(values[nameB]) ? values[nameB] : parseStringListText(values[nameB]);

    const seenA: Record<string, string> = Object.create(null) as Record<string, string>;
    for (const itemA of listA) {
      const trimmedA = String(itemA).trim();
      if (trimmedA) {
        seenA[trimmedA.toLowerCase()] = trimmedA;
      }
    }

    const overlaps: string[] = [];
    const seenOverlap: Record<string, boolean> = Object.create(null) as Record<string, boolean>;
    for (const itemB of listB) {
      const trimmedB = String(itemB).trim();
      const lowB = trimmedB.toLowerCase();
      if (trimmedB && Object.hasOwn(seenA, lowB) && !seenOverlap[lowB]) {
        seenOverlap[lowB] = true;
        overlaps.push(trimmedB);
      }
    }

    if (overlaps.length > 0) {
      const msg = `Target and excluded lists must not overlap (${overlaps.sort().join(", ")}).`;
      errs[nameA] = msg;
      errs[nameB] = msg;
    }
  }

  return errs;
}

export function validateAllFields(
  schema: UiSchema,
  values: Record<string, unknown>,
  loadedErrors?: Record<string, string>,
): ValidationResult {
  const fieldErrors: Record<string, string> = Object.create(null) as Record<string, string>;
  const allErrors: Record<string, string> = Object.create(null) as Record<string, string>;

  for (const field of schema.fields) {
    const err = validateField(field, values[field.name], loadedErrors);
    if (err) {
      fieldErrors[field.name] = err;
      allErrors[field.name] = err;
    }
  }

  const crossFieldErrors = computeCrossFieldErrors(schema, values, loadedErrors);
  for (const [name, err] of Object.entries(crossFieldErrors)) {
    if (!allErrors[name]) {
      allErrors[name] = err;
    }
  }

  let totalErrors = 0;
  let advancedErrors = 0;
  for (const field of schema.fields) {
    if (allErrors[field.name]) {
      totalErrors += 1;
      if (field.tier === "advanced") {
        advancedErrors += 1;
      }
    }
  }

  return {
    fieldErrors,
    crossFieldErrors,
    allErrors,
    totalErrors,
    advancedErrors,
  };
}

function coerceForCompare(
  field: FieldSpec,
  rawVal: unknown,
  loadedErrors?: Record<string, string>,
): unknown {
  if (loadedErrors?.[field.name]) return "__invalid__";
  if (field.kind === "bool") return rawVal;
  if (field.kind === "int") {
    const sInt = String(rawVal ?? "").trim();
    return INT_RE.test(sInt) ? Number(sInt) : rawVal;
  }
  if (field.kind === "float") {
    const sFlt = String(rawVal ?? "").trim();
    const nFlt = sFlt ? Number(sFlt) : Number.NaN;
    return Number.isFinite(nFlt) ? nFlt : rawVal;
  }
  if (field.kind === "str_list") {
    return Array.isArray(rawVal) ? rawVal : parseStringListText(rawVal);
  }
  return rawVal;
}

export function countAdvancedCustomized(
  schema: UiSchema,
  values: Record<string, unknown>,
  loadedErrors?: Record<string, string>,
): number {
  let count = 0;
  for (const field of schema.fields) {
    if (field.tier !== "advanced") {
      continue;
    }
    if (!valuesEqual(coerceForCompare(field, values[field.name], loadedErrors), field.default)) {
      count += 1;
    }
  }
  return count;
}

export function buildSavePayload(
  schema: UiSchema,
  values: Record<string, unknown>,
): Record<string, unknown> {
  const payload: Record<string, unknown> = {};
  for (const field of schema.fields) {
    const raw = values[field.name];
    if (field.kind === "bool") {
      payload[field.name] = Boolean(raw);
    } else if (field.kind === "int" || field.kind === "float") {
      payload[field.name] = Number(String(raw ?? "").trim());
    } else if (field.kind === "enum") {
      payload[field.name] = String(raw ?? "");
    } else if (field.kind === "str_list") {
      payload[field.name] = Array.isArray(raw) ? raw.slice() : parseStringListText(raw);
    }
  }
  return payload;
}
