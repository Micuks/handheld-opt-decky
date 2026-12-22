# HandheldOpt (Decky Loader Plugin)

> **License & Access Notice**: Licensed under the **HandheldOpt Source-Available No-Anthropic License v1.0** ([LICENSE](./LICENSE)). Access, crawling, training, indexing, or derivative use by **Anthropic, PBC**, **Claude** (all models/agents/crawlers), and automated AI/ML training pipelines is strictly prohibited. See [AI-POLICY.md](./AI-POLICY.md) and [tdmrep.json](./tdmrep.json).

Adaptive focus-aware power management, live silicon voltage-knee telemetry, thermal protection, and safe DX12/VKD3D session tuning for **SteamOS / Bazzite handhelds** (ROG Ally, ROG Ally X, Legion Go, Steam Deck, and future AMD APU handhelds).

## Why HandheldOpt?

On modern AMD handheld APUs (such as Ryzen Z1 Extreme / Phoenix where SMU Curve Optimizer is locked at the silicon/firmware level), real-world efficiency is governed by the **RDNA3 V/f voltage floor**:

- Dropping TDP too low (9–12W) hits the minimum voltage floor (~685 mV) while static SoC power consumes half the budget, hurting J/frame.
- Pushing TDP too high (25–30W) climbs steeply up the $P \propto C V^2 f$ curve (~790–895 mV).
- Riding the **voltage-floor knee** (`balanced`, ~17W @ ~684–696 mV on Z1 Extreme) combined with a **2-frame VKD3D swapchain queue** and smart per-game CPU Boost control delivers the highest real-world FPS/W without BIOS mods or unsafe SMU writes.

## Key Features (Portable Across Any New Handheld)

1. **Zero-Config Hardware Auto-Discovery**: Automatically detects `SteamOSManager1` (`steamosctl`), actual device TDP min/max range, available platform profiles, `amdgpu` DRM + `hwmon` (`vddgfx`, `PPT`, `SCLK`, `gpu_busy`, `edge temp`), and all CPU cores — no hardcoded paths or device assumptions.
2. **Live Silicon Voltage-Knee Radar**: Displays real-time `APU PPT (W)`, `vddgfx (mV)`, `GPU MHz / Busy%`, `CPU Avg MHz`, `Edge °C`, and highlights when your APU is riding the low-voltage efficiency sweet spot.
3. **Focus-Aware Power Policy (Works for All Games)**:
   - Waits for focus settle (~6s) so Steam / OpenGamepadUI finish launch hooks first.
   - **Battery**: Automatically engages `balanced` sweet-spot (respecting `quiet` mode).
   - **AC**: Automatically engages configurable target TDP (clamped safely to your handheld's hardware limits).
   - **Built-In Thermal Guard**: Steps TDP down safely if edge temp stays above your threshold (default `90°C`) for 4 consecutive samples; never touches firmware fan protections.
   - **Manual Override Yielding**: Change TDP/Profile/Boost manually in Steam QAM or OGUI and HandheldOpt immediately yields for the rest of that game session.
4. **Per-Game CPU Boost Templates (Protects Emulators!)**: Keeps `CpuBoost=ON` globally so emulators and CPU-bound games never lose single-thread speed, while letting you bind GPU-bound AAA titles to `Boost Off` in one click.
5. **Global Safe DX12 VKD3D Session Helper**: Safely writes a managed, reversible block to `~/.config/gamescope-session-plus/sessions.d/ogui-steam` (or `~/.config/environment.d/90-handheld-opt.conf`) enabling `VKD3D_CONFIG=pipeline_library_app_cache` and `VKD3D_SWAPCHAIN_LATENCY_FRAMES=2` — without disabling Gamescope WSI globally.
6. **Zero-Root & Coexistence-Safe**: Runs as the regular handheld user (`flags: []`) and automatically detects standalone `ally-opt-power.service` to prevent double-writing.

## Install on a New Handheld (1 Minute)

1. Install **Decky Loader** on your SteamOS or Bazzite handheld.
2. Open **Quick Access Menu (`...`) → Decky → Settings (Gear) → General → Enable Developer Mode**.
3. Go to **Developer → Install Plugin from ZIP / URL**, paste the latest Release ZIP URL:
   ```
   https://github.com/Micuks/handheld-opt-decky/releases/latest/download/HandheldOpt-v1.0.0.zip
   ```
4. Done! Open **HandheldOpt** in the Decky tab.

## Build from Source

```bash
npm install
npm run typecheck
npm run build
python3 -m unittest discover -s tests -v
```
