import { AdvancedSection } from "@/components/AdvancedSection";
import { type BannerNotice, Banners } from "@/components/Banners";
import { BrandIcon } from "@/components/BrandIcon";
import { Footer } from "@/components/Footer";
import { PrimarySection } from "@/components/PrimarySection";
import { Badge } from "@/components/ui/badge";
import { type HostContext, createOrcaBridge, readHostContext } from "@/lib/orcaBridge";
import { type FieldSpec, type UiSchema, readSchemaFromDocument } from "@/lib/schema";
import {
  buildSavePayload,
  cloneValue,
  countAdvancedCustomized,
  migrateLoadedConfig,
  validateAllFields,
} from "@/lib/validation";
import { type FormEvent, type KeyboardEvent, useEffect, useMemo, useReducer, useRef } from "react";
import { flushSync } from "react-dom";

interface StatusOverride {
  text: string;
  tone: "muted" | "error" | "success";
}

interface UndoState {
  snapshot: Record<string, unknown>;
  loadedErrorsCopy: Record<string, string>;
}

interface AppState {
  values: Record<string, unknown>;
  loadedErrors: Record<string, string>;
  dirty: boolean;
  saving: boolean;
  statusOverride: StatusOverride | null;
  migrationBanner: BannerNotice | null;
  undoState: UndoState | null;
  hostContext: HostContext;
  advancedOpen: boolean;
  lastValidFlowMult: number;
}

type Action =
  | {
      type: "LOAD_PAYLOAD";
      schema: UiSchema;
      fieldByName: Record<string, FieldSpec>;
      payload: unknown;
      hostContext: HostContext;
      preserveSavedStatus: boolean;
    }
  | { type: "SET_FIELD"; name: string; value: unknown; minFlow?: number; maxFlow?: number }
  | { type: "SET_FLOW_SLIDER"; value: number }
  | { type: "SET_ADVANCED_OPEN"; open: boolean }
  | { type: "RESTORE_IN_MEMORY"; schema: UiSchema }
  | { type: "UNDO_RESTORE" }
  | { type: "SET_SAVING" }
  | { type: "SAVE_SUCCESS"; hostContext: HostContext }
  | { type: "SAVE_ERROR"; message: string }
  | { type: "RESET_SUCCESS"; hostContext: HostContext }
  | { type: "RESET_ERROR"; message: string };

const INITIAL_HOST_CONTEXT: HostContext = {
  scope: "global",
  readOnly: false,
  hasPresetOverride: false,
};

function computeClampedFlow(
  values: Record<string, unknown>,
  loadedErrors: Record<string, string>,
  fallback: number,
  minFlow = 0.75,
  maxFlow = 1.0,
): number {
  if (loadedErrors.solid_flow_mult) {
    return fallback;
  }
  const raw = values.solid_flow_mult;
  const parsed = Number(String(raw ?? "").trim());
  if (String(raw ?? "").trim() && Number.isFinite(parsed)) {
    return Math.min(maxFlow, Math.max(minFlow, parsed));
  }
  return fallback;
}

function formatFlowTextFromNumber(val: number): string {
  const numStr = String(val);
  const dotIdx = numStr.indexOf(".");
  if (dotIdx === -1 || numStr.length - dotIdx - 1 < 2) {
    return val.toFixed(2);
  }
  return numStr;
}

function createInitialState(schema: UiSchema | null): AppState {
  const values: Record<string, unknown> = Object.create(null) as Record<string, unknown>;
  if (schema) {
    for (const field of schema.fields) {
      values[field.name] = cloneValue(field.default);
    }
  }
  const flowSpec = schema?.fields.find((f) => f.name === "solid_flow_mult");
  const defaultFlow = typeof flowSpec?.default === "number" ? flowSpec.default : 0.9;

  return {
    values,
    loadedErrors: Object.create(null) as Record<string, string>,
    dirty: false,
    saving: false,
    statusOverride: null,
    migrationBanner: null,
    undoState: null,
    hostContext: INITIAL_HOST_CONTEXT,
    advancedOpen: false,
    lastValidFlowMult: defaultFlow,
  };
}

function reducer(state: AppState, action: Action): AppState {
  switch (action.type) {
    case "LOAD_PAYLOAD": {
      const migrated = migrateLoadedConfig(action.schema, action.fieldByName, action.payload);
      const nextValues: Record<string, unknown> = { ...migrated.values };
      const flowSpec = action.fieldByName.solid_flow_mult;
      if (
        !migrated.loadedErrors.solid_flow_mult &&
        typeof nextValues.solid_flow_mult === "number" &&
        Number.isFinite(nextValues.solid_flow_mult)
      ) {
        nextValues.solid_flow_mult = formatFlowTextFromNumber(nextValues.solid_flow_mult);
      }

      const validation = validateAllFields(action.schema, nextValues, migrated.loadedErrors);
      const nextFlow = computeClampedFlow(
        nextValues,
        migrated.loadedErrors,
        state.lastValidFlowMult,
        flowSpec?.min_val ?? 0.75,
        flowSpec?.max_val ?? 1.0,
      );

      return {
        ...state,
        values: nextValues,
        loadedErrors: migrated.loadedErrors,
        dirty: migrated.dirty,
        saving: false,
        migrationBanner: migrated.migrationBanner,
        undoState: null,
        hostContext: action.hostContext,
        advancedOpen: validation.advancedErrors > 0 ? true : state.advancedOpen,
        lastValidFlowMult: nextFlow,
        statusOverride: action.preserveSavedStatus ? { text: "Saved", tone: "success" } : null,
      };
    }

    case "SET_FIELD": {
      if (state.hostContext.readOnly) {
        return state;
      }
      const nextLoadedErrors: Record<string, string> = { ...state.loadedErrors };
      delete nextLoadedErrors[action.name];
      const nextValues: Record<string, unknown> = { ...state.values, [action.name]: action.value };

      let nextFlow = state.lastValidFlowMult;
      if (action.name === "solid_flow_mult") {
        const trimmed = String(action.value ?? "").trim();
        const parsed = trimmed ? Number(trimmed) : Number.NaN;
        const minFlow = action.minFlow ?? 0.75;
        const maxFlow = action.maxFlow ?? 1.0;
        if (Number.isFinite(parsed) && parsed >= minFlow && parsed <= maxFlow) {
          nextFlow = parsed;
        }
      }

      return {
        ...state,
        values: nextValues,
        loadedErrors: nextLoadedErrors,
        dirty: true,
        statusOverride: null,
        undoState: null,
        lastValidFlowMult: nextFlow,
      };
    }

    case "SET_FLOW_SLIDER": {
      if (state.hostContext.readOnly) {
        return state;
      }
      const nextLoadedErrors: Record<string, string> = { ...state.loadedErrors };
      delete nextLoadedErrors.solid_flow_mult;
      return {
        ...state,
        values: { ...state.values, solid_flow_mult: action.value.toFixed(2) },
        loadedErrors: nextLoadedErrors,
        dirty: true,
        statusOverride: null,
        undoState: null,
        lastValidFlowMult: action.value,
      };
    }

    case "SET_ADVANCED_OPEN":
      return { ...state, advancedOpen: action.open };

    case "RESTORE_IN_MEMORY": {
      const snapshot: Record<string, unknown> = Object.create(null) as Record<string, unknown>;
      for (const [key, val] of Object.entries(state.values)) {
        snapshot[key] = cloneValue(val);
      }
      const defaults: Record<string, unknown> = Object.create(null) as Record<string, unknown>;
      for (const field of action.schema.fields) {
        if (field.name === "solid_flow_mult" && typeof field.default === "number") {
          defaults[field.name] = formatFlowTextFromNumber(field.default);
        } else {
          defaults[field.name] = cloneValue(field.default);
        }
      }
      const flowSpec = action.schema.fields.find((f) => f.name === "solid_flow_mult");
      const defaultFlow = typeof flowSpec?.default === "number" ? flowSpec.default : 0.9;

      return {
        ...state,
        values: defaults,
        loadedErrors: Object.create(null) as Record<string, string>,
        undoState: {
          snapshot,
          loadedErrorsCopy: { ...state.loadedErrors },
        },
        dirty: true,
        statusOverride: null,
        lastValidFlowMult: defaultFlow,
      };
    }

    case "UNDO_RESTORE": {
      if (!state.undoState) {
        return state;
      }
      const restored: Record<string, unknown> = Object.create(null) as Record<string, unknown>;
      for (const [key, val] of Object.entries(state.undoState.snapshot)) {
        restored[key] = cloneValue(val);
      }
      const nextFlow = computeClampedFlow(
        restored,
        state.undoState.loadedErrorsCopy,
        state.lastValidFlowMult,
      );
      return {
        ...state,
        values: restored,
        loadedErrors: { ...state.undoState.loadedErrorsCopy },
        undoState: null,
        dirty: true,
        statusOverride: null,
        lastValidFlowMult: nextFlow,
      };
    }

    case "SET_SAVING":
      return { ...state, saving: true, statusOverride: null };

    case "SAVE_SUCCESS":
      return {
        ...state,
        saving: false,
        dirty: false,
        undoState: null,
        migrationBanner: null,
        hostContext: action.hostContext,
        statusOverride: { text: "Saved", tone: "success" },
      };

    case "SAVE_ERROR":
      return {
        ...state,
        saving: false,
        statusOverride: { text: `Save failed: ${action.message}`, tone: "error" },
        migrationBanner: {
          variant: "error",
          text: `Failed to save configuration: ${action.message}`,
        },
      };

    case "RESET_SUCCESS":
      return {
        ...state,
        saving: false,
        dirty: false,
        undoState: null,
        migrationBanner: null,
        hostContext: action.hostContext,
        statusOverride: { text: "Preset override reset", tone: "success" },
      };

    case "RESET_ERROR":
      return {
        ...state,
        saving: false,
        statusOverride: { text: `Reset failed: ${action.message}`, tone: "error" },
        migrationBanner: {
          variant: "error",
          text: `Failed to reset preset override: ${action.message}`,
        },
      };
  }
}

export function App() {
  const schemaResult = useMemo(() => readSchemaFromDocument(), []);
  const schema = schemaResult.schema;
  const schemaFatalMessage = schemaResult.error;
  const [state, dispatch] = useReducer(reducer, schema, createInitialState);

  const bridgeRef = useRef<ReturnType<typeof createOrcaBridge> | null>(null);
  const savingRef = useRef(false);
  const subscribedRef = useRef(false);

  savingRef.current = state.saving;

  useEffect(() => {
    if (!schema || subscribedRef.current) {
      return;
    }
    subscribedRef.current = true;

    const bridge = createOrcaBridge();
    bridgeRef.current = bridge;

    bridge.onTheme((theme) => {
      if (theme === "dark" || theme === "light") {
        document.documentElement.setAttribute("data-orca-theme", theme);
      }
    });

    let isMountedEffect = true;
    let configDelivered = false;
    bridge.onConfig((cfgPayload) => {
      const wasInitial = !configDelivered;
      configDelivered = true;
      const wasSaving = savingRef.current;
      const apply = () =>
        dispatch({
          type: "LOAD_PAYLOAD",
          schema,
          fieldByName: schemaResult.fieldByName,
          payload: cfgPayload,
          hostContext: readHostContext(bridge),
          preserveSavedStatus: wasSaving,
        });
      if (!isMountedEffect && !wasInitial) {
        flushSync(apply);
      } else {
        apply();
      }
    });

    if (!configDelivered) {
      dispatch({
        type: "LOAD_PAYLOAD",
        schema,
        fieldByName: schemaResult.fieldByName,
        payload: bridge.getConfig(),
        hostContext: readHostContext(bridge),
        preserveSavedStatus: false,
      });
    }
    isMountedEffect = false;
  }, [schema, schemaResult.fieldByName]);

  const primaryFields = useMemo(
    () => (schema ? schema.fields.filter((f) => f.tier === "primary") : []),
    [schema],
  );
  const advancedFields = useMemo(
    () => (schema ? schema.fields.filter((f) => f.tier !== "primary") : []),
    [schema],
  );

  const validation = useMemo(
    () =>
      schema
        ? validateAllFields(schema, state.values, state.loadedErrors)
        : {
            fieldErrors: {},
            crossFieldErrors: {},
            allErrors: {},
            totalErrors: 0,
            advancedErrors: 0,
          },
    [schema, state.values, state.loadedErrors],
  );

  const customizedCount = useMemo(
    () => (schema ? countAdvancedCustomized(schema, state.values, state.loadedErrors) : 0),
    [schema, state.values, state.loadedErrors],
  );

  const controlsDisabled = Boolean(state.hostContext.readOnly || state.saving);
  const saveDisabled = Boolean(
    schemaFatalMessage || state.hostContext.readOnly || state.saving || validation.totalErrors > 0,
  );
  const restoreDisabled = Boolean(
    schemaFatalMessage ||
      state.hostContext.readOnly ||
      state.saving ||
      (state.hostContext.scope === "preset" && !state.hostContext.hasPresetOverride),
  );

  const isStandalone = bridgeRef.current?.isStandalone ?? true;
  const scopeBadgeText = state.hostContext.readOnly
    ? "Read-Only Preset"
    : state.hostContext.scope === "preset"
      ? "Preset Override"
      : isStandalone
        ? "Standalone Preview Mode"
        : "Plugins Dialog";
  const scopeBadgeVariant =
    !state.hostContext.readOnly && state.hostContext.scope !== "preset" && isStandalone
      ? "preview"
      : "default";

  const restoreLabel =
    state.hostContext.scope === "preset" ? "Reset Preset Override" : "Restore Defaults";

  let inactiveNotice: string | null = null;
  if (!state.loadedErrors.enabled && state.values.enabled === false) {
    inactiveNotice =
      "HullGuard is currently disabled (enabled = false) — slicing will pass G-code through unchanged.";
  } else if (!state.loadedErrors.solid_flow_mult) {
    const mult = Number(String(state.values.solid_flow_mult ?? "").trim());
    if (Number.isFinite(mult) && mult === 1.0) {
      inactiveNotice =
        "Flow multiplier is 1.00 — slicing will pass G-code through with zero flow attenuation.";
    }
  }

  let statusText: string;
  let statusTone: "muted" | "error" | "success";
  if (schemaFatalMessage) {
    statusText = "Configuration unavailable";
    statusTone = "error";
  } else if (state.statusOverride) {
    statusText = state.statusOverride.text;
    statusTone = state.statusOverride.tone;
  } else if (state.hostContext.readOnly) {
    statusText = "Read-only preset";
    statusTone = "muted";
  } else if (state.saving) {
    statusText = "Saving...";
    statusTone = "muted";
  } else if (validation.totalErrors > 0) {
    statusText = `Fix ${validation.totalErrors} ${
      validation.totalErrors === 1 ? "validation error" : "validation errors"
    } to save`;
    statusTone = "error";
  } else if (state.dirty) {
    statusText = "Unsaved changes";
    statusTone = "muted";
  } else {
    statusText = "All changes saved";
    statusTone = "muted";
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const bridge = bridgeRef.current;
    if (!schema || !bridge || saveDisabled) {
      return;
    }

    const payload = buildSavePayload(schema, state.values);
    dispatch({ type: "SET_SAVING" });

    const onSuccess = () => {
      dispatch({ type: "SAVE_SUCCESS", hostContext: readHostContext(bridge) });
    };
    const onError = (err: unknown) => {
      const msg =
        err instanceof Error && err.message ? err.message : String(err ?? "Unknown host error");
      dispatch({ type: "SAVE_ERROR", message: msg });
    };

    try {
      const res = bridge.saveConfig(payload);
      if (res && typeof (res as PromiseLike<unknown>).then === "function") {
        void (res as PromiseLike<unknown>).then(onSuccess, onError);
      } else {
        onSuccess();
      }
    } catch (err) {
      onError(err);
    }
  };

  const handleRestore = () => {
    const bridge = bridgeRef.current;
    if (!schema || !bridge || restoreDisabled) {
      return;
    }

    if (state.hostContext.scope === "preset") {
      dispatch({ type: "SET_SAVING" });
      const onSuccess = () => {
        dispatch({ type: "RESET_SUCCESS", hostContext: readHostContext(bridge) });
      };
      const onError = (err: unknown) => {
        const msg =
          err instanceof Error && err.message ? err.message : String(err ?? "Unknown host error");
        dispatch({ type: "RESET_ERROR", message: msg });
      };
      try {
        const res = bridge.restoreDefaults();
        if (res && typeof (res as PromiseLike<unknown>).then === "function") {
          void (res as PromiseLike<unknown>).then(onSuccess, onError);
        } else {
          onSuccess();
        }
      } catch (err) {
        onError(err);
      }
      return;
    }

    dispatch({ type: "RESTORE_IN_MEMORY", schema });
  };

  const handleFormKeyDown = (event: KeyboardEvent<HTMLFormElement>) => {
    if (event.nativeEvent.isComposing) {
      return;
    }
    const target = event.target as HTMLElement | null;
    if (event.key === "Enter" && target?.tagName !== "TEXTAREA" && saveDisabled) {
      event.preventDefault();
    }
  };

  const flowSpec = schemaResult.fieldByName.solid_flow_mult;

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header
        className="border-b border-border"
        style={{ backgroundColor: "var(--hg-surface-low)" }}
      >
        <div className="mx-auto flex max-w-3xl items-start justify-between gap-4 px-4 py-3.5">
          <div className="hg-header-brand flex items-start gap-3">
            <BrandIcon />
            <div>
              <h1 className="text-sm font-semibold tracking-tight text-foreground">
                HullGuard Configuration
              </h1>
              <p className="mt-0.5 text-[11px] leading-snug text-muted-foreground">
                Attenuate internal solid-infill flow on sparse-to-solid transition layers to reduce
                the Benchy hull line.
              </p>
            </div>
          </div>
          <Badge id="badge-scope" variant={scopeBadgeVariant}>
            {scopeBadgeText}
          </Badge>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-4 px-4 py-4">
        <Banners
          schemaFatalMessage={schemaFatalMessage}
          hostContext={state.hostContext}
          migrationBanner={state.migrationBanner}
          showUndoBanner={Boolean(state.undoState)}
          inactiveNotice={inactiveNotice}
          onUndoRestore={() => dispatch({ type: "UNDO_RESTORE" })}
        />

        {schema ? (
          <form
            id="hullguard-form"
            noValidate
            onSubmit={handleSubmit}
            onKeyDown={handleFormKeyDown}
            className="flex flex-col gap-4"
          >
            <PrimarySection
              fields={primaryFields}
              values={state.values}
              loadedErrors={state.loadedErrors}
              errors={validation.allErrors}
              disabled={controlsDisabled}
              sliderValue={state.lastValidFlowMult}
              onFieldChange={(name, value) =>
                dispatch({
                  type: "SET_FIELD",
                  name,
                  value,
                  minFlow: flowSpec?.min_val,
                  maxFlow: flowSpec?.max_val,
                })
              }
              onFlowSliderChange={(value) => dispatch({ type: "SET_FLOW_SLIDER", value })}
            />

            <AdvancedSection
              fields={advancedFields}
              values={state.values}
              loadedErrors={state.loadedErrors}
              errors={validation.allErrors}
              disabled={controlsDisabled}
              open={state.advancedOpen}
              customizedCount={customizedCount}
              errorCount={validation.advancedErrors}
              onOpenChange={(open) => dispatch({ type: "SET_ADVANCED_OPEN", open })}
              onFieldChange={(name, value) => dispatch({ type: "SET_FIELD", name, value })}
            />
          </form>
        ) : null}
      </main>

      <Footer
        restoreLabel={restoreLabel}
        restoreDisabled={restoreDisabled}
        saveDisabled={saveDisabled}
        statusText={statusText}
        statusTone={statusTone}
        onRestoreClick={handleRestore}
      />
    </div>
  );
}
