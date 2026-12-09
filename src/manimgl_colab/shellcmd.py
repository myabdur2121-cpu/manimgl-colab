"""The ``!manimgl`` shell command.

Installs a tiny launcher on PATH so a plain shell cell —

    !manimgl scene.py MyScene -w --hd

— runs the ORIGINAL ManimGL CLI from the isolated environment, with the
currently selected manimgl-colab backend (GPU or CPU) applied. Nothing is
wrapped or restyled: the original tqdm progress bars, the original flags,
the original output. Only the environment is prepared, exactly as the
``%%manimgl`` magic prepares it.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

from . import paths

_LAUNCHER = '''#!/usr/bin/env python3
"""manimgl launcher installed by manimgl-colab (original CLI, right env)."""
import os
import sys

from manimgl_colab import backends, paths

try:
    env = backends.render_env(backends.get_backend())
except Exception:
    try:
        env = backends.render_env("cpu")
        print("manimgl-colab: GPU backend not prepared - running on CPU "
              "(run mc.use_gpu() first for the GPU)", file=sys.stderr)
    except Exception:
        env = dict(os.environ)

binary = str(paths.ENV_DIR / "bin" / "manimgl")
if not os.path.exists(binary):
    sys.exit("manimgl-colab: isolated ManimGL not found - run mc.setup() "
             "first")
os.execve(binary, [binary] + sys.argv[1:], env)
'''


def install_shell_command(quiet: bool = False) -> Path | None:
    """Put the ``manimgl`` launcher on PATH. Returns its path, or None."""
    for directory in ("/usr/local/bin", str(Path.home() / ".local/bin")):
        target = Path(directory) / "manimgl"
        try:
            Path(directory).mkdir(parents=True, exist_ok=True)
            target.write_text(_LAUNCHER)
            target.chmod(target.stat().st_mode | stat.S_IEXEC
                         | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
            continue
        if not quiet:
            print(f"🖥️ shell command ready: !manimgl scene.py Scene -w "
                  f"(original CLI, {target})")
        return target
    if not quiet:
        print("⚠️ could not place the manimgl launcher on PATH")
    return None
