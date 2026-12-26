---
name: gal2film-faithful
description: >-
  Faithfully export a visual novel / Galgame story segment to video using Gal2Film,
  closely reproducing native engine presentation (layers, expressions, animations,
  audio, and subtitles). Use this skill when the user wants a faithful video capture
  from game files, wants to inspect or plan a scene shot list, or needs a baseline
  source shot list before creating a director's cut.
---

# Gal2Film Faithful Export

Export a linear visual novel segment offline with `Gal2Film`, reproducing original script staging as accurately as the engine adapter supports without recording the game window.

## Prerequisites & Hard Rules

1. **Tool availability**: Verify `python -m gal2film --help` succeeds in the active Python environment (or installed `gal2film` console command), and confirm `ffmpeg` and `ffprobe` are on `PATH`. If `gal2film` is not yet installed in the environment, run from the `Gal2Film` repository root or inform the user before any package installation.
2. **Read-only game data**: Never modify, rename, or write inside the game directory or external reverse-engineering libraries. Never mix archives or language packs from different editions/releases.
3. **Engine-first gate**: Always identify the game engine BEFORE invoking `list`, `audit`, `inspect`, or `plan`.
4. **No overfitting hacks**: Preserve single-scene script quirks faithfully in the source shot list rather than adding special-case workarounds in the engine layer.

## Workflow

### 1. Identify Engine & Edition (Mandatory First Step)

Inspect the game directory (top-level executables, archive extensions, script/language folders) and compare against the engines registered in `gal2film/engines/__init__.py` and documented in `docs/engines.md` (also see [references/engines-and-qa.md](./references/engines-and-qa.md)).

- If the engine is **not** supported by any registered adapter, stop immediately, state the detected engine/format, and explain what adapter support is missing. Never force an incompatible game through an existing engine adapter.
- Confirm which edition/patch directory the user intends to use (e.g., stock release vs. restored/patched asset directory, official translation vs. alternate language archive).

### 2. Locate the Target Segment & Confirm Parameters

- If the user provides a save file or story cue, locate the exact script name and 0-indexed start row.
- Use `list` and `inspect` to identify the natural start and end rows (`--start`, `--end`, both 0-indexed and inclusive):

```sh
python -m gal2film --game "<game_dir>" --engine "<engine>" list
python -m gal2film --game "<game_dir>" --engine "<engine>" inspect "<script>" --start 0 --end 30
```

- Confirm with the user before rendering:
  - Script name and exact start/end rows (show boundary lines if ambiguous).
  - Language (`--lang zh-CN` default, or `--lang en`).
  - Subtitle mode: default external sidecar SRT (`--no-burn`) or burned-in subtitles (`--burn`, which requires `libass` and refuses to run if a same-name `.srt` already exists).
  - Whether to keep narration (default) or skip unvoiced monologues (`--skip-monologue`).

### 3. Generate Source Shot List & Pre-Check

Export the source shot list and inspect diagnostics without encoding:

```sh
python -m gal2film --game "<game_dir>" --engine "<engine>" plan "<script>" --start <start> --end <end> -o out/<name>-faithful.json
python -m gal2film --game "<game_dir>" analyze out/<name>-faithful.json
```

Check all of the following before rendering:
- `lang` and `text_source` match expectations.
- `notes` warnings (missing entry layers, sprite coordinate fallback, unsimulated opcodes, full-white foreground overlays). If any cut has empty `layers` intentionally, ensure `black: true` is handled appropriately.
- `diagnostics` (e.g., `se_zero_length` caused by same-frame stop/replace in the original script). Record these transparently in the final report; do not hack the engine to silence script-level bugs.
- If a visual defect looks like a genuine missing engine feature (rather than a one-off script oversight), verify root cause across multiple scripts or the game executable before proposing any engine fix (see [references/engines-and-qa.md](./references/engines-and-qa.md)).

### 4. Render & Verify the Encoded MP4

Render the video (omit `--burn` for clean MP4 + sidecar `.srt`; pass `--burn` for burned-in subtitles only):

```sh
python -m gal2film --game "<game_dir>" render out/<name>-faithful.json -o out/<name>-faithful.mp4
```

Then verify the **actual encoded MP4** (never rely solely on the shot list, preview canvas, or stream headers) using [scripts/verify_mp4.py](./scripts/verify_mp4.py):

```sh
python .agents/skills/gal2film-faithful/scripts/verify_mp4.py out/<name>-faithful.mp4 --timeline <analyze.json> --sheet <verify.png> --rows <key_rows>
```

Pass `--burn` to `verify_mp4.py` when verifying a burned-subtitle render. Confirm:
- Video is `1280x720 @ 24 fps`, `nb_frames` exactly equals the scheduled frame count, and `|video_dur - audio_dur| <= 1 AAC frame`.
- Sidecar `.srt` existence matches the chosen subtitle mode.
- Visually inspect the decoded contact sheet for layer Z-order, transparency edges, sprite placement, dynamic animations/videos, bright-background subtitle legibility, and clean ending frames.

### 5. Deliver Summary

Report the output file paths, duration/frame count, `ffprobe` sync result, decoded-frame verification highlights, and any unsimulated engine features or original-script quirks (`notes` / `diagnostics`) observed.

## Reference Links

- Command reference: `docs/usage.md`
- Engine support & adapter limits: `docs/engines.md`
- Shot list & subtitle contract: `docs/editing.md`
- Engine triage & QA checklist: [references/engines-and-qa.md](./references/engines-and-qa.md)
