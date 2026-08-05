"""Fusion MCP, a Fusion-first MCP server for DaVinci Resolve Studio.

v1 tools (SPEC §4): fusion_status, comp_graph, render_preview, save_macro.

Run:  python -m src.server        (stdio; configure in Claude Desktop / Code)
"""

from __future__ import annotations

import json
import os
import tempfile

from mcp.server.fastmcp import FastMCP, Image

from . import i18n
from .i18n import t

from .resolve_connection import SESSION, SessionError, resolve_paths
from .preview import render_preview_frame

mcp = FastMCP("fusion-mcp")


def _err(exc: Exception) -> str:
    """Errors are data (SPEC §7.3)."""
    return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)


def _ok(payload: dict) -> str:
    return json.dumps({"ok": True, **payload}, ensure_ascii=False, default=str)


# ---------------------------------------------------------------------------


@mcp.tool()
def set_language(lang: str) -> str:
    """Switch the language of user-facing messages. lang: "he" or "en".
    Call this when the user asks to switch language (עברית / English) or
    writes consistently in a language that doesn't match current messages."""
    if not i18n.set_language(lang):
        return _err(SessionError(t("lang_unsupported", lang=lang)))
    return _ok({"language": i18n.get_language(), "note": t("lang_switched")})


@mcp.tool()
def fusion_status() -> str:
    """Connection + project + active Fusion comp status. Always safe; call
    this first in a session and whenever another tool errors."""
    try:
        return _ok(SESSION.status())
    except SessionError as exc:
        return _err(exc)


@mcp.tool()
def comp_graph(
    action: str,
    tool_name: str | None = None,
    reg_id: str | None = None,
    x: float = 0,
    y: float = 0,
    source_tool: str | None = None,
    source_output: int = 1,
    target_input: int = 1,
    input_name: str | None = None,
    value: str | None = None,
    frame: int | None = None,
    new_name: str | None = None,
) -> str:
    """CRUD on the active Fusion comp's node graph.

    Actions:
      list       , all tools with type, position and connections
      add_tool   , reg_id (e.g. Background, Merge, TextPlus, Transform), x, y
      connect    , source_tool(+source_output) -> tool_name(+target_input);
                    for Merge: input 1 = Background(yellow), 2 = Foreground(green)
      set_input  , tool_name, input_name, value (JSON), optional frame => keyframe
      get_input  , tool_name, input_name, optional frame
      delete_tool, tool_name
      rename     , tool_name, new_name
    Writes are wrapped in a single undo group.
    """
    try:
        comp = SESSION.get_comp()
    except SessionError as exc:
        return _err(exc)

    try:
        if action == "list":
            return _ok({"tools": _list_tools(comp)})

        if action not in {"add_tool", "connect", "set_input", "get_input",
                          "delete_tool", "rename"}:
            return _err(SessionError(f"Unknown action '{action}'."))

        if action == "get_input":
            tool = _require_tool(comp, tool_name)
            inp = _require_input(tool, input_name)
            val = inp[frame] if frame is not None else inp[comp.CurrentTime]
            return _ok({"tool": tool.Name, "input": input_name, "frame": frame,
                        "value": val})

        comp.StartUndo(f"MCP: {action}")
        try:
            if action == "add_tool":
                if not reg_id:
                    raise SessionError("add_tool requires reg_id.")
                tool = comp.AddTool(reg_id, x, y)
                if tool is None:
                    raise SessionError(
                        f"AddTool('{reg_id}') failed, unknown RegID? "
                        "RegIDs differ from UI names (Text+ => TextPlus)."
                    )
                if new_name:
                    tool.SetAttrs({"TOOLS_Name": new_name})
                result = _ok({"added": tool.Name, "reg_id": reg_id})

            elif action == "connect":
                src = _require_tool(comp, source_tool)
                dst = _require_tool(comp, tool_name)
                dst_in = dst.FindMainInput(target_input)
                src_out = src.FindMainOutput(source_output)
                if dst_in is None or src_out is None:
                    raise SessionError(
                        f"Port not found: {source_tool}.out{source_output} -> "
                        f"{tool_name}.in{target_input}. Use action=list to inspect."
                    )
                dst_in.ConnectTo(src_out)
                result = _ok({"connected": f"{src.Name} -> {dst.Name}[{target_input}]"})

            elif action == "set_input":
                tool = _require_tool(comp, tool_name)
                inp = _require_input(tool, input_name)
                parsed = json.loads(value) if value is not None else None
                at = frame if frame is not None else comp.CurrentTime
                inp[at] = parsed  # time-indexed assignment; keyframes if animated
                result = _ok({"tool": tool.Name, "input": input_name,
                              "frame": at, "value": parsed})

            elif action == "delete_tool":
                tool = _require_tool(comp, tool_name)
                name = tool.Name
                tool.Delete()
                result = _ok({"deleted": name})

            else:  # rename
                tool = _require_tool(comp, tool_name)
                if not new_name:
                    raise SessionError("rename requires new_name.")
                old = tool.Name
                tool.SetAttrs({"TOOLS_Name": new_name})
                result = _ok({"renamed": {"from": old, "to": new_name}})

            comp.EndUndo(True)
            return result
        except Exception:
            comp.EndUndo(False)
            raise

    except (SessionError, json.JSONDecodeError) as exc:
        return _err(exc)


@mcp.tool()
def render_preview(frame: int | None = None) -> Image | str:
    """Render ONE frame of the active comp and return it as an image, so you
    can SEE the current state of the graph. Default frame = comp current time.
    Read-only for the project; writes only a temp PNG."""
    try:
        comp = SESSION.get_comp()
        path = render_preview_frame(comp, frame)
        with open(path, "rb") as fh:
            data = fh.read()
        return Image(data=data, format="png")
    except SessionError as exc:
        return _err(exc)


@mcp.tool()
def save_macro(macro_name: str, tool_names: list[str],
               install_as_title: bool = False) -> str:
    """Save the given tools as a reusable .setting macro in the user's
    Fusion Macros directory (optionally into Edit-page Titles).

    v1 skeleton: serializes via comp.Copy buffer route. See PLAN Phase 4 and
    FUSION-API-NOTES 'Macro authoring' for the deterministic route B follow-up.
    """
    try:
        comp = SESSION.get_comp()
        tools = [_require_tool(comp, n) for n in tool_names]
        paths = resolve_paths()
        target_dir = paths["edit_titles_dir"] if install_as_title else paths["macros_dir"]
        os.makedirs(target_dir, exist_ok=True)
        out_path = os.path.join(target_dir, f"{macro_name}.setting")

        # Route A (interim): copy the tools; fusionscript exposes the copied
        # Lua settings table via comp.CopySettings on recent builds.
        settings = comp.CopySettings(tools) if hasattr(comp, "CopySettings") else None
        if settings is None:
            raise SessionError(
                "Programmatic macro serialization unavailable on this build. "
                "PLAN 4.2 (route B: generate .setting text directly) is the fix."
            )
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(_settings_to_setting_text(macro_name, settings))
        return _ok({"saved": out_path, "restart_note":
                    "Resolve indexes Templates at startup; restart to see it "
                    "in the Effects Library."})
    except SessionError as exc:
        return _err(exc)


# -- helpers ----------------------------------------------------------------


@mcp.tool()
def comp_io(action: str, path: str | None = None) -> str:
    """Export/import the active comp as a Lua-text .comp file.

    Actions:
      export, save the comp to `path` (default: temp dir) and return the
               path + a text preview. Ground truth for the .setting parser
               (PLAN 4.0) and for versioning comps in git.
      import, EXPERIMENTAL: paste tool settings from a .comp/.setting file
               into the active comp. Depends on build support for text paste;
               the deterministic parser (PLAN 4.0.2) is the real fix.
    """
    try:
        comp = SESSION.get_comp()
        if action == "export":
            if path is None:
                out_dir = os.path.join(tempfile.gettempdir(), "fusion-mcp-comps")
                os.makedirs(out_dir, exist_ok=True)
                name = (comp.GetAttrs() or {}).get("COMPS_Name") or "comp"
                path = os.path.join(out_dir, f"{name}.comp")
            path = path.replace("\\", "/")  # Lua-side path handling
            if not comp.Save(path):
                raise SessionError(
                    "comp.Save() failed. Embedded timeline comps may restrict "
                    "save-to-file on some builds, log the build in "
                    "FUSION-API-NOTES if you hit this."
                )
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            return _ok({"exported": path, "bytes": len(text),
                        "preview": text[:600]})

        if action == "import":
            if not path or not os.path.isfile(path):
                raise SessionError("import requires an existing file path.")
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            comp.StartUndo("MCP: import comp settings")
            try:
                ok = comp.Paste(text)
                comp.EndUndo(bool(ok))
            except Exception:
                comp.EndUndo(False)
                raise
            if not ok:
                raise SessionError(
                    "comp.Paste(text) not supported on this build. "
                    "Blocked on the deterministic parser (PLAN 4.0.2)."
                )
            return _ok({"imported": path})

        raise SessionError(f"Unknown action '{action}' (export|import).")
    except SessionError as exc:
        return _err(exc)


if os.environ.get("FUSION_MCP_DEV") == "1":

    @mcp.tool()
    def eval_fusion(code: str) -> str:
        """DEV ONLY (FUSION_MCP_DEV=1): run Python with `resolve`, `fusion`
        and `comp` preloaded. For interactively probing fusionscript behavior
        while developing new tools, never shipped to end users.

        Expression => its value is returned; statements => set `_result`
        or print(). Adopted from barckley75/resolve-claude-mcp's
        execute_resolve_code, gated behind an env flag by design."""
        import contextlib
        import io

        try:
            resolve = SESSION.ensure()
            fusion = SESSION.fusion()
            try:
                comp = SESSION.get_comp()
            except SessionError:
                comp = None
            ns = {"resolve": resolve, "fusion": fusion, "comp": comp}
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                try:
                    result = eval(compile(code, "<eval_fusion>", "eval"), ns)
                except SyntaxError:
                    exec(compile(code, "<eval_fusion>", "exec"), ns)
                    result = ns.get("_result")
            return _ok({"result": result, "stdout": buf.getvalue()})
        except Exception as exc:  # dev tool: surface everything, structured
            return _err(exc)


def _list_tools(comp) -> list[dict]:
    tools = list((comp.GetToolList(False) or {}).values())
    out = []
    for tool in tools:
        attrs = tool.GetAttrs() or {}
        conns = {}
        for key, inp in (tool.GetInputList() or {}).items():
            src = inp.GetConnectedOutput()
            if src is not None:
                conns[str(key)] = src.GetTool().Name
        out.append({
            "name": tool.Name,
            "reg_id": attrs.get("TOOLS_RegID"),
            "inputs_connected": conns,
        })
    return out


def _require_tool(comp, name: str | None):
    if not name:
        raise SessionError(t("tool_name_required"))
    tool = comp.FindTool(name)
    if tool is None:
        raise SessionError(t("tool_not_found", name=name))
    return tool


def _require_input(tool, input_name: str | None):
    if not input_name:
        raise SessionError("input_name is required.")
    inp = getattr(tool, input_name, None)
    if inp is None:
        raise SessionError(t("input_not_found", input=input_name, tool=tool.Name))
    return inp


def _settings_to_setting_text(macro_name: str, settings) -> str:
    """Placeholder serializer, replaced by deterministic route B (PLAN 4.2)."""
    return str(settings)


if __name__ == "__main__":
    mcp.run()
