"""Smart scene cache — never re-render unchanged leading animations.

Per scene we keep the last successful video together with the exact cell
source and a flag signature.  On the next render of the same scene:

* identical source + flags      -> FULL HIT: the cached video is replayed
                                   instantly, zero rendering.
* the old source is an exact
  prefix of the new source
  (the user only APPENDED code) -> PARTIAL: only the new plays render
                                   (ManimGL ``-n start``), then the cached
                                   head and the fresh tail are joined with
                                   a lossless ffmpeg stream copy.
* anything else                 -> MISS: honest full render, cache refreshed.

Correctness notes (documented in the README):
- Appended code runs AFTER the old plays, so it cannot affect them — the
  reused head is exactly what a full render would produce.
- Known limits: external assets that change without a source change, and
  unseeded randomness around the splice point.  ``--no-cache`` /
  ``mc.cache(False)`` opt out per cell / per session; ``mc.cache_clear()``
  wipes everything.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from . import paths

CACHE_DIR = paths.ROOT / "manimgl_cache"

_CACHE_DEFAULT = True


def set_cache(enable: bool = True) -> None:
    """Set the session default for the smart scene cache."""
    global _CACHE_DEFAULT
    _CACHE_DEFAULT = bool(enable)


def cache_default() -> bool:
    """Current session default for the smart scene cache."""
    return _CACHE_DEFAULT


def clear() -> int:
    """Delete every cached scene; returns how many were removed."""
    if not CACHE_DIR.exists():
        return 0
    count = sum(1 for child in CACHE_DIR.iterdir() if child.is_dir())
    shutil.rmtree(CACHE_DIR, ignore_errors=True)
    return count


def _scene_dir(scene: str) -> Path:
    return CACHE_DIR / scene


def cached_video(scene: str) -> Path:
    return _scene_dir(scene) / "cached.mp4"


def load_meta(scene: str) -> dict | None:
    try:
        return json.loads(
            (_scene_dir(scene) / "meta.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None


def _appended_only_in_construct(old: str, new: str, scene: str) -> bool:
    """True only when the ONLY difference between the sources is extra
    statements appended to the END of ``scene``'s construct body.

    A plain textual-prefix check is not enough: appending *module-level*
    code (e.g. a monkeypatch of the scene class) at the end of a cell can
    change what the old plays would render — splicing the cached head in
    would then be dishonest.  The AST comparison rejects every such case:
    all top-level nodes, all other class members, and the leading
    construct statements must be structurally identical.
    """
    import ast

    try:
        old_tree, new_tree = ast.parse(old), ast.parse(new)
    except SyntaxError:
        return False

    def dump(node):  # structural identity, ignores comments/whitespace
        return ast.dump(node)

    def find_scene(tree):
        hits = [
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == scene
        ]
        return hits[0] if len(hits) == 1 else None

    old_cls, new_cls = find_scene(old_tree), find_scene(new_tree)
    if old_cls is None or new_cls is None:
        return False
    # Every top-level node except the scene class must match exactly.
    old_rest = [dump(n) for n in old_tree.body if n is not old_cls]
    new_rest = [dump(n) for n in new_tree.body if n is not new_cls]
    if old_rest != new_rest:
        return False

    def find_construct(cls):
        hits = [
            node for node in cls.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "construct"
        ]
        return hits[0] if len(hits) == 1 else None

    old_fn, new_fn = find_construct(old_cls), find_construct(new_cls)
    if old_fn is None or new_fn is None:
        return False
    # Every other class member must match exactly.
    old_members = [dump(n) for n in old_cls.body if n is not old_fn]
    new_members = [dump(n) for n in new_cls.body if n is not new_fn]
    if old_members != new_members:
        return False
    if [dump(d) for d in old_fn.decorator_list] != [
        dump(d) for d in new_fn.decorator_list
    ] or dump(old_fn.args) != dump(new_fn.args):
        return False
    # Old construct body must be an exact structural prefix of the new one.
    old_body = [dump(n) for n in old_fn.body]
    new_body = [dump(n) for n in new_fn.body]
    return (
        len(new_body) >= len(old_body)
        and new_body[: len(old_body)] == old_body
    )


def plan(scene: str, source: str, signature: str) -> tuple[str, dict | None]:
    """Decide what the cache can do: ("miss"|"full"|"partial", meta)."""
    meta = load_meta(scene)
    if (
        not meta
        or meta.get("signature") != signature
        or not cached_video(scene).exists()
    ):
        return "miss", None
    old_source = meta.get("source", "")
    if source == old_source:
        return "full", meta
    if (
        old_source
        and source.startswith(old_source)
        and isinstance(meta.get("num_plays"), int)
        and meta["num_plays"] > 0
        and _appended_only_in_construct(old_source, source, scene)
    ):
        return "partial", meta
    return "miss", None


def store(
    scene: str,
    *,
    source: str,
    signature: str,
    video: Path,
    num_plays: int,
    snapshot: dict,
) -> None:
    """Remember this render; failures must never poison the cache."""
    try:
        directory = _scene_dir(scene)
        directory.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(video, cached_video(scene))
        meta = {
            "source": source,
            "signature": signature,
            "num_plays": num_plays,
            **snapshot,
        }
        (directory / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        shutil.rmtree(_scene_dir(scene), ignore_errors=True)


def count_frames(video: Path) -> int | None:
    """Exact video frame count via ffprobe, ffmpeg-decode as fallback."""
    import re

    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v",
             "-count_frames", "-show_entries", "stream=nb_read_frames",
             "-of", "csv=p=0", str(video)],
            capture_output=True, text=True, timeout=300,
        )
        if result.returncode == 0 and result.stdout.strip().isdigit():
            return int(result.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        result = subprocess.run(
            ["ffmpeg", "-i", str(video), "-map", "0:v", "-c", "copy",
             "-f", "null", "-"],
            capture_output=True, text=True, timeout=300,
        )
        counts = re.findall(r"frame=\s*(\d+)", result.stderr)
        if result.returncode == 0 and counts:
            return int(counts[-1])
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def concat(head: Path, tail: Path, out: Path) -> bool:
    """Lossless stream-copy concat (same codec/size/fps by signature).

    ffmpeg's concat demuxer exits 0 even when an input fails mid-way,
    silently truncating the output — so success is only declared after
    verifying the joined frame count equals head + tail exactly.
    """
    work = out.with_name(out.stem + ".cachecat.mp4")
    listing = out.with_name(out.stem + ".cachecat.txt")
    try:
        expected = None
        head_frames = count_frames(head)
        tail_frames = count_frames(tail)
        if head_frames is not None and tail_frames is not None:
            expected = head_frames + tail_frames
        if expected is None:
            return False  # cannot verify honesty of the join -> full render
        listing.write_text(
            f"file '{head}'\nfile '{tail}'\n", encoding="utf-8"
        )
        result = subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
             "-f", "concat", "-safe", "0", "-i", str(listing),
             "-c", "copy", str(work)],
            capture_output=True, text=True, timeout=300,
        )
        if result.returncode != 0 or not work.exists():
            return False
        if count_frames(work) != expected:
            return False
        work.replace(out)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        for leftover in (listing, work):
            try:
                leftover.unlink()
            except OSError:
                pass
