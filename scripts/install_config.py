"""Merge fusion-mcp into the Claude Desktop config without clobbering it."""
import json
import os
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(os.environ["APPDATA"], "Claude", "claude_desktop_config.json")
PYTHON = os.path.join(REPO, "venv", "Scripts", "python.exe")


def main() -> int:
    if not os.path.isfile(PYTHON):
        print("ERROR: venv python not found, run install.bat from the repo root.")
        return 1
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    data = {}
    if os.path.isfile(CONFIG):
        shutil.copyfile(CONFIG, CONFIG + ".bak")
        try:
            with open(CONFIG, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except (json.JSONDecodeError, OSError):
            print("WARNING: existing config unreadable, starting fresh (backup saved).")
            data = {}
    servers = data.setdefault("mcpServers", {})
    servers["fusion-mcp"] = {
        "command": PYTHON,
        "args": ["-m", "src.server"],
        "env": {"PYTHONPATH": REPO},
    }
    with open(CONFIG, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    print("Claude Desktop config updated (backup: claude_desktop_config.json.bak)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
