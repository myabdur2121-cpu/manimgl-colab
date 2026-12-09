"""The Manim font kit: download once, verify SHA-256, register for every engine.

Families (all SIL OFL; CMU is also libre):

  English   CMU Serif (= the Computer Modern look; ManimGX bundles the same
            family as "New Computer Modern"), STIX Two Text, Crimson Pro,
            Inter, JetBrains Mono
  Bengali   Noto Serif Bengali, Noto Sans Bengali, Hind Siliguri,
            Tiro Bangla, Baloo Da 2, Atma, Galada

After ``install_fonts()`` the families resolve **by name** in both engines:
ManimGL's ``Text(font="CMU Serif")`` (Pango/Fontconfig) and ManimGX's
``Text(font="Noto Serif Bengali")`` (its system-font scan). Without it,
ManimGX silently falls back (Latin -> New Computer Modern, Bengali -> its
bundled fallback face) and ManimGL shows DejaVu/tofu.

Sources are version-pinned (a google/fonts commit, tagged Noto and
cm-unicode releases) and every file is SHA-256 checked, so a rerun is
reproducible and a repeat call is a fast no-op.
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path

_PIN = "1179807583d55291a13604e30b6affd988d08bb4"  # google/fonts commit
_G = f"https://raw.githubusercontent.com/google/fonts/{_PIN}/ofl"

# (url, sha256, filename)
_SINGLES = [
    (f"{_G}/notosansbengali/NotoSansBengali%5Bwdth,wght%5D.ttf",
     "dcd42978094e584a849c84a51450eeac40c8826057d566ea6d4b9627a403a05a",
     "NotoSansBengali.ttf"),
    (f"{_G}/hindsiliguri/HindSiliguri-Regular.ttf",
     "45071a7da902a74877f432722f525d00502d61aef71fca4cab3da8a23156c33d",
     "HindSiliguri-Regular.ttf"),
    (f"{_G}/hindsiliguri/HindSiliguri-Bold.ttf",
     "d135765781d1a4aebc7dd4a2af221427ec8689060121d8a48b19bca3eeb3977e",
     "HindSiliguri-Bold.ttf"),
    (f"{_G}/tirobangla/TiroBangla-Regular.ttf",
     "a763523dc3f90a71962cb8d9400b8f0a86b40b2cb01676f165101a2967127ae4",
     "TiroBangla-Regular.ttf"),
    (f"{_G}/balooda2/BalooDa2%5Bwght%5D.ttf",
     "8b62a8c4dbe659be5e4d40c19b7b3012120335b333205c5aa101b45cdb449cff",
     "BalooDa2.ttf"),
    (f"{_G}/atma/Atma-Regular.ttf",
     "3ddd9e02b4b6077b25c07f5d1f4411c9071e5030a4124d77dcd5a04fa292b921",
     "Atma-Regular.ttf"),
    (f"{_G}/atma/Atma-Bold.ttf",
     "d55399f5bcdb78f60da7dbd6c5abfdc92510154361586ad1b07bca7ee739dba6",
     "Atma-Bold.ttf"),
    (f"{_G}/galada/Galada-Regular.ttf",
     "acc22b41ee470dc542e15b5f8907c7fbebef1b9c01eb20e4127bdbf052b006ee",
     "Galada-Regular.ttf"),
    (f"{_G}/stixtwotext/STIXTwoText%5Bwght%5D.ttf",
     "7962b8b7811e6a896c9a91a0bccbb5241047770eb24d4997c5cb5fe21d5c0df2",
     "STIXTwoText.ttf"),
    (f"{_G}/crimsonpro/CrimsonPro%5Bwght%5D.ttf",
     "16aa9fb7300a93637da51fac03a071b2ff08b6bbf65f99c794c25f040b58af6a",
     "CrimsonPro.ttf"),
    (f"{_G}/inter/Inter%5Bopsz,wght%5D.ttf",
     "29160a80ff49ddcab2c97711247e08b1fab27a484a329ce8b813d820dc559031",
     "Inter.ttf"),
    (f"{_G}/jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf",
     "48715a42ec242c21e9f02692891e147d022299a52e48d5e413e1a942193ffeda",
     "JetBrainsMono.ttf"),
]

_CMU_URL = ("https://downloads.sourceforge.net/project/cm-unicode/"
            "cm-unicode/0.7.0/cm-unicode-0.7.0-ttf.tar.xz")
_CMU_SHA = "2609c14450f42d0bcd40203900afcb1d693521a9b24a18c65e14b6b0585ff150"
_CMU_FILES = ["cmunrm.ttf", "cmunbx.ttf", "cmunti.ttf", "cmunbi.ttf"]

_NSB_URL = ("https://github.com/notofonts/bengali/releases/download/"
            "NotoSerifBengali-v3.000/NotoSerifBengali-v3.000.zip")
_NSB_SHA = "3ee7ed1a48f115298ec7fd42d3d72c51fcdca6e7adceae65a0fa4f652b164795"
_NSB_WEIGHTS = ["Light", "Regular", "Medium", "SemiBold", "Bold"]

# OpenType math fonts (for `#show math.equation: set text(font: ...)`).
# New Computer Modern Math is the GX/Typst default and ships with GX;
# these five are the alternates kept at hand. CTAN URLs are unversioned,
# so the SHA-256 pin is what guarantees reproducibility there.
_MATH_SINGLES = [
    (f"{_G}/stixtwomath/STIXTwoMath-Regular.ttf",
     "562551b15b836e6e01d1b7350909baf3c8c8d83260c1190fbf4544333e6936de",
     "STIXTwoMath-Regular.ttf"),
    (f"{_G}/notosansmath/NotoSansMath-Regular.ttf",
     "3f495fe933c06786e4d5f6d86b8ee70b6753a68ee3b9d87528726de0f6e2c47d",
     "NotoSansMath-Regular.ttf"),
    ("https://github.com/firamath/firamath/releases/download/v0.3.4/"
     "FiraMath-Regular.otf",
     "2028cbd3dd4d8c0cf1608520eb4759956a83a67931d7b6d8e7c313520186e35b",
     "FiraMath-Regular.otf"),
    ("https://mirrors.ctan.org/fonts/tex-gyre-math/opentype/"
     "texgyrepagella-math.otf",
     "1f9e010f60e947d0e925910009b2ea85ad54edc7cefb106f8cdefb9ffd1d5f2f",
     "texgyrepagella-math.otf"),
    ("https://mirrors.ctan.org/fonts/tex-gyre-math/opentype/"
     "texgyretermes-math.otf",
     "e5ce42b4fe826b7ea4c0874359decf0b294439355c511a4794107a9924e2cd5a",
     "texgyretermes-math.otf"),
]

FAMILIES = {
    "English": ["CMU Serif", "STIX Two Text", "Crimson Pro", "Inter",
                "JetBrains Mono"],
    "Bengali": ["Noto Serif Bengali", "Noto Sans Bengali", "Hind Siliguri",
                "Tiro Bangla", "Baloo Da 2", "Atma", "Galada"],
    "Math": ["New Computer Modern Math (GX default, built in)",
             "STIX Two Math", "TeX Gyre Pagella Math",
             "TeX Gyre Termes Math", "Fira Math", "Noto Sans Math"],
}


def _fetch(url: str, sha256: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "manim-fontkit"})
    last: Exception | None = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
            break
        except Exception as error:  # noqa: BLE001 - retried
            last = error
    else:
        raise RuntimeError(f"download failed: {url} ({last})")
    digest = hashlib.sha256(data).hexdigest()
    if digest != sha256:
        raise RuntimeError(
            f"SHA-256 mismatch for {url}\n  expected {sha256}\n  got      {digest}")
    return data


def _font_dir() -> Path:
    system = Path("/usr/share/fonts")
    if os.access(system, os.W_OK):
        return system / "truetype/manim-kit"
    xdg = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    return xdg / "fonts/manim-kit"


def _have(path: Path, names: list[str]) -> bool:
    return all((path / name).is_file() and (path / name).stat().st_size > 0
               for name in names)


def install_fonts(quiet: bool = False) -> Path:
    """Download the font kit (once) and register it with Fontconfig.

    Returns the directory holding the TTFs. A repeat call verifies the
    files are still there and returns immediately.
    """
    dest = _font_dir()
    dest.mkdir(parents=True, exist_ok=True)
    expected = ([name for _, _, name in _SINGLES + _MATH_SINGLES]
                + _CMU_FILES
                + [f"NotoSerifBengali-{w}.ttf" for w in _NSB_WEIGHTS])
    if _have(dest, expected):
        if not quiet:
            print(f"✅ font kit already installed: {dest}")
        return dest

    if not quiet:
        print("⬇️ downloading the font kit (≈11 MB, SHA-256 verified)...")
    for url, sha, name in _SINGLES + _MATH_SINGLES:
        if not _have(dest, [name]):
            (dest / name).write_bytes(_fetch(url, sha))

    if not _have(dest, _CMU_FILES):
        archive = _fetch(_CMU_URL, _CMU_SHA)
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:xz") as tar:
            for name in _CMU_FILES:
                member = tar.extractfile(f"cm-unicode-0.7.0/{name}")
                assert member is not None
                (dest / name).write_bytes(member.read())

    if not _have(dest, [f"NotoSerifBengali-{w}.ttf" for w in _NSB_WEIGHTS]):
        archive = _fetch(_NSB_URL, _NSB_SHA)
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            for weight in _NSB_WEIGHTS:
                name = f"NotoSerifBengali-{weight}.ttf"
                with bundle.open(f"NotoSerifBengali/full/ttf/{name}") as src:
                    (dest / name).write_bytes(src.read())

    (dest / "LICENSES.txt").write_text(
        "All families are libre fonts under the SIL Open Font License\n"
        "(CMU: cm-unicode project). Sources, version-pinned:\n"
        f"- google/fonts @ {_PIN} (ofl/ directories carry each OFL.txt)\n"
        f"- {_NSB_URL}\n- {_CMU_URL}\n")

    fc_cache = shutil.which("fc-cache")
    if fc_cache:
        subprocess.run([fc_cache, "-f", str(dest)], capture_output=True)
    if not quiet:
        print(f"✅ font kit installed: {dest}")
        for group, names in FAMILIES.items():
            print(f"   {group}: " + " · ".join(names))
        print('   Use by name, e.g. Text("...", font="Noto Serif Bengali")')
    return dest




def use_font(family: str | None) -> None:
    """Set ManimGL's default ``Text`` font engine-wide (``None`` restores).

    Edits the pinned source's ``manimlib/default_config.yml`` (backed up
    on first use), so the magic, ``!manimgl`` and the CLI all pick it up.
    """
    import re

    from . import paths

    config = paths.SOURCE_DIR / "manimlib/default_config.yml"
    if not config.is_file():
        print("ManimGL source not found — run mc.setup() first.")
        return
    backup = config.with_name("default_config.yml.fontkit-original")
    if family is None:
        if backup.is_file():
            config.write_text(backup.read_text(encoding="utf-8"),
                              encoding="utf-8")
            print("✅ ManimGL default Text font restored")
        return
    text = config.read_text(encoding="utf-8")
    if not backup.is_file():
        backup.write_text(text, encoding="utf-8")
    new, count = re.subn(r"(?m)^(\s*font:\s*).*$", rf'\g<1>"{family}"',
                         text, count=1)
    if not count:
        print("No 'font:' line found in default_config.yml — not changed.")
        return
    config.write_text(new, encoding="utf-8")
    print(f'✅ ManimGL default Text font → "{family}" '
          "(use_font(None) to restore)")
