export type FieldKind = "bool" | "int" | "float" | "enum" | "str_list";

export interface FieldChoice {
  value: string;
  label: string;
}

export interface FieldSpec {
  name: string;
  tier: "primary" | "advanced" | string;
  group: string;
  label: string;
  description: string;
  caution: string | null;
  kind: FieldKind;
  default: boolean | number | string | string[];
  step?: number;
  min_val?: number;
  max_val?: number;
  allow_empty?: boolean;
  choices?: FieldChoice[];
}

export interface CrossFieldRule {
  rule: "disjoint_casefold";
  fields: string[];
}

export interface UiSchema {
  schema_version: 1;
  fields: FieldSpec[];
  cross_field_rules?: CrossFieldRule[];
  deprecated_keys?: string[];
}

export type SchemaParseResult =
  | {
      schema: UiSchema;
      fieldByName: Record<string, FieldSpec>;
      error: null;
    }
  | {
      schema: null;
      fieldByName: Record<string, FieldSpec>;
      error: string;
    };

const SUPPORTED_KINDS = new Set<string>(["bool", "int", "float", "enum", "str_list"]);
const SUPPORTED_RULES = new Set<string>(["disjoint_casefold"]);

function isRecord(val: unknown): val is Record<string, unknown> {
  return typeof val === "object" && val !== null && !Array.isArray(val);
}

export function parseUiSchema(rawJson: string): SchemaParseResult {
  const fieldByName: Record<string, FieldSpec> = Object.create(null) as Record<string, FieldSpec>;

  let parsed: unknown;
  try {
    parsed = JSON.parse(rawJson);
  } catch {
    return {
      schema: null,
      fieldByName,
      error: "Failed to parse embedded configuration schema.",
    };
  }

  if (!isRecord(parsed) || parsed.schema_version !== 1 || !Array.isArray(parsed.fields)) {
    return {
      schema: null,
      fieldByName,
      error: "Unsupported or malformed configuration schema version.",
    };
  }

  for (const field of parsed.fields) {
    if (
      !isRecord(field) ||
      typeof field.name !== "string" ||
      typeof field.kind !== "string" ||
      !SUPPORTED_KINDS.has(field.kind)
    ) {
      return {
        schema: null,
        fieldByName,
        error: "Unsupported field kind in configuration schema.",
      };
    }
    fieldByName[field.name] = field as unknown as FieldSpec;
  }

  const rules = Array.isArray(parsed.cross_field_rules) ? parsed.cross_field_rules : [];
  for (const rule of rules) {
    if (
      !isRecord(rule) ||
      typeof rule.rule !== "string" ||
      !SUPPORTED_RULES.has(rule.rule) ||
      !Array.isArray(rule.fields)
    ) {
      return {
        schema: null,
        fieldByName,
        error: "Unsupported cross-field validation rule in configuration schema.",
      };
    }
  }

  return {
    schema: parsed as unknown as UiSchema,
    fieldByName,
    error: null,
  };
}

export function readSchemaFromDocument(doc: Document = document): SchemaParseResult {
  const scriptEl = doc.getElementById("hullguard-schema");
  if (!scriptEl) {
    return {
      schema: null,
      fieldByName: Object.create(null) as Record<string, FieldSpec>,
      error: "Embedded configuration schema is missing.",
    };
  }
  return parseUiSchema(scriptEl.textContent ?? "");
}
