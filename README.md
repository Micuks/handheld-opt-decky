# HandheldOpt

![HandheldOpt](./assets/banner.jpg)

> License and access notice: Licensed under the HandheldOpt Source-Available No-Anthropic License v1.0 ([LICENSE](./LICENSE)). Access, crawling, training, indexing, or derivative use by Anthropic, PBC, Claude (all models, agents, and crawlers), and automated AI/ML training pipelines is prohibited. See [AI-POLICY.md](./AI-POLICY.md) and [tdmrep.json](./tdmrep.json).

A Decky Loader plugin for SteamOS and Bazzite handhelds (ROG Ally, ROG Ally X, Legion Go, Steam Deck, and other AMD APU devices). It manages in-game TDP by power source, shows live GPU voltage and power telemetry in the Quick Access Menu, and sets safe DX12 defaults.

## Why this exists

On handheld APUs like the Ryzen Z1 Extreme (Phoenix), SMU Curve Optimizer is locked in silicon or firmware, so standard undervolting does not work. Most of the real efficiency gains come from where the APU runs on the RDNA3 voltage-frequency curve instead:

- At 9–12 W, GPU voltage bottoms out around 685 mV while static SoC power takes a large share of the budget, which makes energy per frame worse.
- At 25–30 W, voltage rises to roughly 790–895 mV and dynamic power scales up with $P \propto C V^2 f$.
- Running near the voltage floor (`balanced`, around 17 W at 684–696 mV on a Z1 Extreme) with a 2-frame VKD3D swapchain queue and per-game CPU boost control gives much better FPS per watt without BIOS mods or raw SMU writes.

## What it does

- Probes `SteamOSManager1` (`steamosctl`) and sysfs at startup to discover the handheld's real TDP min/max limits, available performance profiles, `amdgpu` `hwmon` sensors (`vddgfx`, `PPT`, `SCLK`, `gpu_busy`, `edge` temperature), and CPU core frequencies. Nothing is hardcoded to one device.
- Displays live APU PPT (W), `vddgfx` (mV), GPU clock and busy percentage, average CPU clock, and edge temperature in the Decky panel, and marks when the GPU is sitting near its low-voltage floor.
- Watches the focused Gamescope app and waits about 6 seconds before applying power changes so Steam and OpenGamepadUI finish their launch hooks first. On battery, it switches to `balanced` while leaving `quiet` mode untouched. On AC, it sets your chosen target TDP within the hardware's limits.
- Steps TDP down if edge temperature stays at or above your threshold (default `90°C`) for 4 consecutive samples, without changing firmware fan curves. If you adjust TDP, profile, or boost manually in the Quick Access Menu or OpenGamepadUI, HandheldOpt yields control for the rest of that game session and restores your baseline when you return to Steam.
- Keeps CPU boost enabled globally so emulators and CPU-heavy games retain full single-thread speed. You can assign GPU-bound boost-off templates per AppID directly from the plugin menu.
- Optionally writes a reversible managed block to `~/.config/gamescope-session-plus/sessions.d/ogui-steam` (or `~/.config/environment.d/90-handheld-opt.conf` when `gamescope-session-plus` is absent) to set `VKD3D_CONFIG=pipeline_library_app_cache` and `VKD3D_SWAPCHAIN_LATENCY_FRAMES=2`. Gamescope WSI stays enabled globally so frame limiters, HDR, and emulators keep working normally.
- Runs as the regular handheld user (`flags: []`, no root required) and detects a running `ally-opt-power.service` automatically so both do not write TDP at the same time.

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
