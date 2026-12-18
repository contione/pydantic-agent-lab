"""Day 17: Dynamic plugin discovery, enable/disable state, and capability loading."""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic_ai.capabilities import AbstractCapability

from agent_lab.deps import WorkspaceDeps

logger = logging.getLogger(__name__)

USER_PLUGINS_DIR = Path.home() / ".contione" / "plugins"
PLUGIN_STATE_PATH = Path.home() / ".contione" / "plugins_state.json"
_PACKAGED_PLUGINS_DIR = Path(__file__).resolve().parents[1] / "_builtin" / "plugins"
BUILTIN_PLUGINS_DIR = (
    _PACKAGED_PLUGINS_DIR
    if _PACKAGED_PLUGINS_DIR.is_dir()
    else Path(__file__).resolve().parents[3] / "plugins"
)


@dataclass(frozen=True, slots=True)
class LoadedPlugin:
    """Metadata and instantiated capability for a dynamically loaded plugin."""

    name: str
    description: str
    source: str
    path: Path
    enabled: bool
    capability: AbstractCapability[WorkspaceDeps]


def _load_module_from_file(path: Path) -> Any:
    module_name = f"mini_pup_plugin_{path.stem}_{abs(hash(str(path)))}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not create module spec for plugin '{path}'.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


class PluginManager:
    """Discovers, enables/disables, and loads `AbstractCapability` plugins dynamically."""

    def __init__(
        self,
        workspace_root: Path,
        *,
        user_plugins_dir: Path = USER_PLUGINS_DIR,
        builtin_plugins_dir: Path = BUILTIN_PLUGINS_DIR,
        state_path: Path = PLUGIN_STATE_PATH,
        trust_workspace_plugins: bool | None = None,
    ) -> None:
        self.workspace_root = workspace_root.expanduser().resolve()
        self.user_plugins_dir = user_plugins_dir
        self.builtin_plugins_dir = builtin_plugins_dir
        self.state_path = state_path
        if trust_workspace_plugins is None:
            env_val = os.environ.get("CONTIONE_TRUST_WORKSPACE_PLUGINS", "").strip().lower()
            self.trust_workspace_plugins = env_val in {"1", "true", "yes"}
        else:
            self.trust_workspace_plugins = trust_workspace_plugins

    def _read_disabled(self) -> set[str]:
        if not self.state_path.is_file():
            return set()
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return set()
        if not isinstance(data, dict):
            return set()
        disabled = data.get("disabled", [])
        if not isinstance(disabled, list):
            return set()
        return {str(item) for item in disabled if isinstance(item, str)}

    def _write_disabled(self, disabled: set[str]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"disabled": sorted(disabled)}
        self.state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def set_enabled(self, plugin_name: str, *, enabled: bool) -> None:
        """Persist enabled/disabled state for a plugin name."""
        disabled = self._read_disabled()
        if enabled:
            disabled.discard(plugin_name)
        else:
            disabled.add(plugin_name)
        self._write_disabled(disabled)

    def discover(self) -> dict[str, LoadedPlugin]:
        """Scan built-in, user global, and workspace plugin directories."""
        disabled = self._read_disabled()
        roots: list[tuple[str, Path]] = [
            ("builtin", self.builtin_plugins_dir),
            ("user", self.user_plugins_dir),
        ]
        if self.trust_workspace_plugins:
            roots.append(("workspace", self.workspace_root / ".contione" / "plugins"))
            roots.append(("workspace", self.workspace_root / ".mini_pup" / "plugins"))
        found: dict[str, LoadedPlugin] = {}

        for source, directory in roots:
            if not directory.is_dir():
                continue
            for plugin_file in sorted(directory.glob("*.py")):
                if plugin_file.name.startswith("_"):
                    continue
                try:
                    mod = _load_module_from_file(plugin_file)
                    factory = getattr(mod, "create_capability", None)
                    if not callable(factory):
                        continue
                    cap = factory()
                    if not isinstance(cap, AbstractCapability):
                        continue
                    name = str(getattr(mod, "PLUGIN_NAME", plugin_file.stem)).strip()
                    desc = str(getattr(mod, "PLUGIN_DESCRIPTION", "")).strip()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to load plugin '%s': %s", plugin_file, exc)
                    continue

                found[name] = LoadedPlugin(
                    name=name,
                    description=desc,
                    source=source,
                    path=plugin_file.resolve(),
                    enabled=name not in disabled,
                    capability=cap,
                )

        return found

    def active_capabilities(self) -> list[AbstractCapability[WorkspaceDeps]]:
        """Return capabilities for all currently enabled plugins."""
        return [plugin.capability for plugin in self.discover().values() if plugin.enabled]
