"""Probe head/tail RMS loudness curves and loop-silence boundaries for game BGM assets."""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

# Allow running from any working directory even before editable installation.
_REPO_ROOT = Path(__file__).resolve().parents[4]
if (_REPO_ROOT / "gal2film").is_dir() and str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from gal2film.engines import DEFAULT_ENGINE, ENGINES, open_game


def decode_mono_8k(raw: bytes, ffmpeg: str) -> np.ndarray:
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
        input=raw,
        capture_output=True,
        check=True,
    )
    return np.frombuffer(proc.stdout, dtype=np.float32)


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe head/tail RMS loudness of BGM assets")
    parser.add_argument("--game", type=Path, required=True, help="Game directory (read-only)")
    parser.add_argument("--engine", choices=ENGINES, default=DEFAULT_ENGINE, help="Engine adapter ID")
    parser.add_argument("--head", type=int, default=5, help="Head seconds to print (default: 5)")
    parser.add_argument("--tail", type=int, default=20, help="Tail seconds to print (default: 20)")
    parser.add_argument("--silence-rms", type=float, default=0.005, help="RMS threshold for tail silence")
    parser.add_argument("files", nargs="+", help="BGM asset names (e.g. BGM18A.OGG BGM27.OGG)")
    args = parser.parse_args()

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        parser.error("ffmpeg not found on PATH")

    session = open_game(args.engine, args.game)
    sr = 8000

    for name in args.files:
        raw = session.assets.read(name)
        samples = decode_mono_8k(raw, ffmpeg)
        total_sec = len(samples) / sr
        total_int = int(total_sec)
        print(f"=== {name} (duration={total_sec:.3f}s) ===")

        print(f"  Head (first {min(args.head, total_int)}s):")
        for sec in range(min(args.head, total_int)):
            seg = samples[sec * sr : (sec + 1) * sr]
            rms = float(np.sqrt(np.mean(seg ** 2)))
            print(f"    +{sec:3d}s: {rms:.4f} {'#' * int(rms * 80)}")

        tail_start = max(0, total_int - args.tail)
        print(f"  Tail (from {tail_start}s to {total_sec:.2f}s):")
        silent_from = None
        for sec in range(tail_start, total_int + 1):
            seg = samples[sec * sr : (sec + 1) * sr]
            if len(seg) == 0:
                continue
            rms = float(np.sqrt(np.mean(seg ** 2)))
            if rms < args.silence_rms:
                if silent_from is None:
                    silent_from = sec
            else:
                silent_from = None
            print(f"    {sec:4d}s: {rms:.4f} {'#' * int(rms * 80)}")

        if silent_from is not None:
            print(f"  -> Tail silence (< {args.silence_rms}) from ~{silent_from}s to {total_sec:.2f}s")
        else:
            print(f"  -> Active audio up to EOF ({total_sec:.2f}s)")


if __name__ == "__main__":
    main()
