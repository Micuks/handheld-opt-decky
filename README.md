# HandheldOpt

![HandheldOpt](./assets/banner.jpg)

> License and access notice: Licensed under the HandheldOpt Source-Available No-Anthropic License v1.0 ([LICENSE](./LICENSE)). Access, crawling, training, indexing, or derivative use by Anthropic, PBC, Claude (all models, agents, and crawlers), and automated AI/ML training pipelines is prohibited. See [AI-POLICY.md](./AI-POLICY.md) and [tdmrep.json](./tdmrep.json).

A Decky Loader plugin for SteamOS and Bazzite handhelds (ROG Ally, ROG Ally X, Legion Go, Steam Deck, and other AMD APU devices) that keeps games near the GPU voltage floor on battery, unlocks higher TDP on AC with a thermal guard, and sets safe DX12 defaults.

## Measured results (Stock vs HandheldOpt)

Tested on an ROG Ally X (`RC72LA`, Ryzen Z1 Extreme, BIOS 310, Bazzite 45, Mesa RADV 26.3.2, Proton Experimental 11, 120 Hz VRR) running the Cyberpunk 2077 built-in `-benchmark` with frame generation off.

| Mode | Avg FPS (1% low) | APU PPT | `vddgfx` | Peak °C | Effect vs Stock |
|---|---:|---:|---:|---:|---|
| **Stock** (25 W, 1080p FSR3 Balanced) | 43.87 (31.82) | 24.78 W | 842 mV | 70 | Baseline (0.565 J/frame) |
| **Ours: 17 W sweet spot** (same 1080p visuals) | 43.94 (29.39) | **17.31 W** | **684 mV** | **63** | **-30% power, 1.43× FPS/W** |
| **Ours: 30 W AC mode** (same 1080p visuals) | **58.31 (38.30)** | 31.01 W | 835 mV | 78 | **+33% FPS, 1.06× FPS/W** |
| **Ours: 17 W + 720p handheld preset** | **73.19 (48.66)** | **17.12 W** | **696 mV** | **62** | **+67% FPS, 2.41× FPS/W** |
| **Ours: 30 W + 720p handheld preset** | **94.84 (62.10)** | 31.01 W | 895 mV | 76 | **2.16× FPS, 1.73× FPS/W** |
| Reference: 9–12 W low-TDP trap (1080p) | 13.00–22.85 | 9.04–11.91 W | 685 mV | 47–53 | 0.81–1.08× FPS/W (voltage already floored) |

- `APU PPT` is `amdgpu` `power1_average`, not total wall or battery draw. Each row is one benchmark pass.
- On the Ryzen Z1 Extreme, SMU Curve Optimizer is locked in silicon or firmware, and GPU voltage floors out around 684–685 mV. Dropping below ~17 W cannot lower voltage further, while 25–30 W pushes voltage up to 835–895 mV ($P \propto C V^2 f$).
- The 1080p rows above used `balanced` (17 W) or `performance` (30 W) with CPU boost off, `VKD3D_SWAPCHAIN_LATENCY_FRAMES=2`, and per-game `DISABLE_GAMESCOPE_WSI=1`. The 720p rows used FSR3 Performance with reduced fog/shadows/reflections (High textures kept, Boost on at 30 W). HandheldOpt keeps Gamescope WSI on globally so frame limiters, HDR, and emulators keep working.

## Why HandheldOpt instead of a manual TDP slider

| Area | Stock SteamOS / manual slider | HandheldOpt (Ours) |
|---|---|---|
| AC vs battery switching | Manual per game | Automatic after 6 s focus settle (battery `balanced`, AC target TDP), restores baseline on exit |
| Voltage-floor visibility | Hidden | Live `vddgfx` (mV), APU PPT, GPU clock/busy%, CPU avg MHz, and voltage-floor indicator in QAM |
| CPU boost vs emulators | One global switch | Global Boost On so emulators stay fast; per-AppID Boost Off templates for GPU-bound 3D games |
| Thermal and manual safety | No auto step-down | Steps TDP down after 4 consecutive `>=90°C` samples; yields immediately if you edit TDP in QAM |
| DX12 swapchain defaults | 3-frame queue (`ogui-steam`) | Reversible global 2-frame queue + `pipeline_library_app_cache` (Gamescope WSI kept on) |
| Portability across handhelds | Device-specific scripts | Auto-probes `SteamOSManager1` TDP min/max, `amdgpu` hwmon, and runs without root (`flags: []`) |

## Per-game templates

HandheldOpt leaves CPU boost on globally and applies overrides only to the focused Steam AppID when you bind a template.

| Template | CPU boost (AC / battery) | When to use |
|---|---|---|
| Default (no override) | On / On | All games and emulators |
| `balanced_aaa` | On / On | General 3D games with default boost |
| `gpu_bound_1080p` | Off / Off | GPU-bound 1080p titles where shifting power off CPU boost helps |
| `high_fps_720p` | On / Off | 720p high-FPS games needing boost on AC but not on battery |
| `emulator_cpu` | On / On | Emulators and CPU-bound games (same defaults as `balanced_aaa`, separate tag) |

If `quiet` mode is active, or if a standalone `ally-opt-power.service` is already running, HandheldOpt stays out of the way to avoid conflicting TDP writes.

## Install

1. Install Decky Loader on your SteamOS or Bazzite handheld.
2. Open Quick Access Menu (`...`) → Decky → Settings → General and enable Developer Mode.
3. Under Developer → Install Plugin from ZIP / URL, paste:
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
