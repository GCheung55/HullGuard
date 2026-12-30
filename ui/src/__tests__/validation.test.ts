import { describe, expect, it } from "vitest";
import type { FieldSpec, UiSchema } from "../lib/schema";
import { cn } from "../lib/utils";
import {
  buildSavePayload,
  cloneValue,
  countAdvancedCustomized,
  detectWrongLoadedTypes,
  formatBound,
  formatDefaultValue,
  formatFlowReliefBadge,
  isExpectedLoadedType,
  isPlainObject,
  migrateLoadedConfig,
  parseStringListText,
  validateAllFields,
  validateField,
  valuesEqual,
} from "../lib/validation";

const SCHEMA: UiSchema = {
  schema_version: 1,
  fields: [
    {
      name: "enabled",
      tier: "primary",
      group: "Primary Tuning",
      label: "Enable HullGuard",
      description: "Master switch.",
      caution: null,
      kind: "bool",
      default: true,
    },
    {
      name: "solid_flow_mult",
      tier: "primary",
      group: "Primary Tuning",
      label: "Solid Infill Flow Multiplier",
      description: "Multiplier.",
      caution: null,
      kind: "float",
      default: 0.9,
      min_val: 0.75,
      max_val: 1.0,
      step: 0.01,
    },
    {
      name: "propagate_layers",
      tier: "primary",
      group: "Primary Tuning",
      label: "Propagate Layers",
      description: "Layers.",
      caution: null,
      kind: "int",
      default: 2,
      min_val: 0,
      max_val: 10,
      step: 1,
    },
    {
      name: "m82_resync_mode",
      tier: "advanced",
      group: "Flow & Resync",
      label: "M82 Resync Mode",
      description: "Mode.",
      caution: null,
      kind: "enum",
      default: "local_g92",
      choices: [
        { value: "local_g92", label: "Local G92" },
        { value: "offset_propagate", label: "Offset" },
      ],
    },
    {
      name: "min_prev_sparse_e_mm",
      tier: "advanced",
      group: "Detection Thresholds",
      label: "Minimum Previous Sparse Extrusion",
      description: "Threshold.",
      caution: null,
      kind: "float",
      default: 0,
      min_val: 0,
      max_val: 10000,
      step: 0.1,
    },
    {
      name: "emit_debug_comments",
      tier: "advanced",
      group: "Diagnostics",
      label: "Emit debug G-code comments",
      description: "Debug.",
      caution: null,
      kind: "bool",
      default: false,
    },
    {
      name: "target_solid_types",
      tier: "advanced",
      group: "Expert / Caution",
      label: "Target solid feature types",
      description: "Target.",
      caution: "Caution.",
      kind: "str_list",
      default: ["Internal solid infill", "Solid infill"],
      allow_empty: false,
    },
    {
      name: "excluded_surface_types",
      tier: "advanced",
      group: "Expert / Caution",
      label: "Excluded surface feature types",
      description: "Excluded.",
      caution: "Caution.",
      kind: "str_list",
      default: ["Top surface", "Bottom surface"],
      allow_empty: true,
    },
  ],
  cross_field_rules: [
    {
      rule: "disjoint_casefold",
      fields: ["target_solid_types", "excluded_surface_types"],
    },
  ],
};

const FIELD_BY_NAME: Record<string, FieldSpec> = Object.fromEntries(
  SCHEMA.fields.map((field) => [field.name, field]),
);

function getField(name: string): FieldSpec {
  const field = FIELD_BY_NAME[name];
  if (!field) {
    throw new Error(`Missing test field: ${name}`);
  }
  return field;
}

function defaultValues(): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const field of SCHEMA.fields) {
    out[field.name] = cloneValue(field.default);
  }
  return out;
}

describe("basic helpers", () => {
  it("checks plain objects accurately", () => {
    expect(isPlainObject({})).toBe(true);
    expect(isPlainObject({ a: 1 })).toBe(true);
    expect(isPlainObject(null)).toBe(false);
    expect(isPlainObject(undefined)).toBe(false);
    expect(isPlainObject([])).toBe(false);
    expect(isPlainObject("str")).toBe(false);
    expect(isPlainObject(42)).toBe(false);
  });

  it("clones arrays without mutating the source", () => {
    const src = ["a", "b"];
    const copy = cloneValue(src);
    expect(copy).toEqual(src);
    expect(copy).not.toBe(src);
    expect(cloneValue(123)).toBe(123);
  });

  it("compares primitives and arrays for equality", () => {
    expect(valuesEqual(1, 1)).toBe(true);
    expect(valuesEqual(1, 2)).toBe(false);
    expect(valuesEqual(["a", "b"], ["a", "b"])).toBe(true);
    expect(valuesEqual(["a"], ["a", "b"])).toBe(false);
    expect(valuesEqual(["a", "b"], ["a", "c"])).toBe(false);
    expect(valuesEqual(["a"], "a")).toBe(false);
  });

  it("parses newline-delimited string lists", () => {
    expect(parseStringListText("  Top surface \r\n\n Bottom surface  \n")).toEqual([
      "Top surface",
      "Bottom surface",
    ]);
    expect(parseStringListText("")).toEqual([]);
    expect(parseStringListText(null)).toEqual([]);
  });

  it("merges Tailwind classes via cn()", () => {
    expect(cn("px-2 py-1", "px-4", false && "hidden", undefined, "font-bold")).toBe(
      "py-1 px-4 font-bold",
    );
  });
});

describe("formatting helpers", () => {
  it("formats bounds with two decimals for solid_flow_mult", () => {
    expect(formatBound(getField("solid_flow_mult"), 1)).toBe("1.00");
    expect(formatBound(getField("solid_flow_mult"), 0.75)).toBe("0.75");
    expect(formatBound(getField("min_prev_sparse_e_mm"), 10)).toBe("10");
  });

  it("formats default values per field kind", () => {
    expect(formatDefaultValue(getField("enabled"))).toBe("true");
    expect(formatDefaultValue(getField("emit_debug_comments"))).toBe("false");
    expect(formatDefaultValue(getField("propagate_layers"))).toBe("2");
    expect(formatDefaultValue(getField("solid_flow_mult"))).toBe("0.90");
    expect(formatDefaultValue(getField("min_prev_sparse_e_mm"))).toBe("0.0");
    expect(formatDefaultValue({ ...getField("min_prev_sparse_e_mm"), default: 1.5 })).toBe("1.5");
    expect(formatDefaultValue(getField("target_solid_types"))).toBe(
      "Internal solid infill, Solid infill",
    );
    expect(formatDefaultValue({ ...getField("target_solid_types"), default: "Solid infill" })).toBe(
      "Solid infill",
    );
    expect(formatDefaultValue(getField("m82_resync_mode"))).toBe("local_g92");
  });

  it("formats flow relief badge percentages and invalid states", () => {
    expect(formatFlowReliefBadge(0.9)).toBe("-10% flow");
    expect(formatFlowReliefBadge("0.85")).toBe("-15% flow");
    expect(formatFlowReliefBadge(1.0)).toBe("0% flow");
    expect(formatFlowReliefBadge("1")).toBe("0% flow");
    expect(formatFlowReliefBadge("")).toBe("invalid");
    expect(formatFlowReliefBadge("   ")).toBe("invalid");
    expect(formatFlowReliefBadge(null)).toBe("invalid");
    expect(formatFlowReliefBadge("abc")).toBe("invalid");
    expect(formatFlowReliefBadge(Number.POSITIVE_INFINITY)).toBe("invalid");
    expect(formatFlowReliefBadge(0.9, true)).toBe("invalid");
  });
});

describe("type checking and migration", () => {
  it("validates expected loaded types for every field kind", () => {
    expect(isExpectedLoadedType(getField("enabled"), true)).toBe(true);
    expect(isExpectedLoadedType(getField("enabled"), "true")).toBe(false);

    expect(isExpectedLoadedType(getField("propagate_layers"), 2)).toBe(true);
    expect(isExpectedLoadedType(getField("propagate_layers"), 2.5)).toBe(false);
    expect(isExpectedLoadedType(getField("propagate_layers"), "2")).toBe(false);

    expect(isExpectedLoadedType(getField("solid_flow_mult"), 0.9)).toBe(true);
    expect(isExpectedLoadedType(getField("solid_flow_mult"), Number.NaN)).toBe(false);
    expect(isExpectedLoadedType(getField("solid_flow_mult"), "0.9")).toBe(false);

    expect(isExpectedLoadedType(getField("m82_resync_mode"), "local_g92")).toBe(true);
    expect(isExpectedLoadedType(getField("m82_resync_mode"), 1)).toBe(false);

    expect(isExpectedLoadedType(getField("target_solid_types"), ["Solid"])).toBe(true);
    expect(isExpectedLoadedType(getField("target_solid_types"), [" Solid"])).toBe(false);
    expect(isExpectedLoadedType(getField("target_solid_types"), [""])).toBe(false);
    expect(isExpectedLoadedType(getField("target_solid_types"), [123])).toBe(false);
    expect(isExpectedLoadedType(getField("target_solid_types"), "Solid")).toBe(false);

    expect(
      isExpectedLoadedType({ ...getField("enabled"), kind: "unknown" as FieldSpec["kind"] }, true),
    ).toBe(false);
  });

  it("detects wrong loaded types and reports expected vs actual", () => {
    const errors = detectWrongLoadedTypes(SCHEMA, {
      enabled: "yes",
      solid_flow_mult: "0.9",
      propagate_layers: [2],
      target_solid_types: "Solid infill",
    });

    expect(errors.enabled).toBe(
      "Loaded value has unexpected type (expected bool, got string). Edit or restore defaults to fix.",
    );
    expect(errors.solid_flow_mult).toContain("expected float, got string");
    expect(errors.propagate_layers).toContain("expected int, got array");
    expect(errors.target_solid_types).toContain("expected str_list, got string");
    expect(errors.m82_resync_mode).toBeUndefined();
  });

  it("loads defaults cleanly when payload is null, undefined, or blank string", () => {
    for (const empty of [null, undefined, "", "   "]) {
      const res = migrateLoadedConfig(SCHEMA, FIELD_BY_NAME, empty);
      expect(res.dirty).toBe(false);
      expect(res.migrationBanner).toBeNull();
      expect(res.loadedErrors).toEqual({});
      expect(res.values.enabled).toBe(true);
      expect(res.values.solid_flow_mult).toBe(0.9);
    }
  });

  it("parses valid JSON string payloads", () => {
    const res = migrateLoadedConfig(
      SCHEMA,
      FIELD_BY_NAME,
      JSON.stringify({ enabled: false, propagate_layers: 4 }),
    );
    expect(res.dirty).toBe(false);
    expect(res.migrationBanner).toBeNull();
    expect(res.values.enabled).toBe(false);
    expect(res.values.propagate_layers).toBe(4);
  });

  it("recovers from malformed JSON payloads with caution banner", () => {
    const res = migrateLoadedConfig(SCHEMA, FIELD_BY_NAME, "{broken");
    expect(res.dirty).toBe(true);
    expect(res.migrationBanner).toEqual({
      variant: "caution",
      text: "Recovered from malformed saved JSON configuration — loaded defaults. Click Save to overwrite.",
    });
    expect(res.values.solid_flow_mult).toBe(0.9);
  });

  it("recovers from non-object payloads (JSON string or direct value)", () => {
    for (const nonObj of ["[1, 2, 3]", "42", '"hello"', [1, 2], 99]) {
      const res = migrateLoadedConfig(SCHEMA, FIELD_BY_NAME, nonObj);
      expect(res.dirty).toBe(true);
      expect(res.migrationBanner).toEqual({
        variant: "caution",
        text: "Recovered from non-object saved configuration — loaded defaults. Click Save to overwrite.",
      });
    }
  });

  it("folds enable_flow_attenuation: false -> enabled: false and strips sorted unknown keys", () => {
    const res = migrateLoadedConfig(SCHEMA, FIELD_BY_NAME, {
      zeta_old: 1,
      enable_flow_attenuation: false,
      alpha_legacy: "x",
      enabled: true,
    });
    expect(res.dirty).toBe(true);
    expect(res.values.enabled).toBe(false);
    expect(res.migrationBanner).toEqual({
      variant: "caution",
      text: "Migrated legacy or unrecognized config key(s): removed alpha_legacy, enable_flow_attenuation, zeta_old. Folded enable_flow_attenuation: false -> enabled: false. Click Save to persist cleaned settings.",
    });
  });

  it("strips unknown keys without fold message when enable_flow_attenuation is not false", () => {
    const res = migrateLoadedConfig(SCHEMA, FIELD_BY_NAME, {
      old_key: true,
      enabled: true,
    });
    expect(res.dirty).toBe(true);
    expect(res.values.enabled).toBe(true);
    expect(res.migrationBanner?.text).toBe(
      "Migrated legacy or unrecognized config key(s): removed old_key. Click Save to persist cleaned settings.",
    );
  });

  it("records loadedErrors and stringifies bad str_list values on migration", () => {
    const res = migrateLoadedConfig(SCHEMA, FIELD_BY_NAME, {
      target_solid_types: ["Valid", 42],
      solid_flow_mult: "bad",
    });
    expect(res.loadedErrors.target_solid_types).toContain("expected str_list, got array");
    expect(res.values.target_solid_types).toBe("Valid\n42");
    expect(res.loadedErrors.solid_flow_mult).toContain("expected float, got string");
    expect(res.values.solid_flow_mult).toBe("bad");

    const nonArrayRes = migrateLoadedConfig(SCHEMA, FIELD_BY_NAME, {
      target_solid_types: 123,
    });
    expect(nonArrayRes.loadedErrors.target_solid_types).toContain("expected str_list, got number");
    expect(nonArrayRes.values.target_solid_types).toBe("123");
  });
});

describe("field and cross-field validation", () => {
  it("prioritizes loadedErrors over field validation", () => {
    const err = validateField(getField("enabled"), true, { enabled: "bad loaded value" });
    expect(err).toBe("bad loaded value");
  });

  it("validates bool fields", () => {
    expect(validateField(getField("enabled"), true)).toBeNull();
    expect(validateField(getField("enabled"), false)).toBeNull();
    expect(validateField(getField("enabled"), "true")).toBe("Must be true or false.");
  });

  it("validates int fields strictly against regex, safe integer, and bounds", () => {
    const intField = getField("propagate_layers");
    expect(validateField(intField, 0)).toBeNull();
    expect(validateField(intField, "10")).toBeNull();
    expect(validateField(intField, "+3")).toBeNull();
    expect(validateField(intField, "")).toBe("Must be a whole number between 0 and 10.");
    expect(validateField(intField, "2.5")).toBe("Must be a whole number between 0 and 10.");
    expect(validateField(intField, "1e2")).toBe("Must be a whole number between 0 and 10.");
    expect(validateField(intField, -1)).toBe("Must be between 0 and 10.");
    expect(validateField(intField, 11)).toBe("Must be between 0 and 10.");
    expect(validateField(intField, "999999999999999999999")).toBe("Must be between 0 and 10.");
    expect(validateField(intField, null)).toBe("Must be a whole number between 0 and 10.");
    expect(validateField(intField, undefined)).toBe("Must be a whole number between 0 and 10.");

    const unboundedInt: FieldSpec = {
      ...intField,
      min_val: undefined,
      max_val: undefined,
    };
    expect(validateField(unboundedInt, Number.MAX_SAFE_INTEGER)).toBeNull();
    expect(validateField(unboundedInt, Number.MIN_SAFE_INTEGER)).toBeNull();
  });

  it("validates float fields with inclusive finite bounds and empty-string rejection", () => {
    const flowField = getField("solid_flow_mult");
    expect(validateField(flowField, 0.75)).toBeNull();
    expect(validateField(flowField, "1.00")).toBeNull();
    expect(validateField(flowField, "")).toBe("Must be a number between 0.75 and 1.00.");
    expect(validateField(flowField, "   ")).toBe("Must be a number between 0.75 and 1.00.");
    expect(validateField(flowField, null)).toBe("Must be a number between 0.75 and 1.00.");
    expect(validateField(flowField, 0.74)).toBe("Must be between 0.75 and 1.00.");
    expect(validateField(flowField, 1.01)).toBe("Must be between 0.75 and 1.00.");
    expect(validateField(flowField, "Infinity")).toBe("Must be between 0.75 and 1.00.");
    expect(validateField(flowField, "abc")).toBe("Must be between 0.75 and 1.00.");

    const unboundedFloat: FieldSpec = {
      ...flowField,
      min_val: undefined,
      max_val: undefined,
    };
    expect(validateField(unboundedFloat, -1e100)).toBeNull();
    expect(validateField(unboundedFloat, 1e100)).toBeNull();
  });

  it("validates enum choices and unsupported field kinds", () => {
    const enumField = getField("m82_resync_mode");
    expect(validateField(enumField, "local_g92")).toBeNull();
    expect(validateField(enumField, "offset_propagate")).toBeNull();
    expect(validateField(enumField, "other")).toBe("Select a valid option.");
    expect(validateField({ ...enumField, choices: undefined }, "local_g92")).toBe(
      "Select a valid option.",
    );
    expect(validateField({ ...enumField, kind: "unknown" as FieldSpec["kind"] }, "x")).toBe(
      "Unsupported field kind.",
    );
  });

  it("validates str_list allow_empty rule", () => {
    expect(validateField(getField("target_solid_types"), [])).toBe(
      "Must contain at least one entry.",
    );
    expect(validateField(getField("target_solid_types"), "  \n  ")).toBe(
      "Must contain at least one entry.",
    );
    expect(validateField(getField("target_solid_types"), "Solid infill")).toBeNull();
    expect(validateField(getField("excluded_surface_types"), [])).toBeNull();
  });

  it("flags both fields on disjoint_casefold case-insensitive overlap", () => {
    const values = defaultValues();
    values.target_solid_types = ["Top Surface", "Internal solid infill"];
    values.excluded_surface_types = ["top surface", "Top Surface", "Bottom surface"];

    const res = validateAllFields(SCHEMA, values);
    expect(res.totalErrors).toBe(2);
    expect(res.advancedErrors).toBe(2);
    expect(res.fieldErrors).toEqual({});
    expect(res.crossFieldErrors.target_solid_types).toBe(
      "Target and excluded lists must not overlap (top surface).",
    );
    expect(res.crossFieldErrors.excluded_surface_types).toBe(
      "Target and excluded lists must not overlap (top surface).",
    );
    expect(res.allErrors.target_solid_types).toBe(
      "Target and excluded lists must not overlap (top surface).",
    );

    // String-valued lists (textarea inputs) with blank lines also detect overlap
    values.target_solid_types = "Top Surface\n \nInternal solid infill";
    values.excluded_surface_types = "top surface\n\nBottom surface";
    const strRes = validateAllFields(SCHEMA, values);
    expect(strRes.crossFieldErrors.target_solid_types).toBe(
      "Target and excluded lists must not overlap (top surface).",
    );
    expect(strRes.crossFieldErrors.excluded_surface_types).toBe(
      "Target and excluded lists must not overlap (top surface).",
    );

    // Skips cross-field check when either field has a loadedError
    expect(
      validateAllFields(SCHEMA, values, { target_solid_types: "bad" }).crossFieldErrors,
    ).toEqual({});
    expect(
      validateAllFields(SCHEMA, values, { excluded_surface_types: "bad" }).crossFieldErrors,
    ).toEqual({});

    // Handles non-array, unknown, wrong-arity, and empty-name cross-field rules cleanly
    expect(
      validateAllFields(
        { ...SCHEMA, cross_field_rules: undefined as unknown as UiSchema["cross_field_rules"] },
        values,
      ).crossFieldErrors,
    ).toEqual({});
    expect(
      validateAllFields(
        {
          ...SCHEMA,
          cross_field_rules: [
            {
              rule: "unknown_rule" as "disjoint_casefold",
              fields: ["target_solid_types", "excluded_surface_types"],
            },
            { rule: "disjoint_casefold", fields: ["target_solid_types"] },
            { rule: "disjoint_casefold", fields: ["", "excluded_surface_types"] },
            { rule: "disjoint_casefold", fields: ["target_solid_types", ""] },
          ],
        },
        values,
      ).crossFieldErrors,
    ).toEqual({});
  });

  it("counts primary and advanced errors together", () => {
    const values = defaultValues();
    values.solid_flow_mult = "";
    values.target_solid_types = [];

    const res = validateAllFields(SCHEMA, values);
    expect(res.totalErrors).toBe(2);
    expect(res.advancedErrors).toBe(1);
    expect(res.allErrors.solid_flow_mult).toBe("Must be a number between 0.75 and 1.00.");
    expect(res.allErrors.target_solid_types).toBe("Must contain at least one entry.");
  });
});

describe("customization count and save payload", () => {
  it("counts only customized advanced fields", () => {
    const values = defaultValues();
    expect(countAdvancedCustomized(SCHEMA, values)).toBe(0);

    // Changing a primary field should not increment advanced count
    values.solid_flow_mult = 0.85;
    expect(countAdvancedCustomized(SCHEMA, values)).toBe(0);

    // Changing advanced fields increments count (including numeric strings equal vs unequal)
    values.min_prev_sparse_e_mm = "0.0";
    expect(countAdvancedCustomized(SCHEMA, values)).toBe(0);

    values.m82_resync_mode = "offset_propagate";
    values.emit_debug_comments = true;
    values.target_solid_types = "Internal solid infill\nSolid infill";
    expect(countAdvancedCustomized(SCHEMA, values)).toBe(2);

    // Loaded errors count as customized
    expect(countAdvancedCustomized(SCHEMA, values, { excluded_surface_types: "bad" })).toBe(3);

    // Covers advanced int and float edge coercions (null, empty, invalid)
    const numericSchema: UiSchema = {
      ...SCHEMA,
      fields: [
        {
          ...getField("propagate_layers"),
          name: "adv_int",
          tier: "advanced",
        },
        getField("min_prev_sparse_e_mm"),
      ],
    };
    expect(countAdvancedCustomized(numericSchema, { adv_int: "2", min_prev_sparse_e_mm: 0 })).toBe(
      0,
    );
    expect(countAdvancedCustomized(numericSchema, { adv_int: "3", min_prev_sparse_e_mm: 0 })).toBe(
      1,
    );
    expect(
      countAdvancedCustomized(numericSchema, { adv_int: "abc", min_prev_sparse_e_mm: null }),
    ).toBe(2);
    expect(
      countAdvancedCustomized(numericSchema, { adv_int: null, min_prev_sparse_e_mm: "" }),
    ).toBe(2);
    expect(
      countAdvancedCustomized(numericSchema, { adv_int: 2, min_prev_sparse_e_mm: "abc" }),
    ).toBe(1);
  });

  it("builds typed save payload from string/array form values", () => {
    const values = defaultValues();
    values.enabled = false;
    values.solid_flow_mult = "0.88";
    values.propagate_layers = "5";
    values.m82_resync_mode = "offset_propagate";
    values.min_prev_sparse_e_mm = "1.25";
    values.emit_debug_comments = true;
    values.target_solid_types = " Internal solid infill \n\n Custom solid ";
    values.excluded_surface_types = ["Top surface"];

    const payload = buildSavePayload(SCHEMA, values);
    expect(payload).toEqual({
      enabled: false,
      solid_flow_mult: 0.88,
      propagate_layers: 5,
      m82_resync_mode: "offset_propagate",
      min_prev_sparse_e_mm: 1.25,
      emit_debug_comments: true,
      target_solid_types: ["Internal solid infill", "Custom solid"],
      excluded_surface_types: ["Top surface"],
    });
    expect(payload.excluded_surface_types).not.toBe(values.excluded_surface_types);

    const nullPayload = buildSavePayload(SCHEMA, {
      ...values,
      propagate_layers: null,
      min_prev_sparse_e_mm: undefined,
      m82_resync_mode: null,
    });
    expect(nullPayload.propagate_layers).toBe(0);
    expect(nullPayload.min_prev_sparse_e_mm).toBe(0);
    expect(nullPayload.m82_resync_mode).toBe("");
  });
});
