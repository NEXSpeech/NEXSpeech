"""Download the Whisper `tiny` model (Systran/faster-whisper-tiny) into packaging/models/tiny/ for bundling.

Run with the build venv: python packaging/fetch_model.py
Skips the download when all four files are already there (packaging/models/ is gitignored).
"""
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "models" / "tiny"
FILES = ("model.bin", "config.json", "vocabulary.txt", "tokenizer.json")  # what nex.paths.bundled_model_dir needs


def complete() -> bool:
    return all((OUT / f).is_file() and (OUT / f).stat().st_size > 0 for f in FILES)


def main() -> int:
    if complete():
        print(f"fetch_model: already present in {OUT}")
    else:
        from faster_whisper.utils import download_model

        OUT.mkdir(parents=True, exist_ok=True)
        print(f"fetch_model: downloading Systran/faster-whisper-tiny into {OUT}")
        download_model("tiny", output_dir=str(OUT))
    missing = [f for f in FILES if not (OUT / f).is_file()]
    if missing:
        print(f"fetch_model: FAIL: missing {', '.join(missing)} in {OUT}", file=sys.stderr)
        return 1
    for f in FILES:
        print(f"fetch_model: {f} {(OUT / f).stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
