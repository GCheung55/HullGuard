import { describe, expect, it } from "vitest";
import { parseUiSchema, readSchemaFromDocument } from "../lib/schema";

const VALID_SCHEMA = {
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
      name: "target_solid_types",
      tier: "advanced",
      group: "Expert / Caution",
      label: "Target solid feature types",
      description: "Target.",
      caution: "Be careful.",
      kind: "str_list",
      default: ["Internal solid infill"],
      allow_empty: false,
    },
    {
      name: "excluded_surface_types",
      tier: "advanced",
      group: "Expert / Caution",
      label: "Excluded surface feature types",
      description: "Excluded.",
      caution: "Be careful.",
      kind: "str_list",
      default: ["Top surface"],
      allow_empty: true,
    },
  ],
  cross_field_rules: [
    {
      rule: "disjoint_casefold",
      fields: ["target_solid_types", "excluded_surface_types"],
    },
  ],
  deprecated_keys: ["enable_flow_attenuation"],
};

describe("parseUiSchema", () => {
  it("parses a valid v1 schema and indexes fields by name", () => {
    const result = parseUiSchema(JSON.stringify(VALID_SCHEMA));
    expect(result.error).toBeNull();
    expect(result.schema?.schema_version).toBe(1);
    expect(result.schema?.fields).toHaveLength(6);
    expect(result.fieldByName.enabled?.kind).toBe("bool");
    expect(result.fieldByName.solid_flow_mult?.min_val).toBe(0.75);
    expect(result.fieldByName.target_solid_types?.allow_empty).toBe(false);
    expect(Object.getPrototypeOf(result.fieldByName)).toBeNull();
  });

  it("allows schemas without cross_field_rules", () => {
    const withoutRules = {
      schema_version: 1,
      fields: VALID_SCHEMA.fields.slice(0, 1),
    };
    const result = parseUiSchema(JSON.stringify(withoutRules));
    expect(result.error).toBeNull();
    expect(result.schema?.fields).toHaveLength(1);
  });

  it("fails closed on malformed JSON", () => {
    const result = parseUiSchema("{not valid json");
    expect(result.schema).toBeNull();
    expect(result.error).toBe("Failed to parse embedded configuration schema.");
  });

  it("fails closed on empty string", () => {
    const result = parseUiSchema("");
    expect(result.schema).toBeNull();
    expect(result.error).toBe("Failed to parse embedded configuration schema.");
  });

  it("fails closed on non-object JSON or schema version mismatch", () => {
    for (const payload of [
      "[]",
      "null",
      JSON.stringify({ schema_version: 2, fields: [] }),
      JSON.stringify({ schema_version: 1, fields: "not-an-array" }),
    ]) {
      const result = parseUiSchema(payload);
      expect(result.schema).toBeNull();
      expect(result.error).toBe("Unsupported or malformed configuration schema version.");
    }
  });

  it("fails closed on unsupported field kind or missing field name", () => {
    const badKind = {
      schema_version: 1,
      fields: [{ name: "foo", kind: "regex" }],
    };
    expect(parseUiSchema(JSON.stringify(badKind))).toMatchObject({
      schema: null,
      error: "Unsupported field kind in configuration schema.",
    });

    const missingName = {
      schema_version: 1,
      fields: [{ kind: "bool" }],
    };
    expect(parseUiSchema(JSON.stringify(missingName))).toMatchObject({
      schema: null,
      error: "Unsupported field kind in configuration schema.",
    });
  });

  it("fails closed on unsupported cross_field_rules", () => {
    const badRule = {
      schema_version: 1,
      fields: VALID_SCHEMA.fields.slice(0, 1),
      cross_field_rules: [{ rule: "unknown_rule", fields: ["a", "b"] }],
    };
    expect(parseUiSchema(JSON.stringify(badRule))).toMatchObject({
      schema: null,
      error: "Unsupported cross-field validation rule in configuration schema.",
    });

    const badFields = {
      schema_version: 1,
      fields: VALID_SCHEMA.fields.slice(0, 1),
      cross_field_rules: [{ rule: "disjoint_casefold", fields: "not-an-array" }],
    };
    expect(parseUiSchema(JSON.stringify(badFields))).toMatchObject({
      schema: null,
      error: "Unsupported cross-field validation rule in configuration schema.",
    });
  });
});

describe("readSchemaFromDocument", () => {
  it("returns missing error when #hullguard-schema element is absent", () => {
    const fakeDoc = {
      getElementById: () => null,
    } as unknown as Document;

    const result = readSchemaFromDocument(fakeDoc);
    expect(result.schema).toBeNull();
    expect(result.error).toBe("Embedded configuration schema is missing.");
  });

  it("reads and parses #hullguard-schema textContent", () => {
    const fakeDoc = {
      getElementById: (id: string) =>
        id === "hullguard-schema" ? { textContent: JSON.stringify(VALID_SCHEMA) } : null,
    } as unknown as Document;

    const result = readSchemaFromDocument(fakeDoc);
    expect(result.error).toBeNull();
    expect(result.schema?.schema_version).toBe(1);
    expect(result.fieldByName.m82_resync_mode?.kind).toBe("enum");
  });

  it("handles null textContent by returning parse error", () => {
    const fakeDoc = {
      getElementById: () => ({ textContent: null }),
    } as unknown as Document;

    const result = readSchemaFromDocument(fakeDoc);
    expect(result.schema).toBeNull();
    expect(result.error).toBe("Failed to parse embedded configuration schema.");
  });
});
