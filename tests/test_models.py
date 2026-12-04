import pytest

from nex import models, paths


def boom(size, local_files_only, cache_dir):
    raise AssertionError("downloader must not be called")


def test_bundled_model_wins(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "bundled_model_dir", lambda s: tmp_path)
    assert models.resolve_model("tiny", download=boom) == str(tmp_path)


def test_cache_hit_never_goes_online():
    calls = []

    def fake(size, local_files_only, cache_dir):
        calls.append(local_files_only)
        return "/cache/tiny"

    assert models.resolve_model("tiny", download=fake) == "/cache/tiny"
    assert calls == [True]


def test_cache_miss_downloads():
    calls = []

    def fake(size, local_files_only, cache_dir):
        calls.append(local_files_only)
        if local_files_only:
            raise FileNotFoundError
        return "/dl/base"

    assert models.resolve_model("base", download=fake, probe=lambda s: None) == "/dl/base"
    assert calls == [True, False]


def test_offline_miss_raises_clear_error():
    def fake(size, local_files_only, cache_dir):
        raise OSError("network down")

    with pytest.raises(models.ModelUnavailable, match="Model small perlu diunduh sekali"):
        models.resolve_model("small", download=fake, probe=lambda s: None)


def test_failing_probe_skips_online_download():
    calls = []

    def fake(size, local_files_only, cache_dir):
        calls.append(local_files_only)
        raise FileNotFoundError

    def dead(size):
        raise TimeoutError("hub unreachable")

    with pytest.raises(models.ModelUnavailable, match="Model small perlu diunduh sekali") as ei:
        models.resolve_model("small", download=fake, probe=dead)
    assert calls == [True]
    assert isinstance(ei.value.__cause__, TimeoutError)
