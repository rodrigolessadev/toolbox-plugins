"""Entrypoint pywebview do plugin quick-chat (Chat Rápido)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))
PLUGINS_ROOT = PLUGIN_DIR.parent
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

import domain
from shared.web_utils import BasePluginApi, create_plugin_window, set_window_taskbar_icon

try:
    import webview
except ImportError:
    webview = None


class QuickChatApi(BasePluginApi):
    """Bridge IPC exposta à UI pywebview."""

    def list_commands(self) -> List[Dict[str, str]]:
        return domain.get_command_catalog()

    def run_command(self, raw_input: str) -> Dict[str, Any]:
        return domain.execute_command(raw_input)


def main() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("toolbox.plugin.quickchat")
        except Exception:
            pass

    api = QuickChatApi()
    ui_index = PLUGIN_DIR / "ui" / "index.html"
    window = create_plugin_window(
        title="Quick Chat",
        entry_html=ui_index,
        js_api=api,
        plugin_dir=PLUGIN_DIR,
        width=920,
        height=680,
        min_size=(740, 560),
    )

    if webview and window:
        def on_shown() -> None:
            icon_path = PLUGIN_DIR / "ui" / "assets" / "message-square-code.ico"
            if icon_path.is_file():
                set_window_taskbar_icon(icon_path)

        window.events.shown += on_shown

    if webview:
        webview.start(debug=False)


if __name__ == "__main__":
    main()
