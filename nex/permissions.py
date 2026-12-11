"""macOS privacy permissions. pynput silently does nothing without them:
- Accessibility: pressing slide keys (keys.send_shortcut).
- Input Monitoring: following the presenter's own slide keys (keys.watch, a listen-only event tap)."""
import subprocess
import sys
from typing import Optional

_SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
_INPUT_MONITORING_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"


def ax_trusted(prompt: bool = False) -> bool:
    if sys.platform != "darwin":
        return True
    import HIServices  # lazy: only exists on macOS (pyobjc-framework-ApplicationServices)
    return bool(HIServices.AXIsProcessTrustedWithOptions(
        {HIServices.kAXTrustedCheckOptionPrompt: prompt}))


def accessibility_status() -> Optional[bool]:
    """None off Mac (nothing to grant), else whether this process may press keys."""
    if sys.platform != "darwin":
        return None
    return ax_trusted(False)


def open_accessibility_settings() -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", _SETTINGS_URL])


def listen_trusted() -> bool:
    """Whether this process may listen to keyboard events. Only checks: macOS shows its own dialog the first
    time keys.watch starts its listener, and the banner covers a Deny."""
    if sys.platform != "darwin":
        return True
    import Quartz  # lazy: only exists on macOS (pyobjc-framework-Quartz, a pynput dependency)
    return bool(Quartz.CGPreflightListenEventAccess())


def input_monitoring_status() -> Optional[bool]:
    """None off Mac (nothing to grant), else whether this process may follow the presenter's own keys."""
    if sys.platform != "darwin":
        return None
    return listen_trusted()


def open_input_monitoring_settings() -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", _INPUT_MONITORING_URL])
