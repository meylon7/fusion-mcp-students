"""render_preview, the visual feedback loop.

Strategy: add a temporary Saver, render exactly one frame to a temp PNG,
delete the Saver, return the file path. The server layer reads the file and
returns it to the client as image content so Claude can *see* the comp.

Invariants:
- Never touches source media; writes only under the OS temp dir.
- Wrapped in an undo group so the temporary Saver never pollutes user undo
  history or the saved comp.
- Synchronous with Wait=True; caller enforces the timeout policy (PLAN 3.3).
"""

from __future__ import annotations

import os
import tempfile
import time
import uuid

from .i18n import t
from .resolve_connection import SessionError

_SAVER_NAME = "MCP_PreviewSaver"


def render_preview_frame(comp, frame: int | None = None) -> str:
    """Render one frame of `comp` to a PNG. Returns the file path."""
    attrs = comp.GetAttrs() or {}
    render_start = attrs.get("COMPN_RenderStart")
    render_end = attrs.get("COMPN_RenderEnd")

    if frame is None:
        # Never default to 0, timeline-item comps inherit the clip's range
        # and frame 0 usually doesn't exist (FUSION-API-NOTES gotcha #4).
        frame = attrs.get("COMPN_CurrentTime", render_start)
    if render_start is not None and render_end is not None:
        if not (render_start <= frame <= render_end):
            raise SessionError(t("frame_out_of_range", frame=frame,
                                 start=render_start, end=render_end))

    out_dir = os.path.join(tempfile.gettempdir(), "fusion-mcp-previews")
    os.makedirs(out_dir, exist_ok=True)
    # Saver appends the frame number before the extension; glob after render.
    base = os.path.join(out_dir, f"preview_{uuid.uuid4().hex[:8]}_")
    clip_path = (base + ".png").replace("\\", "/")  # gotcha #5: Lua eats backslashes

    comp.StartUndo("MCP preview render")
    saver = None
    try:
        # Find the terminal tool: prefer an existing MediaOut / output node.
        target = _find_output_tool(comp)
        if target is None:
            raise SessionError(t("empty_comp"))

        saver = comp.AddTool("Saver", -32768, -32768)  # auto-position
        saver.SetAttrs({"TOOLS_Name": _SAVER_NAME})
        saver.Clip[frame] = clip_path
        saver.FindMainInput(1).ConnectTo(target.FindMainOutput(1))

        ok = comp.Render({"Start": frame, "End": frame, "Wait": True})
        if not ok:
            raise SessionError(t("render_failed"))
    finally:
        if saver is not None:
            saver.Delete()
        # Discard the undo group entirely, preview must leave no trace.
        comp.EndUndo(False)

    rendered = _newest_matching(out_dir, os.path.basename(base))
    if rendered is None:
        raise SessionError(t("no_png"))
    return rendered


def _find_output_tool(comp):
    """The tool whose output represents the comp result.

    Preference order: MediaOut (Resolve-embedded comps) > any tool with no
    downstream consumers > None.
    """
    tools = comp.GetToolList(False) or {}
    tools = list(tools.values())
    for tool in tools:
        if tool.GetAttrs().get("TOOLS_RegID") == "MediaOut":
            return tool
    consumed = set()
    for tool in tools:
        for inp in (tool.GetInputList() or {}).values():
            src = inp.GetConnectedOutput()
            if src is not None:
                consumed.add(src.GetTool().Name)
    for tool in tools:
        if tool.Name not in consumed and tool.GetAttrs().get("TOOLS_RegID") != "Saver":
            return tool
    return tools[-1] if tools else None


def _newest_matching(directory: str, prefix: str, timeout_s: float = 2.0) -> str | None:
    """Saver may name the file with frame padding; poll briefly for it."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        matches = [
            os.path.join(directory, f)
            for f in os.listdir(directory)
            if f.startswith(prefix) and f.lower().endswith(".png")
        ]
        if matches:
            return max(matches, key=os.path.getmtime)
        time.sleep(0.05)
    return None
