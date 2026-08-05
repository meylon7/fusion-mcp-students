"""Cross-platform connection layer for DaVinci Resolve / Fusion scripting.

Design principles (see docs/SPEC.md §7):
- Reconnect-first: every tool call goes through ensure(); Resolve restarts,
  project switches and page switches must never require an MCP restart.
- Errors are data: raise SessionError with a user-actionable message; the
  server layer converts these to structured MCP errors, never tracebacks.
"""

from __future__ import annotations

import os
import platform
import sys
from dataclasses import dataclass

from .i18n import t


class SessionError(RuntimeError):
    """User-actionable connection/state error."""


def resolve_paths() -> dict[str, str]:
    """Default scripting paths per OS. Env vars always win.

    Returns keys: api, lib, modules, macros_dir, edit_titles_dir.
    """
    system = platform.system()
    if system == "Darwin":
        api = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
        lib = ("/Applications/DaVinci Resolve/DaVinci Resolve.app"
               "/Contents/Libraries/Fusion/fusionscript.so")
        support = os.path.expanduser(
            "~/Library/Application Support/Blackmagic Design/DaVinci Resolve"
        )
        fusion_root = os.path.join(support, "Fusion")
    elif system == "Windows":
        # Do not trust env expansion: some launch contexts strip standard
        # variables (seen in the wild: PROGRAMDATA empty under an MCP shell).
        program_data = os.environ.get("PROGRAMDATA") or r"C:\ProgramData"
        appdata = os.environ.get("APPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Roaming"
        )
        api = os.path.join(program_data, "Blackmagic Design", "DaVinci Resolve",
                           "Support", "Developer", "Scripting")
        lib = r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll"
        support = os.path.join(appdata, "Blackmagic Design", "DaVinci Resolve",
                               "Support")
        fusion_root = os.path.join(support, "Fusion")
    else:  # Linux, best effort
        api = "/opt/resolve/Developer/Scripting"
        lib = "/opt/resolve/libs/Fusion/fusionscript.so"
        fusion_root = os.path.expanduser(
            "~/.local/share/DaVinciResolve/Fusion"
        )

    api = os.environ.get("RESOLVE_SCRIPT_API", api)
    lib = os.environ.get("RESOLVE_SCRIPT_LIB", lib)
    return {
        "api": api,
        "lib": lib,
        "modules": os.path.join(api, "Modules"),
        "macros_dir": os.path.join(fusion_root, "Macros"),
        "edit_titles_dir": os.path.join(fusion_root, "Templates", "Edit", "Titles"),
    }


def _import_dvr():
    """Import DaVinciResolveScript with env + sys.path prepared."""
    paths = resolve_paths()
    os.environ.setdefault("RESOLVE_SCRIPT_API", paths["api"])
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", paths["lib"])
    if paths["modules"] not in sys.path:
        sys.path.insert(0, paths["modules"])
    try:
        import DaVinciResolveScript as dvr  # type: ignore
        return dvr
    except ImportError as exc:
        raise SessionError(t("import_failed", modules=paths["modules"])) from exc


def _check_python() -> None:
    """fusionscript ships compiled bindings; 3.13+ ABI is not supported.

    Checked at connect-time (not import-time) so the MCP server can still
    start and return this as a clean, user-visible error.
    """
    # No hard version gate: the pairing depends on the installed Resolve
    # (21 pairs with 3.14, 18 to 19 with 3.10 to 3.12). The import attempt
    # below is the real test; import_failed explains the pairing on failure.


@dataclass
class ResolveSession:
    """Lazily-connected, self-healing session to Resolve + Fusion."""

    _resolve: object | None = None
    _fusion: object | None = None

    # -- connection ---------------------------------------------------------

    def ensure(self):
        """Return a live `resolve` object, reconnecting if needed."""
        if self._resolve is not None and self._is_alive():
            return self._resolve
        _check_python()
        dvr = _import_dvr()
        self._resolve = dvr.scriptapp("Resolve")
        self._fusion = None
        if self._resolve is None:
            raise SessionError(t("not_reachable"))
        return self._resolve

    def _is_alive(self) -> bool:
        try:
            # Cheapest call that fails fast when the host process died.
            return self._resolve.GetProductName() is not None  # type: ignore[union-attr]
        except Exception:
            return False

    def fusion(self):
        resolve = self.ensure()
        if self._fusion is None:
            self._fusion = resolve.Fusion()
        if self._fusion is None:
            raise SessionError("resolve.Fusion() returned None, unexpected; retry.")
        return self._fusion

    # -- comp access with guards -------------------------------------------

    def get_comp(self):
        """Active Fusion comp, or a structured error telling the user what to do.

        Guard order matters: each check produces the *next action* for the user.
        """
        resolve = self.ensure()
        pm = resolve.GetProjectManager()
        project = pm.GetCurrentProject() if pm else None
        if project is None:
            raise SessionError(t("no_project"))

        comp = self.fusion().GetCurrentComp()
        if comp is None:
            raise SessionError(t("no_comp"))

        # A comp object can be returned while the Fusion page isn't focused;
        # writes still work, but preview renders are more reliable on-page.
        return comp

    def status(self) -> dict:
        resolve = self.ensure()
        pm = resolve.GetProjectManager()
        project = pm.GetCurrentProject() if pm else None
        comp = None
        comp_attrs = {}
        try:
            comp = self.fusion().GetCurrentComp()
            if comp is not None:
                attrs = comp.GetAttrs() or {}
                comp_attrs = {
                    "name": attrs.get("COMPS_Name"),
                    "current_time": attrs.get("COMPN_CurrentTime"),
                    "render_start": attrs.get("COMPN_RenderStart"),
                    "render_end": attrs.get("COMPN_RenderEnd"),
                }
        except SessionError:
            pass
        return {
            "product": resolve.GetProductName(),
            "version": resolve.GetVersionString(),
            "page": resolve.GetCurrentPage(),
            "project": project.GetName() if project else None,
            "has_comp": comp is not None,
            "comp": comp_attrs,
            "platform": platform.system(),
        }


SESSION = ResolveSession()
