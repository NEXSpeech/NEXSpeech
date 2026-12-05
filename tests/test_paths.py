import sys
from pathlib import Path

import nex
from nex import paths


def test_app_data_dir_mac(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin"); monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert paths.app_data_dir() == tmp_path / "Library/Application Support/NEX"
    assert paths.app_data_dir().is_dir()


def test_app_data_dir_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32"); monkeypatch.setenv("APPDATA", str(tmp_path))
    assert paths.app_data_dir() == tmp_path / "NEX"


def test_dev_paths(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert paths.frontend_dir() == Path(nex.__file__).parent.parent / "frontend"
    assert paths.models_dir() is None and paths.bundled_model_dir("tiny") is None


def test_frozen_bundled_model_needs_tokenizer(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False); monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    d = tmp_path / "models/tiny"; d.mkdir(parents=True)
    for f in ("model.bin", "config.json", "vocabulary.txt"): (d / f).write_text("x")
    assert paths.bundled_model_dir("tiny") is None
    (d / "tokenizer.json").write_text("x")
    assert paths.bundled_model_dir("tiny") == d
    assert paths.frontend_dir() == tmp_path / "frontend"


def test_app_data_override_moves_everything(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "_app_data_override", None)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    paths.use_app_data_dir(tmp_path / "smoke")
    assert paths.app_data_dir() == tmp_path / "smoke" and paths.app_data_dir().is_dir()
    assert paths.log_dir() == tmp_path / "smoke/logs"
    assert paths.models_dir() == tmp_path / "smoke/models"
