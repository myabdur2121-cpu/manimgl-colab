# manimgl-colab

Clean, honest **ManimGL (3b1b/manim)** setup for **Google Colab** — with verified
GPU rendering, a ManimCE-style `%%manimgl` cell magic, rich error reports, live
progress, NVENC hardware encoding and experimental parallel rendering.

> This package targets **Google Colab only** and **ManimGL** (3b1b's engine),
> not ManimCE.

---

## Quick start

```python
# Cell 1 — install (~1 minute)
!pip install -q git+https://github.com/myabdur2121-cpu/manimgl-colab.git
import manimgl_colab as mc
mc.setup()          # installs ManimGL in an isolated venv + registers magics
```

```python
# Cell 2 — render
%%manimgl -qm MyScene
from manimlib import *

class MyScene(Scene):
    def construct(self):
        square = Square(color=BLUE).set_fill(BLUE, 0.5)
        self.play(ShowCreation(square))
        self.play(Rotate(square, PI / 2))
```

While rendering you see **one live progress card** (percent, it/s, ETA, backend
proof). When it finishes you see **the video — nothing else**. All details stay
available on demand (see *Information commands* below).

---

## `!manimgl` — the original CLI, properly wired

`mc.setup()` also puts a `manimgl` launcher on `PATH`. It is **the
original ManimGL CLI with the original progress bars** — untouched —
just run inside the isolated venv with the right backend environment
(GPU when `mc.use_gpu()` is active, with an honest CPU-fallback note
otherwise):

```sh
!manimgl /content/scene.py MyScene -w -l
!manimgl /content/scene.py --help          # anything the stock CLI does
```

Use the magic for the notebook loop (cache, inline player, error
panels); use `!manimgl` when you want the classic CLI experience or
scripts that already call it.

> ⚠️ One vanilla-GL gotcha the magic fixes but the raw CLI keeps: a scene
> with **no `self.play()`** makes `manimgl -w` write a broken zero-frame
> MP4 (262 bytes) with exit code 0. The `%%manimgl` magic detects static
> scenes and saves a PNG instead, with a tip.

## Fonts — the kit and `use_font`

ManimGL's `Text` uses Pango and the **system's** fonts; stock Colab has
neither the Computer Modern look nor good Bengali coverage. Two calls fix
both, engine-wide:

```python
mc.install_fonts()          # ≈8 MB once, SHA-256 pinned, Fontconfig-registered
mc.use_font("CMU Serif")    # default Text font for every render; use_font(None) restores
```

| | Families installed |
|---|---|
| English | CMU Serif (the LaTeX/3b1b look) · STIX Two Text · Crimson Pro · Inter · JetBrains Mono |
| Bengali | Noto Serif Bengali · Noto Sans Bengali · Hind Siliguri · Tiro Bangla · Baloo Da 2 · Atma · Galada |

Previews: [Bengali](https://github.com/myabdur2121-cpu/Manimgx-colub/blob/main/docs/font-kit-bengali.png) ·
[English](https://github.com/myabdur2121-cpu/Manimgx-colub/blob/main/docs/font-kit-english.png) —
the same kit ships in Manimgx-colub, so both engines resolve the same names.

```python
Text("আমার সোনার বাংলা", font="Noto Serif Bengali")
```

## 📚 Documentation

| Doc | What's inside |
|---|---|
| [docs/colab-guide.md](docs/colab-guide.md) | Cell-by-cell Colab walkthrough + important gotchas (LaTeX is on-demand: `mc.install_latex()`) |
| [docs/flags-and-magics.md](docs/flags-and-magics.md) | Every flag & magic — quality/Shorts presets, `-r` vs camera vs display, `-n` partial renders |
| [docs/performance.md](docs/performance.md) | Warm mode, `--jobs`, and how to read CPU%/GPU% |
| [docs/how-it-works.md](docs/how-it-works.md) | What `mc.setup()` does inside, strict GPU proof, warm fork-server design |
| [docs/why-manimgl.md](docs/why-manimgl.md) | Why this stack bets on ManimGL — the cross-engine scoreboard, what's structural, and where ManimGX is ahead |

Sister project: [Manimgx-colub](https://github.com/myabdur2121-cpu/Manimgx-colub) —
the same treatment for **ManimGX** (GPU/wgpu engine): `%%manimgx` magic,
ManimCE-style bars and error panels, `!manimgx render`, warm worker.

## Backends: CPU ↔ GPU, honestly

```python
mc.use_cpu()         # software rendering (llvmpipe) — works on any runtime
mc.use_gpu()         # NVIDIA EGL — requires a GPU runtime (Runtime ▸ Change runtime type ▸ GPU)
mc.backend("gpu")    # same as use_gpu(); mc.backend() returns the current one
```

- Every render prints the **actual `GL_RENDERER` string** from the render
  process itself — that is the proof of what really rendered your frames.
- `use_gpu()` on a CPU runtime raises a **strict error**. There is **no silent
  fallback**: you always know which hardware you used.
- Switch any time; the choice persists per session.

### NVENC (GPU video encoding)

On GPU runtimes the encoder is probed with a **real test encode** (not just
`ffmpeg -encoders`, which lies). If NVENC genuinely works, `h264_nvenc` is used
automatically — the biggest win at `-qp`/`-qk`. If an NVENC render fails due to
driver quirks it falls back to `libx264` **once, visibly** (the log card shows
`encoder: libx264 (fallback)`).

### TURBO — NV12 on the GPU (opt-in, experimental)

Even with NVENC, the classic frame path downloads every frame as fat RGBA
(4 bytes/pixel), pushes it through a pipe and converts RGB→YUV **on the CPU**
— measured on a T4, that pixel path eats up to ~83 % of a 4K render. TURBO
converts each frame to NV12 (1.5 bytes/pixel) **on the GPU with two tiny
shader passes** before it ever leaves, so the pipe carries ~2.7× fewer bytes
and ffmpeg's CPU colour conversion disappears.

```python
mc.turbo()        # session default ON   (mc.turbo(False) to turn off)
```

or per cell: `%%manimgl -qk --turbo MyScene` / `--no-turbo`.

Measured on a Colab T4 (240 frames): 1080p 5.2 s → **3.4 s**, 4K 15.0 s →
**9.2 s**; decoded output is identical to the classic path (BT.601 matrix
matches ffmpeg's, mean pixel diff 0.04). Strict policy as always: requesting
turbo without the GPU backend or working NVENC fails **loudly before
rendering** — never a silent fallback. The log card marks honest turbo
renders with `· TURBO (NV12 on GPU)`. Implementation lives in
`src/manimgl_colab/patches/` (runtime monkeypatch pinned to ManimGL v1.7.2;
the default path is untouched).

### VEC — batched surface building (default ON)

Stock ManimGL builds every `Surface` (Sphere, Torus, wave carpets, …) with
**one Python call per grid point** — profiling a surface-heavy scene showed
~42 % of the whole render inside that single function (1.9 million calls).
VEC evaluates the whole grid in **one numpy call** (~35× faster surface
construction: 10.2 s → 0.29 s measured on a T4), in both the render and the
counting pass. Unlike TURBO this helps at **every** resolution — surface
construction cost does not depend on output size.

It is identity-preserving, so it is ON by default: the batch result is
verified against the original formula at sample grid points, and any
uv-function that cannot take arrays silently falls back to the exact
per-point path. Decoded output is bit-identical (frame diff 0 in the T4
verification). Opt out with `mc.vec(False)` or per cell with `--no-vec`.
Implementation: `src/manimgl_colab/patches/vec_surface.py` (pinned to
ManimGL v1.7.2).

### Smart scene cache (default ON)

Every successful render is remembered per scene (video + exact cell source
+ a flag signature) under `/content/manimgl_cache/`. On the next render of
the same scene:

- **Unchanged cell** → the cached video is replayed instantly — zero
  rendering. The report shows `cache: replayed unchanged scene (saved ~Ns)`.
- **You only appended `self.play(...)` lines at the end of `construct`** →
  only the new animations render (ManimGL `-n`), then the cached head and
  the fresh tail are joined with a lossless ffmpeg stream copy. The report
  shows `cache: N old + M new plays`.
- **Any other edit** (changed line, new method, module-level code, different
  quality/encoder/turbo flags) → honest full render, cache refreshed.

Correctness is guarded, not assumed: the "append" case is verified on the
AST (the only allowed difference is extra statements at the end of that
scene's `construct` body — appended code runs *after* the old plays, so the
reused head is exactly what a full render would produce), and every join is
verified frame-count-exact before it is accepted; on any doubt the scene is
simply re-rendered in full.

Known limits (documented, not hidden): the cache cannot see changes in
**external assets** (images/SVGs edited on disk without a source change)
and **unseeded randomness** makes the appended tail differ from what a full
rerun would produce. For such scenes use `--no-cache`.

Controls: `--cache` / `--no-cache` per cell, `mc.cache(False)` for the
session, `mc.cache_clear()` to wipe stored renders. Caching is skipped for
`--jobs`, `-s/--image` and manual `-n` renders.

Measured on a Colab T4 (Epic3D, 40 s of animation, 720p30): full render
56.8 s -> appending two plays re-renders in **11.3 s** (`cache: 13 old +
2 new plays`) -> re-running the unchanged cell replays in **0.4 s**. The
joined video was verified frame-count-exact, and decoded frames at the
splice are identical to a from-scratch render.

---

## `%%manimgl` — the cell magic

```
%%manimgl [flags] SceneName
```

| Flag | Meaning |
|---|---|
| `-ql` | 480p15 (low) |
| `-qm` | 720p30 (medium, good default) |
| `-qh` | 1080p60 (high) |
| `-qp` | 1440p60 (2K) |
| `-qk` | 2160p60 (4K) |
| `--draft` | 360p15 — fastest iteration |
| `--gpu` / `--cpu` | override backend for this render only |
| `--jobs N` | experimental parallel rendering (see below) |
| `--no-prerun` | skip the counting pass (progress shows it/s instead of %) |
| `--fps N` | override frame rate for any quality (e.g. `-qk --fps 30`) |
| `-s` / `--image` | render only the final frame as a PNG (poster/thumbnail) |
| `-sql` / `-sqm` / `-sqh` / `-sqk` | **Shorts presets**: the same qualities rotated to 9:16 vertical (480×854 / 720×1280 / 1080×1920 / 2160×3840); the notebook player auto-sizes to height 480 |
| `--display-width W` / `--display-height H` | notebook player size in px (one or the other — the free side follows the video's aspect; file pixels unaffected) |
| `--cold` | force the classic isolated start even when warm mode is on |
| `--turbo` / `--no-turbo` | per-cell override of the opt-in **TURBO** frame path (see below) |
| `--vec` / `--no-vec` | per-cell override of the default-on **VEC** surface patch (see below) |
| `--cache` / `--no-cache` | per-cell override of the default-on **smart scene cache** (see below) |
| `--verbose` / `-v` | stream the raw ManimGL log while rendering |
| `--ERROR` | full ManimCE-style traceback (library frames included); default shows only your code |
| `--display-width W` | video player width in px (default 640) |

Notes:

- Comments or a docstring **above** the magic line are fine — the magic is
  hoisted automatically:

  ```python
  # my experiment
  """notes to self"""
  %%manimgl -qm MyScene
  ...
  ```

- The scene class must be defined **in the cell** (each render runs in a clean
  subprocess for reproducibility).
- **Static scenes render an image, like ManimCE**: a scene with no
  `self.play(...)`/`self.wait(...)` produces a PNG still of the final frame
  automatically (ManimCE's `scene_finished` behaviour) with a hint on how to
  get a video instead.
- `%manimgl_file path.py:SceneName -qh` renders a scene from a file instead.

### Live progress

By default a cheap **prerun pass** counts total frames first, so the progress
card shows a real percentage and ETA. If a scene cannot survive the prerun pass
(rare — e.g. `TracingTail`-style updaters left attached during a `Transform`),
the render **auto-retries without prerun** and still succeeds; you just get
it/s instead of %. `--no-prerun` opts out manually.

---

## Warm mode — sub-second render starts (opt-in)

Every render runs in a fresh subprocess, which costs ~4 s of engine imports
before the first frame. ManimCE avoids this by keeping the library loaded in
the notebook kernel; warm mode gives you the same feel **without giving up
isolation**:

```python
mc.warm()          # one-time engine preload (~4s); after this, renders start in <1s
mc.warm(False)     # back to classic cold starts
%manimgl_warm on | off | status
```

How it stays safe: a resident worker inside the venv keeps `manimlib`
imported and **forks** a pristine child per render. The child applies the
render's environment, creates its own OpenGL context (GL proof still printed
per render), renders and exits — crashes kill only the child, state never
leaks between renders, and the worker auto-restarts after upgrades. Any warm
failure silently falls back to the classic cold path.

`--jobs N` is warm-aware too: the animation-counting pass and every chunk
fork from the warm worker (zero import cost each); any chunk that cannot go
warm falls back to cold on its own.

**Backends:** the EGL vendor (NVIDIA vs Mesa) is chosen and cached by glvnd
while the engine is being imported — a forked child cannot switch it later.
The worker is therefore **born for one backend** with that backend's full EGL
environment; rendering on the other backend transparently rebirths the worker
once (~one engine import), then it is warm again. The per-render GL_RENDERER
proof stays exact. As a final safety net, if a warm GPU render ever fails the
strict NVIDIA check, the worker is retired and the render is automatically
redone on the classic cold path — strict mode is never weakened.

## Live utilization in the progress card

Every render shows live **CPU utilization** (sampled from `/proc/stat`, no
dependencies); GPU renders show **GPU and CPU side by side** — e.g.
`GPU 24% · enc 3% · VRAM 1.2/15 GB · CPU 96%` — which makes the real
bottleneck visible at a glance (on free Colab the 2 vCPUs usually cap the T4
well below 100%). `%manimgl_log` records the **CPU peak** next to the GPU
peak.

## Information commands (clean output policy)

During render: **only the progress card**. After render: **only the video**
plus a one-line summary strip. Everything else is on demand, as formatted HTML:

| Command | Shows |
|---|---|
| `%manimgl_status` | backend, verified renderer, OpenGL, NVENC, LaTeX, versions |
| `%manimgl_log` | full card for the last render: timings, frames, encoder, proof — plus the raw ManimGL log in a collapsible section |
| `%manimgl_backend gpu` / `cpu` | switch backend |
| `%manimgl_download` | download the last video |

---

## Error reports

Two views:

- **Default (compact, for everyday use):** only the frames from **your cell**
  — context lines, `❱` marker, exact-expression underline — plus the final
  `ErrorType: message` line and hints. Library frames are summarized in one
  dim note.
- **`--ERROR` (full, for hard debugging):** the complete ManimCE-identical
  traceback. ManimCE prints errors with rich's traceback renderer; this view
  reproduces that renderer faithfully in HTML:

- red rounded panel titled *Traceback (most recent call last)*
- **every frame shown**, oldest first, `path:lineno in function` headers —
  your cell's frames are labelled **Your cell** with line numbers matching
  the cell exactly (the `%%manimgl` line counts as line 1)
- 3 context lines around each failing line (syntax highlighted, `❱` marker,
  highlighted background)
- the **exact failing expression red-underlined** via Python 3.11 fine-grained
  column positions — the same `co_positions()` mechanism rich uses
- chained exceptions with the standard separator sentences; `… N frames
  hidden …` middle cut beyond 100 frames; locals are not shown (rich default)
- below the CE-identical part: hint strips for known gotchas and the full raw
  log in a collapsible section

---

## `--jobs N` — experimental parallel rendering

```python
%%manimgl -qk --jobs 2 MyScene
```

Splits the scene's animations into `N` chunks (ManimGL `-n start,end` slices),
renders them in parallel processes and losslessly concatenates the results
(`ffmpeg -c copy`). The output is verified to match the serial render.

Honest caveats:

- **It needs cores.** On the free Colab T4 VM (2 vCPUs) `--jobs 2` was
  *measured slower* than serial (shapes2d 1080p60: 14.0 s vs 10.3 s) — two
  workers fight for the same two cores and each pays its own ~2 s start-up.
  The magic now warns when it sees `--jobs > 1` on a ≤2-core VM. Use it on
  **≥4 cores** (paid Colab runtimes, local machines, servers).
- Speed-up is **less than N×**: each worker still fast-forwards through the
  animations before its chunk, and the prerun/counting pass is serial.
- It pays off on **long scenes at high quality** with many animations; for
  short scenes the overhead makes it *slower*.
- Scenes must be **deterministic** (seed your randomness) and must not rely on
  state mutated across animation boundaries in ways skipping breaks — the same
  rule as ManimGL's own `-n` flag.
- CPU rendering saturates more cores this way; on GPU runtimes the win is
  smaller (the GL pipeline is shared).

### A note on "GPU utilization"

ManimGL is bottlenecked by single-threaded Python and video encoding, not by
the GPU. 100% GPU usage is not a real lever. The honest speed levers are:
NVENC encoding (automatic), `--jobs`, `--draft` while iterating, and lower
quality until the final render.

---

## LaTeX (optional, on demand)

```python
mc.install_latex()            # slim TinyTeX-style set, enough for Tex/MathTex
mc.install_latex(slim=False)  # full scheme if you need exotic packages
```

Renders using `Tex`/`TexText` fail with a clear hint until LaTeX is installed.

---

## Plugins & your own modules

Scenes render inside an **isolated environment**, so a plain `!pip install`
in the notebook never reaches them. Install what your scenes import with:

```python
mc.plugins("pandas", "scipy")            # anytime after setup
mc.setup(plugins=["pandas", "scipy"])    # or at setup time
```

Your own helper files work out of the box: anything in `/content`
(e.g. `/content/my_helpers.py`) is importable from scenes —
`from my_helpers import build_graph`.

---

## Editor comfort

`setup()` also enables an **editor bridge** so Colab's language server resolves
`manimlib` — autocomplete works and the yellow "missing import" underlines
disappear.

File helpers: `%openfile path.py:114`, `%restorefile path.py`,
`%filebackups path.py`.

---

## Upgrading

```python
!pip install -q --force-reinstall --no-deps git+https://github.com/myabdur2121-cpu/manimgl-colab.git
import sys
for name in [m for m in sys.modules if m.startswith("manimgl_colab")]:
    del sys.modules[name]
import manimgl_colab as mc
mc.register_magics()
```

## Examples

- `examples/rotating_sphere.py` — minimal 3D scene.
- `examples/ultimate_stress_test.py` — 45 s, 25 animations: streamlines, 3D
  surfaces, Lorenz attractor with tracing tails, particle fields. Renders in
  ~1 min at `-qm` and ~3 min at `-qk` on a Colab T4.

## Changelog

**2.12.0**
- **`mc.plugins("pandas", ...)` / `mc.setup(plugins=[...])`**: install extra pip packages into the isolated render environment (a notebook `!pip install` never reaches it).
- **`/content` on the scene import path**: helper modules next to the notebook (`/content/my_helpers.py`) are now importable from scenes; Colab's own PYTHONPATH no longer leaks into the render environment.
- **`-n` + `--jobs` guard**: the combination is refused loudly (jobs uses `-n` internally); the render proceeds serially honouring your `-n`.

**2.11.0**
- **Smart scene cache (default ON)**: per-scene replay/extend of the previous successful render. Unchanged cell → instant replay of the cached video; appending `self.play(...)` lines at the end of `construct` → only the new animations render (`-n`) and are joined onto the cached head with a verified lossless stream copy; any other change → honest full render. AST-guarded append detection (module-level/class edits always re-render), frame-count-verified joins (ffmpeg's silent-truncation trap is caught), encoder-fallback renders are never cached, failed renders never poison the cache. `--cache`/`--no-cache` per cell, `mc.cache(False)` per session, `mc.cache_clear()` to wipe. Skipped for `--jobs`, `-s/--image`, manual `-n`. Documented limits: external asset changes and unseeded randomness are invisible to the cache. Measured on T4: Epic3D 720p30 full 56.8 s, append-two-plays 11.3 s, unchanged replay 0.4 s; splice-point frames verified identical to a from-scratch render.

**2.10.0**
- **VEC (default ON)**: batched surface point generation — ManimGL built every Surface one Python call per grid point (`np.apply_along_axis`); profiling showed ~42 % of a surface-heavy render there. VEC evaluates the whole uv-grid in one numpy call and gives Sphere/Torus/Disk3D/Square3D numpy formulas: surface construction 10.2 s → 0.29 s (~35×) on a T4, applied in render AND counting pass, effective at every resolution. Identity-preserving: sample-point verification + automatic per-point fallback for non-array uv-functions; verified frame diff 0 vs stock. `mc.vec(False)` / `--no-vec` to disable. T4 end-to-end: surface demo 6.4→4.6 s, with TURBO 3.0 s; Epic3D 720p 91→49 s.

**2.9.0**
- **TURBO (opt-in, experimental)**: GPU-side NV12 colour conversion for the movie pipe — `mc.turbo()` session default plus `--turbo`/`--no-turbo` per cell. Two fragment-shader passes emit NV12 on the GPU (vflip folded in for free), halving pipe traffic and removing ffmpeg's CPU swscale stage. Measured on T4: 1080p 5.2→3.4 s, 4K 15.0→9.2 s, output pixel-identical (BT.601). Strict: turbo without GPU+NVENC fails loudly before rendering; log card shows `· TURBO (NV12 on GPU)` only when the render process printed its proof marker. New `patches/` area holds opt-in runtime patches pinned to ManimGL v1.7.2 — the default path is untouched.

**2.8.3**
- NVENC unlocked on Colab T4: the probe's 64x64 test frame was below NVENC's minimum dimensions, so a fully working encoder was reported unavailable. Probing at 256x144 enables automatic `h264_nvenc` — measured 1.7x faster at 1080p and 2.2x at 4K vs libx264, at zero cost. Honest libx264 fallback on images without the encode library is unchanged.

**2.8.2**
- Fix: `install_latex()` (slim) now works on current Colab images (Ubuntu 24.04 / Python 3.13) — `preview.sty` comes from the tiny `preview-latex-style` package and `standalone.cls` is extracted without pulling in the full `texlive-latex-extra`.
- Fix: a failed render no longer leaves an empty `*_temp.mp4` stub in the videos folder.
- `--gpu` on a CPU-only runtime now shows a clean one-card error (hint included) instead of an internal traceback; `--ERROR` keeps the raw view.
- `--jobs` renders now report the real total frame count in `%manimgl_log`.
- File sizes under 1 MB are shown in KB (no more "0.00 MB").
- Verified end-to-end on real Colab CPU and T4 GPU VMs (Python 3.13.18).
- All install URLs now point to the repo's new home: github.com/myabdur2121-cpu/manimgl-colab.

**2.8.1**
- New `docs/` folder: cell-by-cell Colab guide, full flags & magics reference, performance guide, and an internals walkthrough. Quick start stays in the README.

**2.8.0**
- Shorts quality presets `-sql/-sqm/-sqh/-sqk` — 9:16 vertical twins of `-ql/-qm/-qh/-qk`, with an automatic compact notebook player (`display-height 480`, overridable).

**2.7.2**
- New `--display-height H`: size the notebook player by height (width auto) — handy for vertical/Shorts renders; mutually exclusive with `--display-width`.

**2.7.1**
- Live CPU% in the progress card for every render; GPU renders show GPU% and CPU% side by side; CPU peak recorded in `%manimgl_log`.

**2.7.0**
- `--jobs N` now runs on the warm path: counting pass + all chunks fork from the warm worker (e.g. jobs=2 startup overhead ~4x faster in tests); per-chunk cold fallback; `--cold` honoured.

**2.6.0**
- Warm workers are now born per backend (glvnd seals the EGL vendor at engine import, so forked children can't switch vendors). Backend switches rebirth the worker once; a strict-GPU failure on the warm path auto-retries cold. Fixes GPU renders failing with "context is llvmpipe" under warm mode.

**2.5.1**
- Warm mode now fully supports the GPU backend: the worker is born with the NVIDIA library path (LD_LIBRARY_PATH is start-time-only) and serves both CPU and GPU renders; auto-rebirth when the GPU is prepared later.

**2.5.0**
- Opt-in warm mode (`mc.warm()` / `%manimgl_warm`): resident fork-server keeps the engine preloaded — render startup drops from ~4 s to <1 s with full per-render isolation preserved; `--cold` flag and automatic cold fallback.

**2.4.0**
- Static scenes (no animations) now auto-render a PNG image, exactly like ManimCE; `%manimgl_download` and `%manimgl_log` understand image outputs.
- New `-s` / `--image` flag: save only the final frame of any scene (fast posters/thumbnails at any quality).

**2.3.0**
- Compact error view is now the default: your frames + error line only; `--ERROR` shows the full ManimCE-identical chain.

**2.2.0**
- Error reports rebuilt to be ManimCE-identical (rich traceback port): all frames, 3-line context, exact-expression underline via `co_positions()`, cell-accurate line numbers, chained-exception separators.
- New `--fps N` flag to override frame rate at any quality.

**2.1.0**
- Live GPU monitor: on GPU renders the progress card shows real **GPU-util %**, encoder % and VRAM every second (via nvidia-smi); peak values appear in `%manimgl_log`.

**2.0.1** — added `use_gpu()` / `use_cpu()` aliases.

**2.0.0**
- ManimCE-style rich error panels (highlighted frames, collapsed library frames, hints).
- Live HTML progress card with real % + ETA (prerun pass, auto-disables when unsafe).
- NVENC auto-detection via real test encode; one-shot visible libx264 fallback.
- Experimental `--jobs N` parallel rendering with lossless concat.
- Clean-output policy: progress → video only; info via `%manimgl_log` / `%manimgl_status`.
- `%%manimgl` works under leading comments/docstrings (input transformer).
- Editor bridge auto-enabled: autocomplete + no yellow underlines.
- New flags: `--jobs`, `--no-prerun`, `--verbose`, `--ERROR`, `--display-width`.

**1.1.1** — first public release: isolated venv install, verified CPU/GPU
backends, strict no-fallback GPU errors, on-demand LaTeX, `%%manimgl` magic.

## License

MIT
