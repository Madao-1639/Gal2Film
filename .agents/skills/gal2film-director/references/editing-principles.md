# Galgame Editing Principles (Distilled Field Guide)

Practical rules learned from offline visual-novel film editing with `Gal2Film`.

## 1. Camera Restraint (Anti-"Camera Fidgeting")

- **Never add movement just to feel "dynamic"**: Visual novels rely on expressive 2D illustrations, voice acting, and music. Restless creeping zooms (`1.00 -> 1.05` on every line) distract viewers and bloat video bitrate.
- **Respect native `1.0x` composition**: Two-character CGs are framed so viewers see both characters' reactions simultaneously. Repeatedly jumping between left/right/wide crops of the same static image looks jarring and softens 720p linework.
- **Never cross-dissolve between different crops of the same CG**: Blending a `1.0x` wide shot into a `1.35x` crop produces double-vision ghosting. If a crop cut is genuinely justified, use a clean hard cut (`dissolve: 0`).
- **Watch `join_camera` breaks**: `join_camera: true` only merges consecutive shots when layer filenames and layout remain identical. When a character changes expression via a different CG filename, a multi-keyframe zoom resets to `t=0` and snaps back—producing comical repeated zoom bounces.
- **Let native peaks shine**: When the original game already provides native high-res close-ups (e.g., 2x zoomed CGs) or native animations/videos, keeping surrounding dialogue calm at `1.0x` gives those peaks far stronger impact.

## 2. Narrative Pruning & Pacing

- **Cut redundancy, not emotion**:
  - Safe to prune: narration that literally describes what the viewer just saw or heard (e.g., "I noticed she was crying" right after 6 seconds of sobbing audio, or "her voice shouted over the radio" right after a radio shout), repetitive technical exposition, and side-character chatter detached from the emotional core.
  - Keep intact: protagonist exchanges, pivotal voiced performances, emotional silence beats, and story-essential transitions.
- **Event transfer discipline**: Because `order` omits rows without carrying over their audio events, audit every cut row for `music` changes/stops and `sounds` stop events, and migrate needed stops to the neighboring kept row.
- **Rhythm**: Use crisp J-cuts (`voice_offset: -0.1` to `-0.2s`) sparingly for emotional interruptions, gasps, or radio cut-ins; preserve generous pauses (`0.5–1.0s`) before and after major emotional turns.

## 3. Recipe-Level Visual & Audio Fixes

- **Stuck overlays / orphaned windows**: When the source script omits a clear command or pruning removes a radio conversation leaving a portrait window behind, filter layers cleanly via `shots: [{"at": 0, "slots": [...]}]`.
- **Flashback color tone**: Heavy desaturated sepia combined with a white oval vignette on a smiling character can read like a monochrome memorial portrait instead of a warm memory. Strip the layer filter via `scene.layers[slot].filter: ""` (with static `1.0x` scene camera) so the dreamy white vignette carries the flashback mood in natural color.
- **Zero-length SEs**: Separate conflicting same-frame SE events onto distinct slots or add small `offset` delays (e.g., `0.25–0.5s`) until `analyze` reports `diagnostics: []`.

## 4. Music Architecture & Natural Ending Sync

- **Preserve original musical storytelling**: Well-timed BGM entry points and pre-climax silent beats are core to visual-novel pacing; keep them unless a structural rewrite demands otherwise.
- **Measure real BGM curves first**: Never assume a track loops seamlessly or stays loud until its container duration:
  - Many visual-novel BGM files fade to silence 2–4 seconds before EOF and restart loudly at `0.0s`. If a scene ends 5 seconds after EOF, the viewer hears an awkward mid-sentence dropout followed by a 5-second intro restart right before fade-out.
  - Fix by trimming a few seconds of non-voiced transition/pause time so the stop cue lands cleanly before the dropout—or pacing so the second loop has meaningful runway.
- **Finish the closing BGM naturally**:
  - Do **not** cut off a closing track's natural outro with a forced `envelopes.music` drop.
  - Instead, tune non-voiced pacing and extend the closing scenic hold (especially when the scene has a slow native background scroll like drifting clouds) so the music completes its final phrase and decays naturally to silence (`RMS < 0.002`) right at the final second of the film.
- **Gentle mix polish**: Keep `ducking` subtle (`gain ~0.70–0.75`, smooth release `0.6–0.7s`) so music stays rich under dialogue; fade `ambience` beds out a few seconds before the closing musical coda so the ending resolves purely with the score.
