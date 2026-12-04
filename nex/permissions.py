"""macOS Accessibility permission: pynput silently does nothing when the process isn't trusted."""
import subprocess
import sys
from typing import Optional

_SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"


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
