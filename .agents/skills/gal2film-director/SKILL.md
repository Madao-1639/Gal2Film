---
name: gal2film-director
description: >-
  Design, compile, preview, render, and verify a cinematic director's cut of a visual
  novel / Galgame scene using Gal2Film recipes. Use this skill when the user wants to
  tighten pacing, prune redundant narration or side-character filler, fix script visual
  or sound defects via recipes, preserve BGM entry cues, synchronize the ending with
  the final BGM track, or produce a polished short film from a Gal2Film source shot list.
---

# Gal2Film Director's Cut

Turn a faithful `Gal2Film` source shot list into a tightly paced, naturally watchable film using declarative v1 recipes (`gal2film direct`), preserving emotional resonance and musical integrity.

## Prerequisites & Hard Rules

1. **Always compile from the source shot list**: Never stack a recipe on top of an already-directed shot list (`director_version: 1`). Every revision must compile cleanly from the original `plan` JSON.
2. **Engine-first prerequisite**: If no source shot list exists yet, first identify the engine and export one via the `gal2film-faithful` workflow.
3. **Never add motion for motion's sake**: Avoid restless camera zooming, ping-pong cropping on static 2D CGs, or cross-dissolving between different crops of the same CG. See [references/editing-principles.md](./references/editing-principles.md).
4. **Verify before and after rendering**: Always run `analyze` (`diagnostics == []`), inspect preview frames/storyboards before encoding, and run `ffprobe` + decoded frame + real audio RMS checks on the encoded MP4.

## Workflow

### 1. Audit Source Scene & Clarify Creative Constraints

Run `analyze` on the source shot list and build an act-by-act breakdown listing every row's type (`VOI` / `DLG` / `NAR`), duration, speaker, BGM cue, SE events, layers, and animations.

Clarify or honor the user's priorities:
- Target focus (e.g., keep protagonists front and center, trim side-character filler and play-by-play narration).
- Musical constraints (e.g., keep original BGM insertion/silence rows, synchronize the ending to the final BGM track).
- Subtitle style (`--burn` vs. external `.srt`).

### 2. Profile Every BGM Track Before Editing

Before finalizing row durations or pauses, inspect the actual loudness envelope and loop behavior of every BGM file used in the scene with [scripts/probe_bgm_profile.py](./scripts/probe_bgm_profile.py):

```sh
python .agents/skills/gal2film-director/scripts/probe_bgm_profile.py --game "<game_dir>" --engine "<engine>" <BGM1> <BGM2> ...
```

Record each track's:
- Total asset duration.
- Natural tail fade-out start and silence onset (e.g., a 202s track may fade over 191–198s and reach silence at 199.5s).
- Whether the track has dead silence before looping loudly back to `0s` (critical to avoid mid-dialogue dropouts and awkward 5-second loop restarts right before a BGM stop!).

### 3. Plan Cuts, Pacing, and Event Continuity

Design `order`, `rules`, and `edits` (full recipe schema is defined in `docs/editing.md`):

- **Prune with narrative discipline**:
  - Remove play-by-play narration that merely describes what the viewer already sees or hears.
  - Trim side-character tangents that dilute emotional focus while preserving clean logical transitions.
- **Check audio events on every omitted row**: `order` removes unselected rows together with their events (unlike `--skip-monologue`). If an omitted row carried a BGM change/stop or an SE stop, explicitly transfer that cue onto the adjacent kept row via `music`, `music_fade`, or `sounds`.
- **Repair script defects cleanly at recipe level**:
  - Remove stuck foreground overlays or orphaned side-character windows via `shots: [{"at": 0, "slots": [...]}]`.
  - Override mood-breaking color filters (e.g., lifeless monochrome sepia on warm flashbacks) via `scene.layers[slot].filter: ""` with a static `1.0x` scene camera.
  - Resolve every `se_zero_length` diagnostic by splitting conflicting slots or staggering `sounds[].offset` until `analyze` reports `diagnostics: []`.

### 4. Apply Restrained Framing & Musical Alignment

Follow [references/editing-principles.md](./references/editing-principles.md):
- **Framing**: Prefer native `1.0x` composition so original 2D illustrations stay crisp and native high-res close-ups/animations carry the visual peaks. Only add static framing or camera motion when it genuinely improves clarity and watchability; verify `join_camera` does not break across changing expression filenames.
- **BGM alignment**:
  - Preserve impactful original BGM entry points and silent beats.
  - Keep mid-scene BGM acts from spilling just a few seconds past a track's silence-then-loop boundary right before a stop cue.
  - For the closing BGM, **do not** chop off its natural outro with a forced `envelopes.music` fade-out. Instead, balance non-voiced pacing and the closing scenic hold so the track finishes naturally into silence right as the film ends.
- **Sound polish**: Use gentle `ducking` (e.g., `gain: 0.70–0.75`), smooth `crossfade` (`1.25–1.5s`), and low-level `ambience` aligned to actual scene timestamps (faded out before the final music coda).

### 5. Compile, Analyze, and Visually Pre-Check

Compile the recipe and analyze the resulting timeline:

```sh
python -m gal2film direct out/<name>-faithful.json --recipe out/<name>-recipe.json -o out/<name>-director.json
python -m gal2film --game "<game_dir>" analyze out/<name>-director.json
```

Iterate until:
- `diagnostics` is `[]` (zero dropped SEs, zero subtitle errors).
- Every BGM track start, stop, crossfade, and closing duration matches the measured track profiles.
- Ambience start/end timestamps match the final compiled timeline (always recompute ambience timestamps after any duration adjustment).

Then generate storyboard pages (`gal2film storyboard`) or key-frame previews and visually inspect repaired shots, filter overrides, and framed edges **before** committing to full video encoding.

### 6. Render & Run Dual Audio/Visual QA

Render the director's cut:

```sh
python -m gal2film --game "<game_dir>" render out/<name>-director.json -o out/<name>-director.mp4
```

Verify the **actual encoded MP4** with [scripts/verify_mp4.py](./scripts/verify_mp4.py):

```sh
python .agents/skills/gal2film-director/scripts/verify_mp4.py out/<name>-director.mp4 --timeline <analyze.json> --sheet <verify.png> --rows <key_rows> --tail-rms 16
```

Use `--audio-window <start>:<end>` around critical BGM stop/switch timestamps as well. Confirm:
- `nb_frames == analyze.frames`, `|v-a| <= 1 AAC frame`, subtitle mode and `.srt` state match.
- Encoded audio RMS confirms smooth BGM stops (no mid-line dropout or unwanted loop restart) and natural closing decay to silence.
- Decoded frames confirm clean repairs, warm natural color, readable subtitles, and zero framing glitches.

## Reference Links

- Recipe v1 & sound schema: `docs/editing.md`
- CLI usage & storyboard preview: `docs/usage.md`
- Distilled editing aesthetics & pitfalls: [references/editing-principles.md](./references/editing-principles.md)
