import { describe, expect, it, vi } from "vitest";
import { createOrcaBridge, readHostContext } from "../lib/orcaBridge";

describe("createOrcaBridge", () => {
  it("wraps host window.orca API when present", () => {
    const cfgListener = vi.fn();
    const themeListener = vi.fn();
    const hostOrca = {
      getConfig: vi.fn(() => ({ solid_flow_mult: 0.85 })),
      saveConfig: vi.fn(),
      restoreDefaults: vi.fn(),
      getContext: vi.fn(() => ({ scope: "preset", readOnly: true, hasPresetOverride: true })),
      onConfig: vi.fn(),
      onTheme: vi.fn(),
    };

    const bridge = createOrcaBridge({ orca: hostOrca });
    expect(bridge.isStandalone).toBe(false);
    expect(bridge.getConfig()).toEqual({ solid_flow_mult: 0.85 });

    bridge.saveConfig({ solid_flow_mult: 0.88 });
    expect(hostOrca.saveConfig).toHaveBeenCalledWith({ solid_flow_mult: 0.88 });

    bridge.restoreDefaults();
    expect(hostOrca.restoreDefaults).toHaveBeenCalledTimes(1);

    expect(bridge.getContext()).toEqual({
      scope: "preset",
      readOnly: true,
      hasPresetOverride: true,
    });

    bridge.onConfig(cfgListener);
    expect(hostOrca.onConfig).toHaveBeenCalledWith(cfgListener);

    bridge.onTheme(themeListener);
    expect(hostOrca.onTheme).toHaveBeenCalledWith(themeListener);
  });

  it("falls back to standalone in-memory bridge seeded from preview globals", () => {
    const previewConfig = { enabled: false, solid_flow_mult: 0.82 };
    const previewContext = { scope: "preset", readOnly: false, hasPresetOverride: false };
    const bridge = createOrcaBridge({
      __HULLGUARD_PREVIEW_CONFIG__: previewConfig,
      __HULLGUARD_PREVIEW_CONTEXT__: previewContext,
    });

    expect(bridge.isStandalone).toBe(true);
    expect(bridge.getConfig()).toEqual(previewConfig);
    expect(bridge.getConfig()).not.toBe(previewConfig);
    expect(bridge.getContext()).toEqual(previewContext);

    const listener = vi.fn();
    bridge.onConfig(listener);
    expect(listener).toHaveBeenCalledTimes(1);
    expect(listener).toHaveBeenLastCalledWith(previewConfig);

    bridge.saveConfig({ enabled: true, solid_flow_mult: 0.9 });
    expect(listener).toHaveBeenCalledTimes(2);
    expect(listener).toHaveBeenLastCalledWith({ enabled: true, solid_flow_mult: 0.9 });
    expect(bridge.getConfig()).toEqual({ enabled: true, solid_flow_mult: 0.9 });
    expect(bridge.getContext()).toEqual({
      scope: "preset",
      readOnly: false,
      hasPresetOverride: true,
    });

    bridge.restoreDefaults();
    expect(listener).toHaveBeenCalledTimes(3);
    expect(listener).toHaveBeenLastCalledWith({});
    expect(bridge.getConfig()).toEqual({});
    expect(bridge.getContext()).toEqual({
      scope: "preset",
      readOnly: false,
      hasPresetOverride: false,
    });
  });

  it("keeps default global context and empty store when preview globals are missing or invalid", () => {
    const bridge = createOrcaBridge({
      __HULLGUARD_PREVIEW_CONFIG__: "invalid",
      __HULLGUARD_PREVIEW_CONTEXT__: 123,
    });

    expect(bridge.isStandalone).toBe(true);
    expect(bridge.getConfig()).toEqual({});
    expect(bridge.getContext()).toEqual({
      scope: "global",
      readOnly: false,
      hasPresetOverride: false,
    });

    bridge.saveConfig({ propagate_layers: 3 });
    expect(bridge.getContext()).toEqual({
      scope: "global",
      readOnly: false,
      hasPresetOverride: false,
    });

    bridge.restoreDefaults();
    expect(bridge.getConfig()).toEqual({});
    expect(bridge.getContext()).toEqual({
      scope: "global",
      readOnly: false,
      hasPresetOverride: false,
    });
  });

  it("normalizes non-string scope in preview context to global default", () => {
    const bridge = createOrcaBridge({
      __HULLGUARD_PREVIEW_CONTEXT__: {
        scope: 123,
        readOnly: true,
        hasPresetOverride: true,
      },
    });
    expect(bridge.getContext()).toEqual({
      scope: "global",
      readOnly: true,
      hasPresetOverride: true,
    });
  });

  it("resolves default window when hostWindow argument is omitted", () => {
    const standalone = createOrcaBridge();
    expect(standalone.isStandalone).toBe(true);
    expect(standalone.getConfig()).toEqual({});
    expect(standalone.getContext()).toEqual({
      scope: "global",
      readOnly: false,
      hasPresetOverride: false,
    });

    const hostOrca = { getConfig: vi.fn(() => ({ enabled: false })) };
    vi.stubGlobal("window", { orca: hostOrca });
    try {
      const wrapped = createOrcaBridge();
      expect(wrapped.isStandalone).toBe(false);
      expect(wrapped.getConfig()).toEqual({ enabled: false });
      expect(hostOrca.getConfig).toHaveBeenCalledTimes(1);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("supports registering theme listeners in standalone mode", () => {
    const bridge = createOrcaBridge(null);
    const themeListener = vi.fn();
    expect(() => bridge.onTheme(themeListener)).not.toThrow();
  });
});

describe("readHostContext", () => {
  it("normalizes valid host context fields", () => {
    const bridge = createOrcaBridge({
      orca: {
        getContext: () => ({ scope: "preset", readOnly: 1, hasPresetOverride: 0 }),
      },
    });
    expect(readHostContext(bridge)).toEqual({
      scope: "preset",
      readOnly: true,
      hasPresetOverride: false,
    });
  });

  it("falls back to safe defaults on malformed or throwing getContext()", () => {
    const malformedBridge = createOrcaBridge({
      orca: {
        getContext: () => "bad-context",
      },
    });
    expect(readHostContext(malformedBridge)).toEqual({
      scope: "global",
      readOnly: false,
      hasPresetOverride: false,
    });

    const partialBridge = createOrcaBridge({
      orca: {
        getContext: () => ({ scope: 42, readOnly: true }),
      },
    });
    expect(readHostContext(partialBridge)).toEqual({
      scope: "global",
      readOnly: true,
      hasPresetOverride: false,
    });

    const throwingBridge = createOrcaBridge({
      orca: {
        getContext: () => {
          throw new Error("boom");
        },
      },
    });
    expect(readHostContext(throwingBridge)).toEqual({
      scope: "global",
      readOnly: false,
      hasPresetOverride: false,
    });

    expect(readHostContext(null)).toEqual({
      scope: "global",
      readOnly: false,
      hasPresetOverride: false,
    });
  });
});
