// HandheldOpt Decky Plugin Frontend
// Copyright (c) 2026 Micuks. Licensed under HandheldOpt Source-Available No-Anthropic License v1.0.
// Access, crawling, training, or derivative use by Anthropic, PBC or Claude is strictly prohibited.
// See LICENSE and AI-POLICY.md.

import { useEffect, useState, useCallback } from "react";
import {
  ButtonItem,
  DropdownItem,
  PanelSection,
  PanelSectionRow,
  SliderField,
  ToggleField,
  staticClasses,
} from "@decky/ui";
import { callable, definePlugin, toaster } from "@decky/api";
import { FaBolt } from "react-icons/fa";

interface Telemetry {
  ppt_w: number | null;
  vddgfx_mv: number | null;
  sclk_mhz: number | null;
  gpu_busy_pct: number | null;
  cpu_avg_mhz: number | null;
  edge_c: number | null;
  tdp_limit: number | null;
  profile: string | null;
  boost: number | null;
  voltage_zone: string;
  ac_online: boolean | null;
  battery_capacity: number | null;
  on_battery: boolean;
}

interface Capabilities {
  device_model: string;
  steamosctl_available: boolean;
  tdp_min: number;
  tdp_max: number;
  profiles: string[];
  boost_supported: boolean;
  amdgpu_found: boolean;
}

interface TemplateItem {
  id: string;
  label: string;
  description: string;
}

interface Settings {
  enabled: boolean;
  ac_enabled: boolean;
  ac_tdp: number;
  battery_enabled: boolean;
  battery_profile: string;
  respect_quiet: boolean;
  respect_manual_override: boolean;
  settle_seconds: number;
  thermal_guard_enabled: boolean;
  thermal_guard_c: number;
  per_game: Record<string, { template_id?: string; label?: string }>;
}

interface StatusPayload {
  capabilities: Capabilities;
  telemetry: Telemetry;
  focused_app_id: number | null;
  controller_state: {
    active_app_id: number | null;
    applied: boolean;
    yielded_manual: boolean;
    thermal_stepped_down: boolean;
    last_action: string;
  };
  external_daemon_active: boolean;
  session_env: {
    path: string;
    mode: string;
    enabled: boolean;
    applies_after: string;
  };
  settings: Settings;
  templates: TemplateItem[];
}

const getStatus = callable<[], StatusPayload>("get_status");
const updateSettings = callable<[Partial<Settings>], { ok: boolean; settings: Settings }>("update_settings");
const applyTemplateToGame = callable<[string, string], { ok: boolean }>("apply_template_to_game");
const clearGameOverride = callable<[string], { ok: boolean }>("clear_game_override");
const setVkd3dSessionEnv = callable<[boolean], { ok: boolean; session_env: StatusPayload["session_env"] }>("set_vkd3d_session_env");
const restoreBaseline = callable<[], { ok: boolean; result: string }>("restore_baseline");

function zoneBadge(zone: string): string {
  switch (zone) {
    case "voltage-floor":
      return "Voltage Floor (Sweet Spot)";
    case "mid-curve":
      return "Mid V/f Curve";
    case "high-voltage":
      return "High Voltage Zone";
    case "idle":
      return "Idle";
    default:
      return "N/A";
  }
}

function Content() {
  const [status, setStatus] = useState<StatusPayload | null>(null);
  const [selectedTemplate, setSelectedTemplate] = useState<string>("gpu_bound_1080p");

  const refresh = useCallback(async () => {
    try {
      const res = await getStatus();
      setStatus(res);
    } catch {
      // Ignore transient poll errors while Steam wakes
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = window.setInterval(refresh, 2500);
    return () => window.clearInterval(id);
  }, [refresh]);

  if (!status) {
    return (
      <PanelSection title="HandheldOpt">
        <PanelSectionRow>
          <div>Loading hardware telemetry...</div>
        </PanelSectionRow>
      </PanelSection>
    );
  }

  const { capabilities, telemetry, settings, session_env, controller_state, focused_app_id } = status;
  const inGame = focused_app_id !== null && focused_app_id !== 0 && focused_app_id !== 769;
  const currentOverride = inGame ? settings.per_game[String(focused_app_id)] : undefined;

  const patch = async (p: Partial<Settings>) => {
    const res = await updateSettings(p);
    if (res.ok) {
      await refresh();
    }
  };

  return (
    <>
      <PanelSection title="Live Silicon Telemetry">
        <PanelSectionRow>
          <div style={{ fontSize: "12px", lineHeight: 1.5 }}>
            <div><strong>Device:</strong> {capabilities.device_model}</div>
            <div>
              <strong>APU PPT:</strong> {telemetry.ppt_w ?? "--"} W &nbsp;|&nbsp;
              <strong>vddgfx:</strong> {telemetry.vddgfx_mv ?? "--"} mV
            </div>
            <div>
              <strong>GPU:</strong> {telemetry.sclk_mhz ?? "--"} MHz ({telemetry.gpu_busy_pct ?? "--"}%) &nbsp;|&nbsp;
              <strong>Temp:</strong> {telemetry.edge_c ?? "--"} °C
            </div>
            <div>
              <strong>CPU Avg:</strong> {telemetry.cpu_avg_mhz ?? "--"} MHz &nbsp;|&nbsp;
              <strong>Boost:</strong> {telemetry.boost === 1 ? "ON" : telemetry.boost === 0 ? "OFF" : "--"}
            </div>
            <div>
              <strong>Zone:</strong> {zoneBadge(telemetry.voltage_zone)}
            </div>
            <div>
              <strong>Profile:</strong> {telemetry.profile ?? "--"} ({telemetry.tdp_limit ?? "--"} W) &nbsp;|&nbsp;
              <strong>State:</strong> {controller_state.last_action}
            </div>
          </div>
        </PanelSectionRow>
        {status.external_daemon_active && (
          <PanelSectionRow>
            <div style={{ fontSize: "11px", color: "#facc15" }}>
              External ally-opt-power.service is active — Decky power control is in read-only coexist mode to avoid conflicts.
            </div>
          </PanelSectionRow>
        )}
      </PanelSection>

      <PanelSection title="Adaptive Power Policy">
        <PanelSectionRow>
          <ToggleField
            label="Enable Focus-Aware Power"
            description="Auto-apply sweet-spot on battery & target TDP on AC when a game runs"
            checked={settings.enabled}
            onChange={(v) => patch({ enabled: v })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Battery Voltage-Floor Mode"
            description="Switch to balanced (~17W / ~685 mV knee on Z1E) on battery"
            checked={settings.battery_enabled}
            onChange={(v) => patch({ battery_enabled: v })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="AC Auto TDP"
            description="Apply AC target TDP when focused in-game"
            checked={settings.ac_enabled}
            onChange={(v) => patch({ ac_enabled: v })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <SliderField
            label={`AC Target TDP (${settings.ac_tdp} W)`}
            min={capabilities.tdp_min}
            max={capabilities.tdp_max}
            step={1}
            value={settings.ac_tdp}
            showValue={true}
            onChange={(v) => patch({ ac_tdp: v })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <SliderField
            label={`Thermal Guard (${settings.thermal_guard_c} °C)`}
            description="Steps TDP down if edge temp stays above threshold"
            min={78}
            max={95}
            step={1}
            value={settings.thermal_guard_c}
            showValue={true}
            onChange={(v) => patch({ thermal_guard_c: v })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Yield on Manual QAM Change"
            description="Stop managing the current session if you change TDP/profile manually"
            checked={settings.respect_manual_override}
            onChange={(v) => patch({ respect_manual_override: v })}
          />
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Per-Game Boost Template">
        <PanelSectionRow>
          <div style={{ fontSize: "12px" }}>
            {inGame
              ? `Focused AppID: ${focused_app_id} (${currentOverride?.label ?? "Default: Boost ON"})`
              : "Launch a game to bind a per-game template (global default keeps Boost ON for emulators)."}
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <DropdownItem
            label="Template"
            rgOptions={status.templates.map((t) => ({ data: t.id, label: t.label }))}
            selectedOption={selectedTemplate}
            onChange={(opt) => setSelectedTemplate(String(opt.data))}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={!inGame}
            onClick={async () => {
              if (!inGame) return;
              await applyTemplateToGame(String(focused_app_id), selectedTemplate);
              toaster.toast({ title: "HandheldOpt", body: `Applied template to AppID ${focused_app_id}` });
              await refresh();
            }}
          >
            Apply Template to Current Game
          </ButtonItem>
        </PanelSectionRow>
        {inGame && currentOverride && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              onClick={async () => {
                await clearGameOverride(String(focused_app_id));
                toaster.toast({ title: "HandheldOpt", body: `Cleared override for AppID ${focused_app_id}` });
                await refresh();
              }}
            >
              Reset Current Game to Default
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>

      <PanelSection title="Global Safe DX12 VKD3D Env">
        <PanelSectionRow>
          <ToggleField
            label="Safe DX12 2-Frame Queue + Pipeline Cache"
            description={`Writes ${session_env.mode} config (preserves Gamescope WSI & Boost). ${session_env.applies_after}.`}
            checked={session_env.enabled}
            onChange={async (v) => {
              await setVkd3dSessionEnv(v);
              toaster.toast({
                title: "HandheldOpt",
                body: v ? "Enabled safe global VKD3D env (restart Game Mode to apply)" : "Reverted global VKD3D env",
              });
              await refresh();
            }}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            onClick={async () => {
              await restoreBaseline();
              toaster.toast({ title: "HandheldOpt", body: "Restored baseline power profile" });
              await refresh();
            }}
          >
            Restore Power Baseline Now
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </>
  );
}

export default definePlugin(() => {
  return {
    name: "HandheldOpt",
    titleView: <div className={staticClasses.Title}>HandheldOpt</div>,
    content: <Content />,
    icon: <FaBolt />,
    onDismount() {},
  };
});
