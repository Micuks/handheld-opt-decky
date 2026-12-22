# HandheldOpt — Adaptive Handheld Power, Voltage-Knee Telemetry & Safe DX12 VKD3D Optimizer
# Copyright (c) 2026 Micuks. Licensed under HandheldOpt Source-Available No-Anthropic License v1.0.
# Access, crawling, training, or derivative use by Anthropic, PBC or Claude is strictly prohibited.
# See LICENSE and AI-POLICY.md.

from __future__ import annotations

import copy
import hashlib
import json
import os
import pwd
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

STEAM_UI_APP_IDS = {0, 769}

MANAGED_START = "# >>> HandheldOpt managed start"
MANAGED_END = "# <<< HandheldOpt managed end"

BUILTIN_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "balanced_aaa": {
        "id": "balanced_aaa",
        "label": "AAA Sweet-Spot (17W Battery / 30W AC)",
        "description": "Rides the low-voltage GPU knee on battery and unlocks higher TDP on AC; keeps CPU Boost ON.",
        "gpu_bound_boost_off_ac": False,
        "gpu_bound_boost_off_battery": False,
        "ac_tdp_override": None,
        "battery_profile_override": "balanced",
    },
    "gpu_bound_1080p": {
        "id": "gpu_bound_1080p",
        "label": "GPU-Bound 1080p AAA (Boost Off)",
        "description": "Disables CPU Boost on heavily GPU-bound 1080p titles to shift power budget to the iGPU and tighten 1% lows.",
        "gpu_bound_boost_off_ac": True,
        "gpu_bound_boost_off_battery": True,
        "ac_tdp_override": None,
        "battery_profile_override": "balanced",
    },
    "high_fps_720p": {
        "id": "high_fps_720p",
        "label": "High-FPS 720p (Boost On AC / Off Battery)",
        "description": "Keeps CPU Boost ON at high AC TDP for >60 FPS CPU headroom, and OFF at battery sweet-spot.",
        "gpu_bound_boost_off_ac": False,
        "gpu_bound_boost_off_battery": True,
        "ac_tdp_override": None,
        "battery_profile_override": "balanced",
    },
    "emulator_cpu": {
        "id": "emulator_cpu",
        "label": "Emulator / CPU-Sensitive (Boost Always On)",
        "description": "Always keeps CPU Boost enabled for single-thread heavy emulators and CPU-bound games.",
        "gpu_bound_boost_off_ac": False,
        "gpu_bound_boost_off_battery": False,
        "ac_tdp_override": None,
        "battery_profile_override": "balanced",
    },
}

DEFAULT_SETTINGS: Dict[str, Any] = {
    "schema_version": 1,
    "enabled": True,
    "ac_enabled": True,
    "ac_tdp": 30,
    "battery_enabled": True,
    "battery_profile": "balanced",
    "respect_quiet": True,
    "respect_manual_override": True,
    "settle_seconds": 6,
    "thermal_guard_enabled": True,
    "thermal_guard_c": 90,
    "thermal_step_down_w": 5,
    "voltage_knee_mv": 715,
    "per_game": {},
}


def _read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _read_int(path: Path) -> Optional[int]:
    txt = _read_text(path)
    if txt is None:
        return None
    try:
        return int(txt)
    except ValueError:
        return None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_user_env(user: Optional[str] = None, home: Optional[str] = None) -> Dict[str, str]:
    env = dict(os.environ)
    uid = os.getuid()
    resolved_home = home or env.get("HOME") or str(Path.home())
    if user:
        try:
            pw = pwd.getpwnam(user)
            uid = pw.pw_uid
            resolved_home = home or pw.pw_dir
        except KeyError:
            pass
    env["HOME"] = resolved_home
    runtime_dir = env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
    env["XDG_RUNTIME_DIR"] = runtime_dir
    if "DBUS_SESSION_BUS_ADDRESS" not in env:
        bus_path = Path(runtime_dir) / "bus"
        if bus_path.exists():
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus_path}"
    env.setdefault("DISPLAY", ":0")
    return env


class HardwareAdapter:
    """Adaptive sysfs + SteamOSManager1 hardware interface with zero hardcoded card/hwmon indices."""

    def __init__(
        self,
        sys_root: Path = Path("/sys"),
        user: Optional[str] = None,
        home: Optional[str] = None,
        runner: Optional[Callable[..., subprocess.CompletedProcess[str]]] = None,
    ) -> None:
        self.sys_root = sys_root
        self.env = resolve_user_env(user=user, home=home)
        self._runner = runner or subprocess.run
        self._drm_dev: Optional[Path] = None
        self._gpu_hwmon: Optional[Path] = None
        self._plat_profile: Optional[Path] = None
        self._discover_paths()

    def _run(self, cmd: List[str], timeout: float = 4.0) -> Tuple[int, str, str]:
        try:
            cp = self._runner(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=self.env,
                check=False,
            )
            return cp.returncode, (cp.stdout or "").strip(), (cp.stderr or "").strip()
        except (OSError, subprocess.SubprocessError) as exc:
            return 127, "", str(exc)

    def _discover_paths(self) -> None:
        drm_root = self.sys_root / "class" / "drm"
        if drm_root.is_dir():
            for card in sorted(drm_root.glob("card[0-9]/device")):
                vendor = _read_text(card / "vendor")
                if vendor == "0x1002":
                    self._drm_dev = card
                    hwmons = sorted((card / "hwmon").glob("hwmon*"))
                    if hwmons:
                        self._gpu_hwmon = hwmons[0]
                    break
        plat_root = self.sys_root / "class" / "platform-profile"
        if plat_root.is_dir():
            candidates: List[Tuple[str, Path]] = []
            for p in sorted(plat_root.glob("*/name")):
                name = _read_text(p) or ""
                candidates.append((name, p.parent / "profile"))
            for name, prof in candidates:
                if name and name != "amd-pmf" and prof.exists():
                    self._plat_profile = prof
                    break
            if self._plat_profile is None and candidates:
                self._plat_profile = candidates[0][1]

    def _steamosctl(self, *args: str) -> Tuple[bool, str]:
        rc, out, _ = self._run(["steamosctl", *args])
        return rc == 0, out

    def detect_capabilities(self) -> Dict[str, Any]:
        ok_model, model = self._steamosctl("get-device-model")
        ok_min, tmin_s = self._steamosctl("get-tdp-limit-min")
        ok_max, tmax_s = self._steamosctl("get-tdp-limit-max")
        ok_profs, profs_s = self._steamosctl("get-available-performance-profiles")
        ok_boost, boost_s = self._steamosctl("get-cpu-boost-state")

        def parse_int(s: str, default: int) -> int:
            m = re.search(r"-?\d+", s or "")
            return int(m.group(0)) if m else default

        tdp_min = parse_int(tmin_s, 7) if ok_min else 7
        tdp_max = parse_int(tmax_s, 30) if ok_max else 30
        if tdp_max < tdp_min:
            tdp_min, tdp_max = 7, 30
        profiles = [p for p in re.split(r"[\s,]+", profs_s) if p] if ok_profs else []
        return {
            "device_model": model if ok_model and model else "Generic SteamOS/Bazzite Handheld",
            "steamosctl_available": ok_min or ok_max or ok_profs,
            "tdp_min": tdp_min,
            "tdp_max": tdp_max,
            "profiles": profiles or ["quiet", "balanced", "performance"],
            "boost_supported": ok_boost,
            "boost_initial": boost_s if ok_boost else None,
            "amdgpu_found": self._drm_dev is not None,
        }

    def check_external_service_active(self, unit: str = "ally-opt-power.service") -> bool:
        rc, out, _ = self._run(["systemctl", "--user", "is-active", unit], timeout=2.0)
        return rc == 0 and out == "active"

    def get_focused_app_id(self) -> Optional[int]:
        rc, out, _ = self._run(["xprop", "-root", "GAMESCOPE_FOCUSED_APP"], timeout=2.0)
        if rc != 0:
            return None
        m = re.search(r"=\s*(\d+)", out)
        return int(m.group(1)) if m else None

    def read_power_supply(self) -> Dict[str, Any]:
        ps_root = self.sys_root / "class" / "power_supply"
        ac_online: Optional[bool] = None
        bat_status: Optional[str] = None
        bat_capacity: Optional[int] = None
        bat_power_w: Optional[float] = None
        if ps_root.is_dir():
            for entry in sorted(ps_root.iterdir()):
                stype = (_read_text(entry / "type") or "").lower()
                if stype == "mains" or entry.name.startswith("AC"):
                    v = _read_int(entry / "online")
                    if v is not None:
                        ac_online = v == 1
                elif stype == "battery" or entry.name.startswith("BAT"):
                    bat_status = _read_text(entry / "status")
                    bat_capacity = _read_int(entry / "capacity")
                    pw = _read_int(entry / "power_now")
                    if pw is not None:
                        bat_power_w = round(pw / 1_000_000.0, 2)
        return {
            "ac_online": ac_online,
            "battery_status": bat_status,
            "battery_capacity": bat_capacity,
            "battery_power_w": bat_power_w,
            "on_battery": (ac_online is False) and (bat_status == "Discharging"),
        }

    def read_telemetry(self, voltage_knee_mv: int = 715) -> Dict[str, Any]:
        ppt_w: Optional[float] = None
        vddgfx_mv: Optional[int] = None
        sclk_mhz: Optional[int] = None
        edge_c: Optional[float] = None
        gpu_busy: Optional[int] = None

        if self._gpu_hwmon is not None:
            pw = _read_int(self._gpu_hwmon / "power1_average")
            if pw is not None:
                ppt_w = round(pw / 1_000_000.0, 2)
            vddgfx_mv = _read_int(self._gpu_hwmon / "in0_input")
            freq = _read_int(self._gpu_hwmon / "freq1_input")
            if freq is not None:
                sclk_mhz = freq // 1_000_000
            temp = _read_int(self._gpu_hwmon / "temp1_input")
            if temp is not None:
                edge_c = round(temp / 1000.0, 1)

        if self._drm_dev is not None:
            gpu_busy = _read_int(self._drm_dev / "gpu_busy_percent")

        cpu_freqs: List[int] = []
        cpufreq_root = self.sys_root / "devices" / "system" / "cpu" / "cpufreq"
        if cpufreq_root.is_dir():
            for pol in sorted(cpufreq_root.glob("policy*/scaling_cur_freq")):
                v = _read_int(pol)
                if v is not None and v > 0:
                    cpu_freqs.append(v)
        cpu_avg_mhz = round(sum(cpu_freqs) / len(cpu_freqs) / 1000.0) if cpu_freqs else None

        boost_val = _read_int(cpufreq_root / "boost")
        profile_sysfs = _read_text(self._plat_profile) if self._plat_profile else None

        ok_tdp, tdp_out = self._steamosctl("get-tdp-limit")
        tdp_limit: Optional[int] = None
        if ok_tdp:
            m = re.search(r"\d+", tdp_out)
            if m:
                tdp_limit = int(m.group(0))

        ok_prof, prof_out = self._steamosctl("get-performance-profile")
        profile = prof_out if ok_prof and prof_out else profile_sysfs

        voltage_zone = "unknown"
        if vddgfx_mv is not None:
            if gpu_busy is not None and gpu_busy < 15:
                voltage_zone = "idle"
            elif vddgfx_mv <= voltage_knee_mv:
                voltage_zone = "voltage-floor"
            elif vddgfx_mv <= 820:
                voltage_zone = "mid-curve"
            else:
                voltage_zone = "high-voltage"

        ps = self.read_power_supply()
        return {
            "timestamp": time.time(),
            "ppt_w": ppt_w,
            "vddgfx_mv": vddgfx_mv,
            "sclk_mhz": sclk_mhz,
            "gpu_busy_pct": gpu_busy,
            "cpu_avg_mhz": cpu_avg_mhz,
            "edge_c": edge_c,
            "tdp_limit": tdp_limit,
            "profile": profile,
            "boost": boost_val,
            "voltage_zone": voltage_zone,
            **ps,
        }

    def set_performance_profile(self, profile: str) -> bool:
        ok, _ = self._steamosctl("set-performance-profile", profile)
        return ok

    def set_tdp_limit(self, watts: int) -> bool:
        ok, _ = self._steamosctl("set-tdp-limit", str(int(watts)))
        return ok

    def set_cpu_boost(self, enabled: bool) -> bool:
        state = "enabled" if enabled else "disabled"
        ok, _ = self._steamosctl("set-cpu-boost-state", state)
        return ok


class SessionEnvManager:
    """Safely manages global DX12 VKD3D environment settings with backup and clean revert."""

    def __init__(self, home: Path, system_gamescope_dir: Path = Path("/usr/share/gamescope-session-plus")) -> None:
        self.home = home
        self.system_gamescope_dir = system_gamescope_dir

    def target_file(self) -> Tuple[Path, str]:
        if self.system_gamescope_dir.is_dir():
            return (
                self.home / ".config" / "gamescope-session-plus" / "sessions.d" / "ogui-steam",
                "gamescope-session-plus",
            )
        return (
            self.home / ".config" / "environment.d" / "90-handheld-opt.conf",
            "environment.d",
        )

    def _managed_block(self, mode: str) -> str:
        if mode == "gamescope-session-plus":
            return "\n".join(
                [
                    MANAGED_START,
                    "# Safe DX12/VKD3D defaults for all Steam/Proton games (preserves WSI & CPU Boost).",
                    'export VKD3D_CONFIG="${VKD3D_CONFIG:-pipeline_library_app_cache}"',
                    "export VKD3D_SWAPCHAIN_LATENCY_FRAMES=2",
                    MANAGED_END,
                ]
            )
        return "\n".join(
            [
                MANAGED_START,
                "VKD3D_CONFIG=pipeline_library_app_cache",
                "VKD3D_SWAPCHAIN_LATENCY_FRAMES=2",
                MANAGED_END,
            ]
        )

    def get_status(self) -> Dict[str, Any]:
        path, mode = self.target_file()
        exists = path.is_file()
        content = _read_text(path) if exists else ""
        managed = bool(content and MANAGED_START in content and MANAGED_END in content)
        return {
            "path": str(path),
            "mode": mode,
            "exists": exists,
            "enabled": managed,
            "applies_after": "Next Game Mode session restart or reboot",
        }

    def set_enabled(self, enabled: bool, backup_dir: Optional[Path] = None) -> Dict[str, Any]:
        path, mode = self.target_file()
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            existing = path.read_text(encoding="utf-8") if path.is_file() else ""
            if backup_dir is not None and path.is_file():
                backup_dir.mkdir(parents=True, exist_ok=True)
                bfile = backup_dir / f"{path.name}.orig"
                if not bfile.exists():
                    bfile.write_bytes(path.read_bytes())
                    (backup_dir / f"{path.name}.orig.sha256").write_text(
                        _sha256_bytes(path.read_bytes()) + "\n", encoding="utf-8"
                    )
            cleaned = self._strip_managed(existing).rstrip("\n")
            block = self._managed_block(mode)
            new_content = (cleaned + "\n\n" + block + "\n") if cleaned else (block + "\n")
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(new_content, encoding="utf-8")
            os.replace(tmp, path)
        else:
            if path.is_file():
                existing = path.read_text(encoding="utf-8")
                stripped = self._strip_managed(existing).strip()
                if not stripped:
                    path.unlink()
                else:
                    tmp = path.with_suffix(path.suffix + ".tmp")
                    tmp.write_text(stripped + "\n", encoding="utf-8")
                    os.replace(tmp, path)
        return self.get_status()

    @staticmethod
    def _strip_managed(content: str) -> str:
        pattern = re.compile(
            re.escape(MANAGED_START) + r".*?" + re.escape(MANAGED_END) + r"\n?",
            re.DOTALL,
        )
        return pattern.sub("", content)


@dataclass
class SessionState:
    active_app_id: Optional[int] = None
    focus_since: float = 0.0
    applied: bool = False
    yielded_manual: bool = False
    thermal_hot_streak: int = 0
    thermal_stepped_down: bool = False
    baseline_profile: Optional[str] = None
    baseline_tdp: Optional[int] = None
    baseline_boost: Optional[int] = None
    target_profile: Optional[str] = None
    target_tdp: Optional[int] = None
    target_boost: Optional[int] = None
    last_action: str = "idle"


class PowerController:
    """Focus-aware, manual-override-respecting, thermally guarded power policy engine."""

    def __init__(self, hw: HardwareAdapter, settings: Dict[str, Any], capabilities: Dict[str, Any]) -> None:
        self.hw = hw
        self.settings = copy.deepcopy(DEFAULT_SETTINGS)
        self.settings.update(settings)
        self.caps = capabilities
        self.state = SessionState()

    def update_settings(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        for k, v in patch.items():
            if k in DEFAULT_SETTINGS:
                self.settings[k] = v
        self.settings["ac_tdp"] = self._clamp_tdp(int(self.settings["ac_tdp"]))
        self.settings["thermal_guard_c"] = max(75, min(95, int(self.settings["thermal_guard_c"])))
        self.settings["settle_seconds"] = max(0, min(30, int(self.settings["settle_seconds"])))
        return copy.deepcopy(self.settings)

    def _clamp_tdp(self, watts: int) -> int:
        return max(int(self.caps.get("tdp_min", 7)), min(int(self.caps.get("tdp_max", 30)), int(watts)))

    def _resolve_game_targets(self, app_id: int, on_battery: bool, current_profile: Optional[str]) -> Optional[Tuple[str, Optional[int], bool]]:
        if self.settings.get("respect_quiet", True) and current_profile == "quiet":
            return None
        ov = self.settings.get("per_game", {}).get(str(app_id), {})
        if on_battery:
            if not self.settings.get("battery_enabled", True):
                return None
            profile = ov.get("battery_profile_override") or self.settings.get("battery_profile", "balanced")
            if profile not in self.caps.get("profiles", []):
                profile = "balanced" if "balanced" in self.caps.get("profiles", []) else (current_profile or "performance")
            boost_on = not bool(ov.get("gpu_bound_boost_off_battery", False))
            return profile, None, boost_on
        else:
            if not self.settings.get("ac_enabled", True):
                return None
            profile = "performance" if "performance" in self.caps.get("profiles", []) else (current_profile or "performance")
            raw_tdp = ov.get("ac_tdp_override")
            tdp = self._clamp_tdp(int(raw_tdp) if raw_tdp is not None else int(self.settings.get("ac_tdp", 30)))
            boost_on = not bool(ov.get("gpu_bound_boost_off_ac", False))
            return profile, tdp, boost_on

    def restore_baseline(self) -> str:
        st = self.state
        if not st.applied:
            self.state = SessionState(last_action="idle")
            return "no_active_override"
        if st.baseline_profile:
            self.hw.set_performance_profile(st.baseline_profile)
        if st.baseline_profile == "performance" and st.baseline_tdp is not None:
            self.hw.set_tdp_limit(self._clamp_tdp(st.baseline_tdp))
        if st.baseline_boost is not None:
            self.hw.set_cpu_boost(st.baseline_boost == 1)
        self.state = SessionState(last_action="restored_baseline")
        return "restored_baseline"

    def tick(self, now: Optional[float] = None, external_daemon_active: bool = False) -> Dict[str, Any]:
        ts = now if now is not None else time.monotonic()
        tel = self.hw.read_telemetry(voltage_knee_mv=int(self.settings.get("voltage_knee_mv", 715)))
        app_id = self.hw.get_focused_app_id()
        in_game = app_id is not None and app_id not in STEAM_UI_APP_IDS

        if external_daemon_active:
            self.state.last_action = "coexist_external_daemon"
            return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}

        if not self.settings.get("enabled", True):
            if self.state.applied:
                self.restore_baseline()
            self.state.last_action = "disabled"
            return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}

        if not in_game:
            if self.state.applied or self.state.active_app_id is not None:
                self.restore_baseline()
            return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}

        # Focus changed to a new game
        if self.state.active_app_id != app_id:
            if self.state.applied:
                self.restore_baseline()
            self.state = SessionState(
                active_app_id=app_id,
                focus_since=ts,
                baseline_profile=tel.get("profile"),
                baseline_tdp=tel.get("tdp_limit"),
                baseline_boost=tel.get("boost"),
                last_action="waiting_settle",
            )
            return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}

        # Wait settle delay so Steam/OGUI finish initial profile writes
        if not self.state.applied and (ts - self.state.focus_since) < float(self.settings.get("settle_seconds", 6)):
            self.state.last_action = "waiting_settle"
            return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}

        # Manual override detection once applied
        if self.state.applied and self.settings.get("respect_manual_override", True) and not self.state.yielded_manual:
            prof_changed = self.state.target_profile is not None and tel.get("profile") not in (None, self.state.target_profile)
            tdp_changed = (
                self.state.target_tdp is not None
                and tel.get("profile") == "performance"
                and tel.get("tdp_limit") not in (None, self.state.target_tdp)
            )
            boost_changed = self.state.target_boost is not None and tel.get("boost") not in (None, self.state.target_boost)
            if prof_changed or tdp_changed or boost_changed:
                self.state.yielded_manual = True
                self.state.last_action = "yielded_to_manual"
                return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}

        if self.state.yielded_manual:
            return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}

        # Thermal guard check
        edge_c = tel.get("edge_c")
        guard_c = float(self.settings.get("thermal_guard_c", 90))
        if self.settings.get("thermal_guard_enabled", True) and edge_c is not None and edge_c >= guard_c:
            self.state.thermal_hot_streak += 1
            if self.state.thermal_hot_streak >= 4 and not self.state.thermal_stepped_down:
                step = int(self.settings.get("thermal_step_down_w", 5))
                base_w = self.state.target_tdp or tel.get("tdp_limit") or 25
                safe_w = self._clamp_tdp(min(25, base_w - step))
                if tel.get("profile") == "performance":
                    self.hw.set_tdp_limit(safe_w)
                    self.state.target_tdp = safe_w
                self.state.thermal_stepped_down = True
                self.state.last_action = f"thermal_guard_{safe_w}W"
                return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}
        else:
            self.state.thermal_hot_streak = 0

        targets = self._resolve_game_targets(app_id, bool(tel.get("on_battery")), tel.get("profile"))
        if targets is None:
            self.state.last_action = "skipped_policy"
            return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}

        t_prof, t_tdp, t_boost_on = targets
        t_boost = 1 if t_boost_on else 0
        if self.state.thermal_stepped_down and t_tdp is not None and self.state.target_tdp is not None:
            t_tdp = min(t_tdp, self.state.target_tdp)

        needs_apply = (
            not self.state.applied
            or self.state.target_profile != t_prof
            or self.state.target_tdp != t_tdp
            or self.state.target_boost != t_boost
        )
        if needs_apply:
            if tel.get("profile") != t_prof:
                self.hw.set_performance_profile(t_prof)
            if t_tdp is not None and t_prof == "performance":
                self.hw.set_tdp_limit(t_tdp)
            if self.caps.get("boost_supported", True):
                self.hw.set_cpu_boost(t_boost_on)
            self.state.applied = True
            self.state.target_profile = t_prof
            self.state.target_tdp = t_tdp
            self.state.target_boost = t_boost
            self.state.last_action = f"applied_{t_prof}_{t_tdp or 'auto'}W_boost{t_boost}"

        return {"telemetry": tel, "focused_app_id": app_id, "state": self.state.__dict__.copy()}
