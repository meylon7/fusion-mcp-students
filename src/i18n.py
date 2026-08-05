"""Bilingual (en/he) user-facing messages.

The "HE/EN switch" of a headless MCP server: every message a user actually
sees (errors, guidance) goes through t(). Default language comes from the
FUSION_MCP_LANG env var; the set_language tool flips it at runtime, so the
user can just say "switch to English" / "עבור לעברית" in chat.

Scope: user-facing strings only. Tool names, JSON keys, logs and SKILL.md
stay English, they are read by Claude, not by the person.
"""

from __future__ import annotations

import os

_SUPPORTED = ("en", "he")
_lang = os.environ.get("FUSION_MCP_LANG", "en").lower()
if _lang not in _SUPPORTED:
    _lang = "en"

MESSAGES: dict[str, dict[str, str]] = {
    "not_reachable": {
        "en": ("DaVinci Resolve is not reachable. Make sure it is running and "
               "Preferences > System > General > 'External scripting using' is "
               "set to Local. Studio edition is required."),
        "he": ("אין חיבור ל-DaVinci Resolve. ודא שהתוכנה פתוחה, ושבהעדפות "
               "(Preferences > System > General) האפשרות External scripting "
               "using מוגדרת ל-Local. נדרשת גרסת Studio."),
    },
    "no_project": {
        "en": "No project is open in Resolve. Open a project first.",
        "he": "אין פרויקט פתוח ב-Resolve. פתח פרויקט קודם.",
    },
    "no_comp": {
        "en": ("No active Fusion composition. Open the Fusion page with a clip "
               "selected (or add a Fusion Composition generator), then retry."),
        "he": ("אין קומפוזיציית Fusion פעילה. פתח את עמוד Fusion עם קליפ נבחר "
               "(או הוסף Fusion Composition), ונסה שוב."),
    },
    "python_version": {
        "en": ("Python {major}.{minor} does not match the installed Resolve. "
               "Resolve 21 pairs with Python 3.14; Resolve 18 to 19 pair "
               "with Python 3.10 to 3.12 (fusionscript ABI)."),
        "he": ("Python {major}.{minor} לא תואם ל-Resolve המותקן. "
               "Resolve 21 עובד עם Python 3.14; גרסאות 18 עד 19 עם "
               "Python בגרסה 3.10 עד 3.12 (מגבלת ABI של fusionscript)."),
    },
    "import_failed": {
        "en": ("Could not import DaVinciResolveScript. Check that DaVinci "
               "Resolve Studio is installed and that the Modules path exists: "
               "{modules}. Override with RESOLVE_SCRIPT_API / "
               "RESOLVE_SCRIPT_LIB if installed in a non-default location."),
        "he": ("ייבוא DaVinciResolveScript נכשל. ודא ש-DaVinci Resolve Studio "
               "מותקן ושנתיב ה-Modules קיים: {modules}. אם ההתקנה במיקום לא "
               "סטנדרטי, הגדר RESOLVE_SCRIPT_API / RESOLVE_SCRIPT_LIB."),
    },
    "tool_not_found": {
        "en": "Tool '{name}' not found. Use action=list.",
        "he": "הנוד '{name}' לא נמצא. השתמש ב-action=list לרשימת הנודים.",
    },
    "tool_name_required": {
        "en": "A tool name is required for this action.",
        "he": "הפעולה הזו דורשת שם נוד (tool_name).",
    },
    "input_not_found": {
        "en": ("Input '{input}' not found on '{tool}'. Input IDs differ from "
               "UI labels (e.g. StyledText, Size, Center)."),
        "he": ("הפרמטר '{input}' לא נמצא על '{tool}'. מזהי פרמטרים שונים "
               "מהתוויות ב-UI (למשל StyledText, Size, Center)."),
    },
    "frame_out_of_range": {
        "en": "Frame {frame} is outside the comp render range [{start}, {end}].",
        "he": "פריים {frame} מחוץ לטווח הרנדר של הקומפ [{start}, {end}].",
    },
    "render_failed": {
        "en": ("Render returned failure. Check the comp for errored (red) "
               "tools or missing media."),
        "he": "הרנדר נכשל. בדוק אם יש נודים אדומים (שגויים) או מדיה חסרה בקומפ.",
    },
    "no_png": {
        "en": "Render reported success but no PNG was produced.",
        "he": "הרנדר דיווח הצלחה אבל לא נוצר קובץ PNG.",
    },
    "empty_comp": {
        "en": "Comp has no tools to render. Add nodes first.",
        "he": "אין נודים בקומפ. הוסף נודים לפני רנדר.",
    },
    "lang_switched": {
        "en": "Language switched to English.",
        "he": "השפה הוחלפה לעברית.",
    },
    "lang_unsupported": {
        "en": "Unsupported language '{lang}'. Supported: en, he.",
        "he": "שפה לא נתמכת: '{lang}'. נתמכות: en, he.",
    },
}


def get_language() -> str:
    return _lang


def set_language(lang: str) -> bool:
    """Switch runtime language. Returns False for unsupported codes."""
    global _lang
    lang = (lang or "").lower()
    if lang not in _SUPPORTED:
        return False
    _lang = lang
    return True


def t(key: str, **fmt) -> str:
    entry = MESSAGES.get(key)
    if entry is None:  # unknown key: fail loud in dev, readable in prod
        return key
    text = entry.get(_lang, entry["en"])
    return text.format(**fmt) if fmt else text
