"""Resolve a Whisper model size to a local folder, offline-first.

Loading by name makes faster-whisper contact the Hugging Face Hub even when the files are cached
(75 s with the Hub unreachable); loading by folder path takes ~0.1 s.
"""
from . import paths


class ModelUnavailable(RuntimeError):
    """The model is not on disk and could not be downloaded."""


_STANDARD_SIZES = {"tiny", "tiny.en", "base", "base.en", "small", "small.en", "medium", "medium.en",
                   "large-v1", "large-v2", "large-v3"}


def _hub_repo(size: str) -> str:
    """The Hub repo faster-whisper downloads size from. Its table is private (utils._MODELS), so a faster-whisper
    upgrade may drop it: then the standard sizes still map to Systran's repos."""
    try:
        from faster_whisper.utils import _MODELS
    except ImportError:
        _MODELS = {}
    if size in _MODELS:
        return _MODELS[size]
    if size in _STANDARD_SIZES:
        return f"Systran/faster-whisper-{size}"
    return size  # already a repo id


def _probe_hub(size: str, timeout: float = 5.0) -> None:
    """Fail fast when the Hub is unreachable; raises on any error.

    huggingface_hub's own timeout is per network phase and has overshot to 8 s with a dead proxy,
    so the call also runs in a daemon thread with a hard deadline."""
    import threading

    from huggingface_hub import HfApi

    result = {}

    def run():
        try:
            HfApi().model_info(_hub_repo(size), timeout=timeout)
        except Exception as e:
            result["error"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise TimeoutError("Hugging Face Hub did not answer")
    if "error" in result:
        raise result["error"]


def resolve_model(size: str, download=None, probe=None) -> str:
    bundled = paths.bundled_model_dir(size)
    if bundled is not None:
        return str(bundled)
    if download is None:
        from faster_whisper.utils import download_model as download
    md = paths.models_dir()
    cache_dir = str(md) if md is not None else None
    try:
        return str(download(size, local_files_only=True, cache_dir=cache_dir))
    except Exception:
        pass  # cache miss
    try:
        (probe or _probe_hub)(size)
        return str(download(size, local_files_only=False, cache_dir=cache_dir))
    except Exception as e:
        raise ModelUnavailable(
            f"Model {size} perlu diunduh sekali dan butuh internet. Sambungkan ke internet lalu coba lagi.") from e
