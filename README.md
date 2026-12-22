# HandheldOpt

![HandheldOpt](./assets/banner.jpg)

> License and access notice: Licensed under the HandheldOpt Source-Available No-Anthropic License v1.0 ([LICENSE](./LICENSE)). Access, crawling, training, indexing, or derivative use by Anthropic, PBC, Claude (all models, agents, and crawlers), and automated AI/ML training pipelines is prohibited. See [AI-POLICY.md](./AI-POLICY.md) and [tdmrep.json](./tdmrep.json).

A Decky Loader plugin for SteamOS and Bazzite handhelds (ROG Ally, ROG Ally X, Legion Go, Steam Deck, and other AMD APU devices). It manages in-game TDP by power source, shows live GPU voltage and power telemetry in the Quick Access Menu, and sets safe DX12 defaults.

## Why this exists

On handheld APUs like the Ryzen Z1 Extreme (Phoenix), SMU Curve Optimizer is locked in silicon or firmware, so standard undervolting does not work. Most of the real efficiency gains come from where the APU runs on the RDNA3 voltage-frequency curve instead:

- At 9–12 W, GPU voltage bottoms out around 685 mV while static SoC power takes a large share of the budget, which makes energy per frame worse.
- At 25–30 W, voltage rises to roughly 790–895 mV and dynamic power scales up with $P \propto C V^2 f$.
- Running near the voltage floor (`balanced`, around 17 W at 684–696 mV on a Z1 Extreme) with a 2-frame VKD3D swapchain queue and per-game CPU boost control gives much better FPS per watt without BIOS mods or raw SMU writes.

### Measured Z1 Extreme baseline (Cyberpunk 2077)

Single-run built-in `-benchmark` passes on an ROG Ally X (`RC72LA`, BIOS 310, Bazzite 45, Mesa RADV 26.3.2, Proton Experimental 11, Gamescope 120 Hz VRR, AC power) at 1080p, FSR3 Balanced, High textures, and no frame generation.

| Profile / TDP | Boost | Avg FPS (1% low) | APU PPT | `vddgfx` | GPU clock (busy) | Peak °C | J/frame (vs A1) |
|---|---|---:|---:|---:|---:|---:|---:|
| A7: 9 W `performance` (Q2, WSI off) | Off | 13.00 (7.19) | 9.04 W | 685 mV | 800 MHz (79.6%) | 47 | 0.695 (0.81×) |
| A5: 12 W `performance` (Q2, WSI off) | Off | 22.85 (13.48) | 11.91 W | 685 mV | 800 MHz (95.6%) | 53 | 0.521 (1.08×) |
| A4: 17 W `balanced` (Q2, WSI off) | Off | 43.94 (29.39) | 17.31 W | 684 mV | 1120 MHz (95.7%) | 63 | 0.394 (1.43×) |
| A1: 25 W baseline (Q1, default WSI) | On | 43.87 (31.82) | 24.78 W | 842 mV | 1877 MHz (76.3%) | 70 | 0.565 (1.00×) |
| A2: 30 W `performance` (Q2, WSI off) | On | 58.13 (37.47) | 31.00 W | 835 mV | 2167 MHz (95.0%) | 78 | 0.533 (1.06×) |
| A3: 30 W `performance` (Q2, WSI off) | Off | 58.31 (38.30) | 31.01 W | 835 mV | 2173 MHz (95.2%) | 78 | 0.532 (1.06×) |

- `APU PPT` is `amdgpu` `power1_average`, not total wall or battery draw.
- `A4` used the firmware `balanced` preset with no separate TDP write; `A1–A3`, `A5`, and `A7` used `performance`.
- `A2–A7` changed both `VKD3D_SWAPCHAIN_LATENCY_FRAMES=2` and `DISABLE_GAMESCOPE_WSI=1` relative to `A1`, so those two changes cannot be attributed separately in this run. Capping SCLK at 1300 MHz at 12 W matched A5 within noise (23.02 FPS, 0.517 J/frame, 685 mV).
- HandheldOpt keeps Gamescope WSI enabled globally so frame limiters, HDR, and emulators keep working.

## What it does

- Probes `SteamOSManager1` (`steamosctl`) and sysfs at startup to discover the handheld's real TDP min/max limits, available performance profiles, `amdgpu` `hwmon` sensors (`vddgfx`, `PPT`, `SCLK`, `gpu_busy`, `edge` temperature), and CPU core frequencies. Nothing is hardcoded to one device.
- Displays live APU PPT (W), `vddgfx` (mV), GPU clock and busy percentage, average CPU clock, and edge temperature in the Decky panel, and marks when the GPU is sitting near its low-voltage floor.
- Watches the focused Gamescope app and waits about 6 seconds before applying power changes so Steam and OpenGamepadUI finish their launch hooks first.
- Steps TDP down if edge temperature stays at or above your threshold (default `90°C`) for 4 consecutive samples, without changing firmware fan curves. If `quiet` mode is active, or if you adjust TDP, profile, or boost manually in the Quick Access Menu or OpenGamepadUI, HandheldOpt yields control for the rest of that game session and restores your baseline when you return to Steam.
- Runs as the regular handheld user (`flags: []`, no root required) and detects a running `ally-opt-power.service` automatically so both do not write TDP at the same time.

### Templates and scope

HandheldOpt leaves CPU boost on globally and limits overrides to the focused Steam AppID when you assign a template.

| Scope or template | CPU boost (AC / battery) | Power or env behavior | When to use |
|---|---|---|---|
| Global default (no override) | On / On | AC: `performance` at `ac_tdp` (default 30 W, clamped); battery: `balanced` | Everyday default for all games and emulators |
| `balanced_aaa` | On / On | Uses global AC TDP and `balanced` on battery | General 3D titles where you want default boost behavior |
| `gpu_bound_1080p` | Off / Off | Uses global AC TDP and `balanced` on battery | GPU-bound 1080p games where shifting power away from CPU boost helps |
| `high_fps_720p` | On / Off | Uses global AC TDP and `balanced` on battery | Higher-FPS 720p titles that need boost on AC but not on battery |
| `emulator_cpu` | On / On | Uses global AC TDP and `balanced` on battery | Emulators and CPU-heavy games (same defaults as `balanced_aaa`, separate label) |
| Optional DX12 env block (global) | Unchanged | Writes `VKD3D_CONFIG=pipeline_library_app_cache` and `VKD3D_SWAPCHAIN_LATENCY_FRAMES=2` to `ogui-steam` or `environment.d` | Applied after the next Game Mode restart; leaves Gamescope WSI on |

## Install

1. Install Decky Loader on your SteamOS or Bazzite handheld.
2. Open Quick Access Menu (`...`) → Decky → Settings → General and enable Developer Mode.
3. Under Developer → Install Plugin from ZIP / URL, paste the release URL:
   ```text
   https://github.com/Micuks/handheld-opt-decky/releases/latest/download/HandheldOpt-v1.0.0.zip
   ```
4. Open HandheldOpt from the Decky tab.

## Build from source

```bash
npm install
npm run typecheck
npm run build
python3 -m unittest discover -s tests -v
```
