"""manimgl-colab — ManimGL (3b1b) on Google Colab with honest CPU/GPU switching.

Quick start::

    import manimgl_colab as mc

    mc.setup()               # one engine for both backends (no LaTeX)
    mc.backend("gpu")        # strict, verified NVIDIA switch (or "cpu")
    mc.install_latex()       # optional; slim=False for the complete set

Then render with the ManimCE-style cell magic::

    %%manimgl -qm MyScene
    from manimlib import *

    class MyScene(Scene):
        ...
"""

from __future__ import annotations

from .autocomplete import enable_autocomplete
from .backends import (
    detect_nvidia_gpu,
    nvenc_available,
    status_report,
    get_backend,
    prepare_gpu,
    probe,
    set_backend,
    status,
)
from .installer import (
    create_virtual_environment,
    download_manimgl,
    install_manimgl,
    install_pip,
    install_system_dependencies,
    patch_manimgl_source,
    prepare_directories,
    setup,
    verify_installation,
)
from .latex import install_latex, is_latex_installed
from .fontkit import FAMILIES as font_families, install_fonts, use_font
from .magic import register_magics


def backend(name: str | None = None, *, force: bool = False):
    """Get or set the default backend.

    ``mc.backend()`` returns the current default ("cpu" or "gpu").
    ``mc.backend("gpu")`` switches (with strict NVIDIA verification).
    """
    if name is None:
        return get_backend()
    return set_backend(name, force=force)


def use_gpu(*, force: bool = False):
    """Switch rendering to the NVIDIA GPU (strict: fails loudly without one)."""
    return set_backend("gpu", force=force)


def use_cpu():
    """Switch rendering to the CPU (llvmpipe software renderer)."""
    return set_backend("cpu")


def warm(enable: bool = True):
    """Keep the render engine preloaded for <1s render starts.

    ``mc.warm()`` starts the warm worker (one-time ~engine-import cost);
    ``mc.warm(False)`` stops it.  Renders keep full process isolation —
    each one runs in a fresh fork of the pristine preloaded worker.
    """
    from . import warmup as _warm_module

    if enable:
        return _warm_module.start()  # current default backend
    return _warm_module.stop()


def turbo(enable: bool = True):
    """Opt-in TURBO frame path: NV12 colour conversion on the GPU.

    Halves the data every frame drags through the GPU->CPU->ffmpeg pipe
    and removes ffmpeg's CPU-side colour conversion (measured ~2x faster
    4K renders on a T4; output decodes identical to the classic path).

    Requires the GPU backend with working NVENC — strict policy: a turbo
    render that cannot run on the GPU fails loudly instead of silently
    falling back.  Per-cell override: ``--turbo`` / ``--no-turbo``.
    """
    from .backends import set_turbo, turbo_default

    set_turbo(enable)
    state = "ON" if turbo_default() else "OFF"
    print(f"TURBO (NV12 on GPU) session default: {state}")
    return turbo_default()


def vec(enable: bool = True):
    """VEC surface patch (default ON): batched surface point generation.

    ManimGL builds every Surface point-by-point in Python; this patch
    evaluates the whole grid in one numpy call (~35x faster surface
    construction on a T4), verifies three sample points against the
    original formula and silently falls back to the exact per-point
    path for uv_funcs that cannot take arrays — frames are identical
    either way.  ``mc.vec(False)`` or ``--no-vec`` disables it.
    """
    from .backends import set_vec, vec_default

    set_vec(enable)
    print(f"VEC (batched surfaces) session default: "
          f"{'ON' if vec_default() else 'OFF'}")
    return vec_default()


def plugins(*packages: str):
    """Install extra pip packages into the isolated render environment.

    Scenes render in their own venv — a plain ``!pip install`` in the
    notebook never reaches them. Use this for anything your scenes
    import beyond ManimGL::

        mc.plugins("pandas", "scipy")

    Also available at setup time: ``mc.setup(plugins=["pandas"])``.
    """
    from .installer import install_plugins

    install_plugins(packages)


def cache(enable: bool = True):
    """Smart scene cache (default ON): skip re-rendering what hasn't changed.

    Each successful render is remembered per scene.  Re-running an
    unchanged cell replays the cached video instantly; appending code to
    the end of a cell renders only the new ``self.play`` calls and joins
    them onto the cached head losslessly.  Any other edit re-renders in
    full.  Known limits: external asset changes and unseeded randomness
    are invisible to the cache — use ``--no-cache`` for such scenes.
    ``mc.cache(False)`` turns it off for the session; ``mc.cache_clear()``
    wipes stored renders.
    """
    from .scene_cache import cache_default, set_cache

    set_cache(enable)
    print(f"Smart scene cache session default: "
          f"{'ON' if cache_default() else 'OFF'}")
    return cache_default()


def cache_clear():
    """Delete every cached scene render; returns how many were removed."""
    from .scene_cache import clear

    removed = clear()
    print(f"Scene cache cleared ({removed} scene{'s' if removed != 1 else ''}).")
    return removed


__all__ = [
    "backend",
    "cache",
    "cache_clear",
    "create_virtual_environment",
    "detect_nvidia_gpu",
    "download_manimgl",
    "enable_autocomplete",
    "get_backend",
    "install_latex",
    "install_fonts",
    "use_font",
    "font_families",
    "install_manimgl",
    "install_pip",
    "install_system_dependencies",
    "is_latex_installed",
    "patch_manimgl_source",
    "prepare_directories",
    "nvenc_available",
    "plugins",
    "prepare_gpu",
    "probe",
    "status_report",
    "register_magics",
    "set_backend",
    "setup",
    "status",
    "turbo",
    "use_cpu",
    "use_gpu",
    "vec",
    "warm",
    "verify_installation",
]

__version__ = "2.12.0"
