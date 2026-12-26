# Engine Detection & Faithful QA Reference

## 1. Engine Identification Before Calling Gal2Film

Check the registered engines in `gal2film/engines/__init__.py` (`ENGINES` dict) and `docs/engines.md`.

| Engine ID | Typical Directory Fingerprints | Required Inputs | Extra Dependencies |
| --- | --- | --- | --- |
| `advhd` | `AdvHD.exe` (or similar WillPlus/AdvHD executable), `Rio.arc`, `Chip*.arc`, `BGM.arc`, `Voice.arc`, optional `zh-CN/Rio.arc`, optional root `*.dat` movies | Single-edition `*.arc` set + optional `zh-CN/Rio.arc` | `galrev.advhd` (`GALREV_ROOT` env var if not installed in Python) |
| `krkr` | `*.xp3` archives, `plugin/` containing `psbfile.dll` / `KAGParserEx.dll` / `PackinOne.dll` / `layerExDraw.dll` | Single-edition root `*.xp3` set (official archive priority; no third-party patch hook parsing) | `galrev.krkr` (`GALREV_ROOT`); Hxv4 encrypted archives also require `GAL2FILM_KRKR_HXV4_PROFILE` or `<game>/hxv4_profile.json` |

If a game directory contains none of the registered engine fingerprints (e.g., `.cpz`/`cmvs32.exe` CMVS, `.pfs` Artemis, `.rpa` Ren'Py, `.cpk`/`.pak` other engines), **stop and report** that no adapter is registered yet. Also note that `krkr` currently targets krkrz + M2 MDF (`.scn` PSB) games; classic KAG `.ks` or Cx/Cxdec V2 builds without a matching adapter/profile should be reported clearly before attempting to run `plan`.

## 2. Edition & Archive Integrity Checks

- **Single edition only**: Never combine base archives from one release with patched archives from another unless they belong to the same consistent installation.
- **Duplicate members**: Byte-identical duplicates across `.arc` files are harmless; differing duplicates indicate mixed editions and must be resolved by selecting a single clean game directory.
- **Language verification**: Confirm `lang` and `text_source` returned by `plan`/`inspect` match the requested script language (`zh-CN` via `.lng` vs. `en` embedded in `.ws2`).

## 3. Engine Gap vs. Original Script Quirk Triage

When a rendered frame looks wrong during faithful export, verify root cause before modifying code:

- **Universal engine gap** (fixable in the engine adapter + unit tests):
  - Reproduces systematically across multiple scripts (e.g., layer Z-order defined by `LAYER_ORDER.ws2`, center-anchored scaling for `scale != 1`, movie layer binding, filter/blend flags, or tween opcodes).
  - Confirmed against multiple scripts and/or engine disassembly.
  - Zero regression on existing tests (`python -B -m unittest discover -s tests -v`).
- **Single-scene script quirk** (do NOT hack in the engine):
  - Occurs because the game's own script omitted a layer-clear opcode or issued two SE commands on the same slot without a wait.
  - Confirmed that no engine opcode automatically clears it.
  - Keep faithful output faithful to the script, note it clearly in the report, and repair it only in a director recipe (`gal2film-director`).

## 4. Mandatory MP4 Verification Checklist

Always validate the encoded output file itself:
1. `ffprobe` stream check: `1280x720`, `24 fps`, `nb_frames == analyze.frames`, `|video_dur - audio_dur| <= 1024 / sample_rate` (~0.0213s at 48 kHz).
2. Subtitle mode check:
   - Default / `--no-burn`: companion `.srt` exists; decoded video frames contain NO burned subtitles.
   - `--burn`: companion `.srt` does NOT exist; decoded video frames show crisp, readable burned subtitles (including over bright skies or white flashes).
3. Decoded frame inspection: sample opening, CG transitions, sprite expression changes, dynamic/animated layers, and final frame directly via `ffmpeg` from the `.mp4`.
4. Known limits disclosure: explicitly list any unsimulated effects (e.g., mask transition textures approximated by dissolve, non-adjacent waits, or cross-script state).
