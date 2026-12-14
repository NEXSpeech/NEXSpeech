"""Press slide keys in the focused presentation app (PowerPoint, Google Slides, Canva)."""
import os
import sys

from .profiles import PROFILES, DEFAULT_PROFILE

DRY_RUN = os.environ.get("NEX_DRY_RUN") == "1"  # log actions without pressing keys (tests, demos)
_kb = None


def prepare_main_thread():
    """Call once on the main thread, before any session starts (the desktop app does).

    pynput reads the keyboard layout (TISCopyCurrentKeyboardInputSource, TISGetInputSourceProperty)
    on its own threads: Listener._run when keys.watch starts, and Controller() on the first key press.
    With NEX's window open, macOS 26 only allows that on the main thread and kills the app otherwise
    (SIGTRAP in TSMGetInputSourceProperty). So read the layout here, once, and let pynput reuse it. A
    keyboard layout switched while NEX runs is picked up on the next start; arrows, Page Up/Down and
    Enter don't depend on it."""
    if DRY_RUN or sys.platform != "darwin":
        return
    import contextlib

    from pynput._util import darwin as util
    from pynput.keyboard import _darwin as kb

    with util.keycode_context() as layout:
        pass

    @contextlib.contextmanager
    def cached_layout():
        yield layout

    util.keycode_context = cached_layout  # used by get_unicode_to_keycode_map (Controller)
    kb.keycode_context = cached_layout  # imported by name into the listener module


def _keyboard():
    global _kb
    if _kb is None:
        from pynput.keyboard import Controller  # macOS: needs Accessibility permission

        _kb = Controller()
    return _kb


def send(action, current=None, jump_mode="number"):
    """jump_mode="number" types N + Enter (PowerPoint/Google Slides);
    "arrows" presses → / ← |N - current| times (fallback for apps without number jump)."""
    kind, n = action
    if DRY_RUN:
        return
    from pynput.keyboard import Key

    kb = _keyboard()
    if kind == "next":
        kb.tap(Key.right)
    elif kind == "prev":
        kb.tap(Key.left)
    elif kind == "goto" and jump_mode == "arrows" and current:
        key = Key.right if n > current else Key.left
        for _ in range(abs(n - current)):
            kb.tap(key)
    elif kind == "goto":
        _type_number(kb, n)
        kb.tap(Key.enter)


# macOS key codes of the top-row digits (kVK_ANSI_0..9). pynput's character-to-key map keeps the last key
# that types each character, which for digits is the numeric keypad (key codes 82-92). PowerPoint for
# Mac's slide show ignores keypad digits, so "slide 3" arrived as a bare Enter: the next slide.
_MAC_DIGIT_VK = {"0": 29, "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25}


def _type_number(kb, n):
    if sys.platform == "darwin":
        from pynput.keyboard import KeyCode

        for digit in str(n):
            kb.tap(KeyCode.from_vk(_MAC_DIGIT_VK[digit]))
    else:
        kb.type(str(n))


# The presenter's own slide keys (keyboard or a clicker, which sends PageDown/PageUp or arrows).
# Space, Enter and Backspace also move slides in PowerPoint but are skipped: they are typing keys,
# so counting them would drift whenever the presenter types in another window.
NAV_KEYS = {"right": "next", "down": "next", "page_down": "next",
            "left": "prev", "up": "prev", "page_up": "prev", "home": "first", "end": "last"}


def watch(on_move):
    """Follow the presenter's own slide keys so NEX's slide count stays right. Calls on_move(("next",
    None)), ("prev", None), ("first"|"last", None) or ("goto", n) for a typed number + Enter.
    Only these keys are interpreted, nothing is stored, and keys NEX itself pressed (injected) are
    ignored. Returns the listener (call .stop()), or None in dry-run mode."""
    if DRY_RUN:
        return None
    from pynput import keyboard

    digits = []

    def on_press(key, injected=False):
        if injected:
            return
        char, name = getattr(key, "char", None), getattr(key, "name", None)
        if char and char.isdigit():
            digits.append(char)
            return
        number = int("".join(digits)) if digits else 0
        digits.clear()
        if name == "enter" and number:
            on_move(("goto", number))
        elif name in NAV_KEYS:
            on_move((NAV_KEYS[name], None))

    listener = keyboard.Listener(on_press=on_press)
    listener.start()
    return listener


def send_shortcut(shortcut_id, profile_name=DEFAULT_PROFILE):
    """Press the shortcut key for the given profile. Respects DRY_RUN."""
    if DRY_RUN:
        return
    from pynput.keyboard import Key

    profile = PROFILES.get(profile_name, PROFILES[DEFAULT_PROFILE])
    sc = profile["shortcuts"].get(shortcut_id)
    if not sc:
        return

    kb = _keyboard()
    key_str = sc["key"]

    if "+" in key_str:
        # Modifier combo, e.g. "ctrl+l"
        parts = key_str.split("+")
        modifier = getattr(Key, parts[0] + "_l", getattr(Key, parts[0], None))
        char = parts[1]
        if modifier:
            with kb.pressed(modifier):
                kb.tap(char)
    elif key_str == "escape":
        kb.tap(Key.escape)
    else:
        kb.tap(key_str)
