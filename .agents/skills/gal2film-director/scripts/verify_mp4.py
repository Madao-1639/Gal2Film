"""Verify an encoded Gal2Film MP4: ffprobe sync, SRT state, decoded contact sheet, and audio RMS."""
import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def _parse_window(text: str) -> tuple[float, float]:
    parts = text.split(":")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"Invalid window {text!r}, expected START:END seconds")
    start, end = float(parts[0]), float(parts[1])
    if start < 0 or end <= start:
        raise argparse.ArgumentTypeError(f"Window must satisfy 0 <= START < END: {text!r}")
    return start, end


def _decode_audio_8k(mp4: Path, ffmpeg: str) -> np.ndarray:
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(mp4), "-vn", "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(proc.stdout, dtype=np.float32)


def _print_rms(samples: np.ndarray, start_s: int, end_s: int, total_dur: float, title: str) -> None:
    sr = 8000
    print(f"\n=== {title} ===")
    for sec in range(max(0, start_s), min(end_s, int(len(samples) // sr))):
        seg = samples[sec * sr : (sec + 1) * sr]
        if len(seg) == 0:
            continue
        rms = float(np.sqrt(np.mean(seg ** 2)))
        print(f"  {sec:4d}s (T-{total_dur - sec:5.1f}s): {rms:.4f} {'#' * int(rms * 100)}")


def _build_sheet(mp4: Path, ffmpeg: str, targets: list[tuple[str, float]], out_path: Path) -> None:
    if not targets:
        return
    cols = min(4, max(1, math.ceil(math.sqrt(len(targets)))))
    rows = math.ceil(len(targets) / cols)
    tw, th = 480, 270
    sheet = Image.new("RGB", (cols * tw, rows * th), (0, 0, 0))
    draw = ImageDraw.Draw(sheet)

    with tempfile.TemporaryDirectory() as td:
        for idx, (label, ts) in enumerate(targets):
            frame_p = Path(td) / f"f{idx}.png"
            subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(mp4), "-frames:v", "1", str(frame_p)],
                check=True,
            )
            im = Image.open(frame_p).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
            gx, gy = (idx % cols) * tw, (idx // cols) * th
            sheet.paste(im, (gx, gy))
            draw.rectangle([gx, gy, gx + 230, gy + 22], fill=(0, 0, 0))
            draw.text((gx + 6, gy + 4), f"{label} @ {ts:.2f}s", fill=(255, 255, 0))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    print(f"Saved decoded contact sheet: {out_path} ({len(targets)} frames)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify encoded Gal2Film MP4 output")
    parser.add_argument("mp4", type=Path, help="Path to encoded MP4 file")
    parser.add_argument("--timeline", type=Path, help="analyze JSON path to verify scheduled frames and rows")
    parser.add_argument("--burn", action="store_true", help="Expect burned-in subtitles (no sidecar .srt)")
    parser.add_argument("--sheet", type=Path, help="Output PNG path for decoded-frame contact sheet")
    parser.add_argument("--rows", help="Comma-separated row numbers to sample (requires --timeline)")
    parser.add_argument("--times", help="Comma-separated timestamps in seconds to sample")
    parser.add_argument("--max-samples", type=int, default=16, help="Auto-sample count when --rows/--times omitted")
    parser.add_argument("--tail-rms", type=int, default=0, help="Print audio RMS for the final N seconds")
    parser.add_argument("--audio-window", action="append", type=_parse_window, default=[],
                        help="Print audio RMS for START:END seconds (repeatable)")
    args = parser.parse_args()

    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        parser.error("ffprobe and ffmpeg must be on PATH")
    if not args.mp4.is_file():
        parser.error(f"MP4 not found: {args.mp4}")

    errors: list[str] = []
    srt = args.mp4.with_suffix(".srt")
    srt_exists = srt.is_file()
    print(f"MP4: {args.mp4} ({args.mp4.stat().st_size:,} bytes)")
    print(f"Sidecar SRT exists: {srt_exists} (expected {not args.burn})")
    if args.burn and srt_exists:
        errors.append(f"Unexpected sidecar SRT alongside --burn output: {srt}")
    if not args.burn and not srt_exists:
        errors.append(f"Missing expected sidecar SRT: {srt}")

    probe = json.loads(subprocess.check_output(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(args.mp4)],
        text=True,
    ))
    v_stream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a_stream = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    v_frames = int(v_stream["nb_frames"])
    v_dur = float(v_stream["duration"])
    a_dur = float(a_stream["duration"])
    a_sr = int(a_stream["sample_rate"])
    aac_frame = 1024.0 / a_sr
    diff = abs(v_dur - a_dur)

    print(f"Video: {v_stream['width']}x{v_stream['height']} @ {v_stream['r_frame_rate']}, frames={v_frames}, dur={v_dur:.4f}s")
    print(f"Audio: {a_stream['codec_name']} {a_sr}Hz, dur={a_dur:.4f}s, |v-a|={diff:.4f}s (1 AAC frame={aac_frame:.4f}s)")
    if diff > aac_frame + 1e-6:
        errors.append(f"A/V duration mismatch {diff:.4f}s exceeds 1 AAC frame ({aac_frame:.4f}s)")

    ana = None
    if args.timeline:
        ana = json.loads(args.timeline.read_text(encoding="utf-8-sig"))
        sched_frames = int(ana["frames"])
        print(f"Scheduled frames: {sched_frames}, matches ffprobe: {v_frames == sched_frames}")
        print(f"Timeline diagnostics: {len(ana.get('diagnostics', []))}")
        if v_frames != sched_frames:
            errors.append(f"Frame count mismatch: ffprobe={v_frames} vs scheduled={sched_frames}")

    if args.tail_rms > 0 or args.audio_window:
        samples = _decode_audio_8k(args.mp4, ffmpeg)
        for lo, hi in args.audio_window:
            _print_rms(samples, int(lo), math.ceil(hi), a_dur, f"Audio RMS {lo:.1f}s..{hi:.1f}s")
        if args.tail_rms > 0:
            _print_rms(samples, int(a_dur) - args.tail_rms, math.ceil(a_dur), a_dur,
                       f"Final {args.tail_rms}s Audio RMS")

    if args.sheet:
        targets: list[tuple[str, float]] = []
        if args.times:
            for item in args.times.split(","):
                t = float(item.strip())
                targets.append((f"t={t:.2f}s", t))
        elif args.rows:
            if not ana:
                parser.error("--rows requires --timeline")
            fps = float(ana.get("fps", 24))
            by_row = {s["row"]: s for s in ana["shots"]}
            for item in args.rows.split(","):
                r = int(item.strip())
                s = by_row[r]
                sub = s.get("subtitle")
                mid_f = (sub["at"] + sub["off"]) // 2 if sub else (s["at"] + s["end"]) // 2
                targets.append((f"row {r} (f={mid_f})", mid_f / fps))
        elif ana:
            fps = float(ana.get("fps", 24))
            shots = ana["shots"]
            n = min(args.max_samples, len(shots))
            idxs = sorted({round(i * (len(shots) - 1) / max(1, n - 1)) for i in range(n)})
            for idx in idxs:
                s = shots[idx]
                sub = s.get("subtitle")
                mid_f = (sub["at"] + sub["off"]) // 2 if sub else (s["at"] + s["end"]) // 2
                targets.append((f"row {s['row']} (f={mid_f})", mid_f / fps))
        else:
            n = max(1, args.max_samples)
            for i in range(n):
                t = (i + 0.5) * v_dur / n
                targets.append((f"sample {i + 1}", t))
        _build_sheet(args.mp4, ffmpeg, targets, args.sheet)

    if errors:
        print("\nVERIFICATION FAILED:")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)
    print("\nVERIFICATION PASSED.")


if __name__ == "__main__":
    main()
