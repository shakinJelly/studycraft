import type { RuntimeCapabilities, RuntimeSurface } from "./types";

export interface RuntimeHost {
  surface: RuntimeSurface;
  capabilities: RuntimeCapabilities;
}

const BROWSER_CAPABILITIES: RuntimeCapabilities = {
  can_export_diagnostics: false,
  can_open_logs: false,
  can_pick_folder: false,
  can_restart_engine: false,
};

export function toRuntimeSurface(surface: string | null | undefined): RuntimeSurface {
  void surface;
  return "browser";
}

export function createRuntimeHost(
  surface: RuntimeSurface,
  capabilities?: Partial<RuntimeCapabilities> | null,
): RuntimeHost {
  return {
    surface,
    capabilities: { ...BROWSER_CAPABILITIES, ...(capabilities ?? {}) },
  };
}
