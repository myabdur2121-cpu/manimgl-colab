"""Experimental, opt-in runtime patches for the pinned ManimGL version.

Modules here are loaded BY FILE PATH inside the isolated render process
(see error_runner.py) — they must stay self-contained: no relative imports
from manimgl_colab, only stdlib + what the render venv ships (manimlib,
moderngl, numpy).

Every patch is opt-in and leaves the default render path untouched.
"""
