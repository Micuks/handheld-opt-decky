# HandheldOpt Unit Tests
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
# Copyright (c) 2026 Micuks. Licensed under MIT + NO CLAUDE License (MITNC-1.0).

import subprocess
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py_modules"))

from handheld_opt import HardwareAdapter, PowerController, SessionEnvManager


class FakeHardware(HardwareAdapter):
    def __init__(self) -> None:
        self.calls = []
        self.focused_app = 769
        self.tel = {
            "ppt_w": 8.0,
            "vddgfx_mv": 685,
            "sclk_mhz": 800,
            "gpu_busy_pct": 10,
            "cpu_avg_mhz": 1600,
            "edge_c": 45.0,
            "tdp_limit": 25,
            "profile": "performance",
            "boost": 1,
            "voltage_zone": "idle",
            "ac_online": True,
            "battery_status": "Full",
            "battery_capacity": 100,
            "battery_power_w": 0.0,
            "on_battery": False,
        }

    def get_focused_app_id(self):
        return self.focused_app

    def read_telemetry(self, voltage_knee_mv: int = 715):
        return dict(self.tel)

    def set_performance_profile(self, profile: str) -> bool:
        self.calls.append(("profile", profile))
        self.tel["profile"] = profile
        return True

    def set_tdp_limit(self, watts: int) -> bool:
        self.calls.append(("tdp", watts))
        self.tel["tdp_limit"] = watts
        return True

    def set_cpu_boost(self, enabled: bool) -> bool:
        self.calls.append(("boost", enabled))
        self.tel["boost"] = 1 if enabled else 0
        return True


class TestHandheldOpt(unittest.TestCase):
    def setUp(self) -> None:
        self.hw = FakeHardware()
        self.caps = {
            "device_model": "rog_ally_x",
            "steamosctl_available": True,
            "tdp_min": 7,
            "tdp_max": 30,
            "profiles": ["quiet", "balanced", "performance"],
            "boost_supported": True,
            "amdgpu_found": True,
        }

    def test_ac_focus_settle_apply_and_restore(self) -> None:
        ctrl = PowerController(self.hw, {"ac_tdp": 30, "settle_seconds": 6}, self.caps)
        self.hw.focused_app = 1091500
        ctrl.tick(now=100.0)
        self.assertFalse(ctrl.state.applied)
        self.assertEqual(self.hw.calls, [])

        ctrl.tick(now=107.0)
        self.assertTrue(ctrl.state.applied)
        self.assertEqual(self.hw.tel["tdp_limit"], 30)
        self.assertEqual(self.hw.tel["boost"], 1)

        # Return to Steam UI -> restore 25W
        self.hw.focused_app = 769
        ctrl.tick(now=120.0)
        self.assertFalse(ctrl.state.applied)
        self.assertEqual(self.hw.tel["tdp_limit"], 25)

    def test_battery_voltage_floor_and_gpu_bound_boost_off(self) -> None:
        ctrl = PowerController(
            self.hw,
            {
                "settle_seconds": 0,
                "per_game": {"1091500": {"gpu_bound_boost_off_battery": True}},
            },
            self.caps,
        )
        self.hw.tel["ac_online"] = False
        self.hw.tel["on_battery"] = True
        self.hw.focused_app = 1091500
        ctrl.tick(now=10.0)
        ctrl.tick(now=11.0)
        self.assertEqual(self.hw.tel["profile"], "balanced")
        self.assertEqual(self.hw.tel["boost"], 0)

    def test_manual_override_yields(self) -> None:
        ctrl = PowerController(self.hw, {"ac_tdp": 30, "settle_seconds": 0}, self.caps)
        self.hw.focused_app = 1091500
        ctrl.tick(now=10.0)
        ctrl.tick(now=11.0)
        self.assertEqual(self.hw.tel["tdp_limit"], 30)

        # User manually changes TDP to 18W
        self.hw.tel["tdp_limit"] = 18
        ctrl.tick(now=15.0)
        self.assertTrue(ctrl.state.yielded_manual)
        self.assertEqual(self.hw.tel["tdp_limit"], 18)

    def test_thermal_guard_steps_down(self) -> None:
        ctrl = PowerController(self.hw, {"ac_tdp": 30, "settle_seconds": 0, "thermal_guard_c": 90}, self.caps)
        self.hw.focused_app = 1091500
        ctrl.tick(now=1.0)
        ctrl.tick(now=2.0)
        self.assertEqual(self.hw.tel["tdp_limit"], 30)

        self.hw.tel["edge_c"] = 91.5
        for t in (4.0, 6.0, 8.0, 10.0):
            ctrl.tick(now=t)
        self.assertTrue(ctrl.state.thermal_stepped_down)
        self.assertEqual(self.hw.tel["tdp_limit"], 25)

    def test_session_env_write_and_revert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            sys_gs = Path(tmp) / "gamescope-session-plus"
            home.mkdir()
            sys_gs.mkdir()
            mgr = SessionEnvManager(home=home, system_gamescope_dir=sys_gs)
            st = mgr.set_enabled(True, backup_dir=home / "backups")
            self.assertTrue(st["enabled"])
            p = Path(st["path"])
            txt = p.read_text(encoding="utf-8")
            self.assertIn("VKD3D_SWAPCHAIN_LATENCY_FRAMES=2", txt)
            self.assertNotIn("DISABLE_GAMESCOPE_WSI", txt)
            cp = subprocess.run(["bash", "-n", str(p)], check=False)
            self.assertEqual(cp.returncode, 0)

            st2 = mgr.set_enabled(False)
            self.assertFalse(st2["enabled"])
            self.assertFalse(p.exists())


if __name__ == "__main__":
    unittest.main()
