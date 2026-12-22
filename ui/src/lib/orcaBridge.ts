import { isPlainObject } from "./validation";

export interface HostContext {
  scope: string;
  readOnly: boolean;
  hasPresetOverride: boolean;
}

export interface OrcaHostApi {
  getConfig?: () => unknown;
  saveConfig?: (nextObj: Record<string, unknown>) => unknown;
  restoreDefaults?: () => unknown;
  getContext?: () => unknown;
  onConfig?: (cb: (cfg: unknown) => void) => unknown;
  onTheme?: (cb: (theme: unknown) => void) => unknown;
}

export interface OrcaWindowLike {
  orca?: OrcaHostApi | null;
  __HULLGUARD_PREVIEW_CONFIG__?: unknown;
  __HULLGUARD_PREVIEW_CONTEXT__?: unknown;
}

export interface OrcaBridge {
  readonly isStandalone: boolean;
  getConfig: () => unknown;
  saveConfig: (nextObj: Record<string, unknown>) => unknown;
  restoreDefaults: () => unknown;
  getContext: () => unknown;
  onConfig: (cb: (cfg: unknown) => void) => unknown;
  onTheme: (cb: (theme: unknown) => void) => unknown;
}

const DEFAULT_HOST_CONTEXT: HostContext = {
  scope: "global",
  readOnly: false,
  hasPresetOverride: false,
};

function resolveDefaultWindow(): OrcaWindowLike | null {
  if (typeof window === "undefined") {
    return null;
  }
  return window as unknown as OrcaWindowLike;
}

export function createOrcaBridge(hostWindow?: OrcaWindowLike | null): OrcaBridge {
  const win = hostWindow === undefined ? resolveDefaultWindow() : hostWindow;
  const hostOrca = win?.orca;

  if (hostOrca) {
    return {
      isStandalone: false,
      getConfig: () => hostOrca.getConfig?.(),
      saveConfig: (nextObj) => hostOrca.saveConfig?.(nextObj),
      restoreDefaults: () => hostOrca.restoreDefaults?.(),
      getContext: () => hostOrca.getContext?.(),
      onConfig: (cb) => hostOrca.onConfig?.(cb),
      onTheme: (cb) => hostOrca.onTheme?.(cb),
    };
  }

  let store: Record<string, unknown> = isPlainObject(win?.__HULLGUARD_PREVIEW_CONFIG__)
    ? { ...win.__HULLGUARD_PREVIEW_CONFIG__ }
    : {};
  const ctx: HostContext = isPlainObject(win?.__HULLGUARD_PREVIEW_CONTEXT__)
    ? {
        scope:
          typeof win.__HULLGUARD_PREVIEW_CONTEXT__.scope === "string"
            ? win.__HULLGUARD_PREVIEW_CONTEXT__.scope
            : DEFAULT_HOST_CONTEXT.scope,
        readOnly: Boolean(win.__HULLGUARD_PREVIEW_CONTEXT__.readOnly),
        hasPresetOverride: Boolean(win.__HULLGUARD_PREVIEW_CONTEXT__.hasPresetOverride),
      }
    : { ...DEFAULT_HOST_CONTEXT };
  const cfgListeners: Array<(cfg: unknown) => void> = [];
  const themeListeners: Array<(theme: unknown) => void> = [];

  return {
    isStandalone: true,
    getConfig: () => ({ ...store }),
    saveConfig: (nextObj) => {
      store = { ...nextObj };
      if (ctx.scope === "preset") {
        ctx.hasPresetOverride = true;
      }
      for (const listener of cfgListeners) {
        listener({ ...store });
      }
    },
    restoreDefaults: () => {
      store = {};
      if (ctx.scope === "preset") {
        ctx.hasPresetOverride = false;
      }
      for (const listener of cfgListeners) {
        listener({ ...store });
      }
    },
    getContext: () => ({ ...ctx }),
    onConfig: (cb) => {
      cfgListeners.push(cb);
      cb({ ...store });
    },
    onTheme: (cb) => {
      themeListeners.push(cb);
    },
  };
}

export function readHostContext(bridge: OrcaBridge | null | undefined): HostContext {
  if (bridge && typeof bridge.getContext === "function") {
    try {
      const ctx = bridge.getContext();
      if (isPlainObject(ctx)) {
        return {
          scope: typeof ctx.scope === "string" ? ctx.scope : DEFAULT_HOST_CONTEXT.scope,
          readOnly: Boolean(ctx.readOnly),
          hasPresetOverride: Boolean(ctx.hasPresetOverride),
        };
      }
    } catch {
      // Fall back to safe defaults.
    }
  }
  return { ...DEFAULT_HOST_CONTEXT };
}
