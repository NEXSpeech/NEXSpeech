"""Filesystem locations for NEX, in development and in the frozen (PyInstaller) desktop app."""
import os
import sys
from pathlib import Path
from typing import Optional

_MODEL_FILES = ("model.bin", "config.json", "vocabulary.txt", "tokenizer.json")
_app_data_override: Optional[Path] = None


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def resource_dir() -> Path:
    if is_frozen():
        return Path(sys._MEIPASS)
    return Path(__file__).parent.parent


def frontend_dir() -> Path:
    return resource_dir() / "frontend"


def use_app_data_dir(d: Path) -> None:
    """Put everything under app data (lock, DB, logs, downloaded models) in d instead. For --smoke."""
    global _app_data_override
    _app_data_override = Path(d)


def app_data_dir() -> Path:
    if _app_data_override is not None:
        d = _app_data_override
    elif sys.platform == "darwin":
        d = Path.home() / "Library" / "Application Support" / "NEX"
    elif sys.platform == "win32":
        d = Path(os.environ["APPDATA"]) / "NEX"
    else:
        d = Path.home() / ".local" / "share" / "NEX"
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_dir() -> Optional[Path]:
    """Where downloaded models live in the packaged app; None in dev (Hugging Face's default cache)."""
    if not is_frozen():
        return None
    d = app_data_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def bundled_model_dir(size: str) -> Optional[Path]:
    """A complete model shipped inside the app bundle, if there is one (frozen builds only)."""
    if not is_frozen():
        return None
    d = resource_dir() / "models" / size
    return d if all((d / f).is_file() for f in _MODEL_FILES) else None


def log_dir() -> Path:
    d = app_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d
