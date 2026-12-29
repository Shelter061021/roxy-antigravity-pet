from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

import psutil


class _LastInputInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]


_CATEGORIES = {
    "coding": {"antigravity", "code", "codex", "cursor", "devenv", "pycharm64", "windsurf"},
    "document": {"excel", "onenote", "powerpnt", "winword", "wps"},
    "paper": {"acrord32", "acrobat", "sumatrapdf", "zotero"},
    "video": {"mpc-hc64", "mpv", "potplayermini64", "vlc"},
    "game": {"minecraft.windows", "robloxplayerbeta"},
}
_PRIVATE_PROCESSES = {
    # Password managers
    "1password", "bitwarden", "enpass", "keepass", "keepassxc", "lastpass",
    # Remote desktop
    "anydesk", "mstsc", "parsec", "rustdesk", "sunloginclient", "teamviewer", "todesk",
    # Chat & mail
    "dingtalk", "discord", "feishu", "foxmail", "lark", "mailbird", "outlook",
    "qq", "signal", "slack", "telegram", "thunderbird", "tim", "wechat", "weixin", "wxwork",
}
_PRIVATE_TITLE_MARKERS = (
    "incognito", "inprivate", "private browsing", "无痕", "隐私", "シークレット",
    "1password", "bitwarden", "keepass", "alipay", "paypal", "网银", "银行", "收银台", "支付",
)
_BROWSERS = {"brave", "chrome", "firefox", "msedge", "opera", "vivaldi"}
_TITLE_CATEGORIES = {
    "document": ("google docs", "google sheets", "google slides", "office online"),
    "paper": ("google scholar", "arxiv.org", "谷歌学术"),
    "video": ("youtube", "bilibili", "哔哩哔哩", "netflix", "twitch"),
}


def classify_process(name: str, private_names: list[str]) -> tuple[str, bool]:
    process = name.strip().lower().removesuffix(".exe")
    ignored = {
        entry.strip().lower().removesuffix(".exe")
        for entry in private_names
        if isinstance(entry, str)
    } | _PRIVATE_PROCESSES
    if process and process in ignored:
        return "", True
    return next((category for category, names in _CATEGORIES.items() if process in names), ""), False


class WindowsActivity:
    """Read foreground identity and idle duration without reading window contents."""

    def __init__(self) -> None:
        self._user32 = None
        if sys.platform == "win32":
            self._user32 = ctypes.WinDLL("user32", use_last_error=True)
            self._user32.GetForegroundWindow.restype = wintypes.HWND
            self._user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            self._user32.GetWindowThreadProcessId.restype = wintypes.DWORD
            self._user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LastInputInfo)]
            self._user32.GetLastInputInfo.restype = wintypes.BOOL
            self._user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            self._user32.GetWindowTextW.restype = ctypes.c_int
            self._tick_count = ctypes.WinDLL("kernel32").GetTickCount
            self._tick_count.restype = wintypes.DWORD

    def foreground_handle(self) -> int:
        return int(self._user32.GetForegroundWindow() or 0) if self._user32 else 0

    def process_name(self, handle: int) -> str:
        if not self._user32 or not handle:
            return ""
        pid = wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if pid.value:
            try:
                return psutil.Process(pid.value).name()
            except psutil.Error:
                pass
        return ""

    def idle_seconds(self) -> float | None:
        if self._user32 is None:
            return None
        info = _LastInputInfo(size=ctypes.sizeof(_LastInputInfo))
        if not self._user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        return ((self._tick_count() - info.tick) & 0xFFFFFFFF) / 1000

    def browser_category(self, handle: int, process: str) -> str:
        if not self._user32 or not handle or process.lower().removesuffix(".exe") not in _BROWSERS:
            return ""
        text = ctypes.create_unicode_buffer(512)
        self._user32.GetWindowTextW(handle, text, len(text))
        title = text.value.casefold()
        if any(marker in title for marker in _PRIVATE_TITLE_MARKERS):
            return ""
        return next(
            (category for category, terms in _TITLE_CATEGORIES.items() if any(term in title for term in terms)),
            "",
        )
