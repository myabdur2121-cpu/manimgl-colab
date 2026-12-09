# Why this stack bets on ManimGL

A fair question, asked often enough to answer in one place: ManimGX is a
young, fast, Rust-cored engine — why keep tuning ManimGL instead of
switching? Short answer: **on the workloads this repo exists for, a tuned
ManimGL stack already matches or beats it, and the places where it wins
are the places an engine can't be reached from the outside.**

Everything below was measured on Colab T4s, same session for every A/B,
with matched scenes, resolutions, frame rates and encoder settings. The
full tables live in this repo's `docs/performance.md` and in the
cross-engine section of
[Manimgx-colub's benchmark report](https://github.com/myabdur2121-cpu/Manimgx-colub/blob/main/colab/benchmark-report.md)
— wins *and* losses, both published.

## The scoreboard (T4, 60 fps, end-to-end)

| scene | ManimGX | this stack |
|---|---|---|
| 2-D shapes, HD | 5.6 s | 5.8 s (tie) |
| surface, HD | 6.1 s | 5.5–6.1 s (tie/win) |
| surface, **4K** | 23.0 s | **14.2 s (1.6×)** |

Files: the NVENC pipeline writes ~14× smaller MP4s than `ultrafast` x264
at matched quality settings.

## Why the 4K gap exists — and why it is structural

At 4K the encoder is the critical path. Measured on ManimGX's own
telemetry (`Film.export`): 21.0 s of a 21.8 s 4K render is its x264
thread, on Colab's 2 vCPUs. We tried giving ManimGX the T4's hardware
encoder from the outside (its `FrameSink` API, raw RGBA piped to
`h264_nvenc`): **34.3 s — slower than not trying**, because ~20 GB of raw
frames through a pipe costs more than the encoder saves. Zero-copy NVENC
has to live inside the engine. ManimGL is Python all the way down, so
this stack *could* and *did* put it inside: GPU readback via PBO, NV12
conversion, NVENC — that is the 1.6×.

The same pattern repeats:

- **Warm loop.** `mc.warm()` keeps the engine resident (−30 % on HD
  iteration). We added the equivalent to the GX side as a resident
  worker (0.05 s vs 0.79 s warm re-renders) — but only for whole scenes.
- **Partial re-render.** ManimGL has `-n start,end`; ManimGX has no
  resume entry point. Our external `--append` for GX recovers 2× on
  draw-bound 4K scenes, but on updater-heavy scenes it caps at ~7 %,
  because Python-side state stepping can only be skipped by the engine
  itself (upstream request:
  [academa-labs/manimgx#117](https://github.com/academa-labs/manimgx/issues/117)).
- **Verification.** Every optimization here ships with a bit-identity
  gate (framemd5) or is rejected — the engine being open to us is what
  makes that possible.

## Where ManimGX is genuinely ahead

Honesty cuts both ways. ManimGX brings storyboards and layout inspection,
bundled Typst/mitex (zero-install LaTeX), a `--fast-updates` memoization
flag (we verified: ~23 % on an updater-heavy scene, bit-identical), and a
Rust core that needs none of this repo's readback surgery to be fast at
HD. For CE-style API users who mostly render HD, it is an excellent
choice — which is why we maintain a Colab profile for it too, with the
same ergonomics (`%%manimgx`, cache, warm worker, append) and the same
benchmark discipline.

## The actual position

Not "ManimGL is better" — rather: **this stack is an argument that the
engine you can open is the engine you can make fast.** When ManimGX grows
engine-level NVENC or a resume hook, we will measure again and update
this page; the numbers decide, not the allegiance.
