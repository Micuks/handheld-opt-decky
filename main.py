# HandheldOpt Decky Plugin Backend
# Copyright (c) 2026 Micuks. Licensed under HandheldOpt Source-Available No-Anthropic License v1.0.
# Access, crawling, training, or derivative use by Anthropic, PBC or Claude is strictly prohibited.
# See LICENSE and AI-POLICY.md.

import asyncio
import copy
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

PLUGIN_DIR = Path(__file__).resolve().parent
PY_MODULES = PLUGIN_DIR / "py_modules"
if str(PY_MODULES) not in sys.path:
    sys.path.insert(0, str(PY_MODULES))

from handheld_opt import (  # noqa: E402
    BUILTIN_TEMPLATES,
    DEFAULT_SETTINGS,
    HardwareAdapter,
    PowerController,
    SessionEnvManager,
)

try:
    import decky  # type: ignore
except ImportError:
    class _FallbackDecky:
        DECKY_USER = os.environ.get("USER", "deck")
        DECKY_USER_HOME = os.path.expanduser("~")
        DECKY_PLUGIN_SETTINGS_DIR = os.path.expanduser("~/.config/handheld-opt-decky")

        class logger:
            @staticmethod
            def info(msg: str) -> None:
                print(f"[INFO] {msg}")

            @staticmethod
            def warning(msg: str) -> None:
                print(f"[WARN] {msg}")

            @staticmethod
            def error(msg: str) -> None:
                print(f"[ERR] {msg}")

    decky = _FallbackDecky()


class Plugin:
    hw: HardwareAdapter
    env_mgr: SessionEnvManager
    controller: PowerController
    caps: Dict[str, Any]
    settings_path: Path
    backup_dir: Path
    _task: Optional[asyncio.Task[Any]] = None
    _last_snapshot: Dict[str, Any]

    def _load_settings(self) -> Dict[str, Any]:
        merged = copy.deepcopy(DEFAULT_SETTINGS)
        if self.settings_path.is_file():
            try:
                data = json.loads(self.settings_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    merged.update(data)
            except (OSError, json.JSONDecodeError) as exc:
                decky.logger.warning(f"Failed to load settings.json: {exc}")
        return merged

    def _save_settings(self) -> None:
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.settings_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.controller.settings, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, self.settings_path)

    async def _poll_loop(self) -> None:
        while True:
            try:
                ext = self.hw.check_external_service_active()
                snap = self.controller.tick(external_daemon_active=ext)
                snap["external_daemon_active"] = ext
                self._last_snapshot = snap
            except Exception as exc:
                decky.logger.error(f"HandheldOpt poll error: {exc}")
            await asyncio.sleep(2.0)

    async def _main(self) -> None:
        user_home = Path(getattr(decky, "DECKY_USER_HOME", os.path.expanduser("~")))
        user_name = getattr(decky, "DECKY_USER", None)
        settings_dir = Path(getattr(decky, "DECKY_PLUGIN_SETTINGS_DIR", user_home / ".config" / "handheld-opt-decky"))
        self.settings_path = settings_dir / "settings.json"
        self.backup_dir = settings_dir / "backups"
        self.hw = HardwareAdapter(user=user_name, home=str(user_home))
        self.caps = self.hw.detect_capabilities()
        self.env_mgr = SessionEnvManager(home=user_home)
        loaded = self._load_settings()
        self.controller = PowerController(hw=self.hw, settings=loaded, capabilities=self.caps)
        self._last_snapshot = {
            "telemetry": self.hw.read_telemetry(int(self.controller.settings.get("voltage_knee_mv", 715))),
            "focused_app_id": self.hw.get_focused_app_id(),
            "state": self.controller.state.__dict__.copy(),
            "external_daemon_active": self.hw.check_external_service_active(),
        }
        self._task = asyncio.create_task(self._poll_loop())
        decky.logger.info(f"HandheldOpt loaded on {self.caps.get('device_model')}")

    async def _unload(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        if getattr(self, "controller", None) is not None:
            self.controller.restore_baseline()
        decky.logger.info("HandheldOpt unloaded cleanly")

    async def get_status(self) -> Dict[str, Any]:
        ext = self.hw.check_external_service_active()
        tel = self.hw.read_telemetry(int(self.controller.settings.get("voltage_knee_mv", 715)))
        app_id = self.hw.get_focused_app_id()
        return {
            "capabilities": self.caps,
            "telemetry": tel,
            "focused_app_id": app_id,
            "controller_state": self.controller.state.__dict__.copy(),
            "external_daemon_active": ext,
            "session_env": self.env_mgr.get_status(),
            "settings": copy.deepcopy(self.controller.settings),
            "templates": list(BUILTIN_TEMPLATES.values()),
        }

    async def update_settings(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        updated = self.controller.update_settings(patch)
        self._save_settings()
        return {"ok": True, "settings": updated}

    async def apply_template_to_game(self, app_id: str, template_id: str) -> Dict[str, Any]:
        tpl = BUILTIN_TEMPLATES.get(template_id)
        if not tpl:
            return {"ok": False, "error": f"Unknown template: {template_id}"}
        per_game = copy.deepcopy(self.controller.settings.get("per_game", {}))
        per_game[str(app_id)] = {
            "template_id": template_id,
            "label": tpl["label"],
            "gpu_bound_boost_off_ac": tpl["gpu_bound_boost_off_ac"],
            "gpu_bound_boost_off_battery": tpl["gpu_bound_boost_off_battery"],
            "ac_tdp_override": tpl["ac_tdp_override"],
            "battery_profile_override": tpl["battery_profile_override"],
        }
        self.controller.update_settings({"per_game": per_game})
        self._save_settings()
        return {"ok": True, "per_game": per_game}

    async def clear_game_override(self, app_id: str) -> Dict[str, Any]:
        per_game = copy.deepcopy(self.controller.settings.get("per_game", {}))
        per_game.pop(str(app_id), None)
        self.controller.update_settings({"per_game": per_game})
        self._save_settings()
        return {"ok": True, "per_game": per_game}

    async def set_vkd3d_session_env(self, enabled: bool) -> Dict[str, Any]:
        status = self.env_mgr.set_enabled(bool(enabled), backup_dir=self.backup_dir)
        return {"ok": True, "session_env": status}

    async def restore_baseline(self) -> Dict[str, Any]:
        res = self.controller.restore_baseline()
        return {"ok": True, "result": res}

    async def export_portable_profile(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "portable_profile": copy.deepcopy(self.controller.settings),
        }
