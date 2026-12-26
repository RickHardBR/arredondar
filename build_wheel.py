"""Empacota o plugin Arredondador de Primitivas em um arquivo `.whl` (Python Wheel)
pronto para distribuição ou instalação local no OrcaSlicer.

Uso:
  python build_wheel.py
"""

from __future__ import annotations

import base64
import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
PKG_NAME = "orcafillet"
DIST_NAME = "OrcaFillet"
VERSION = "1.1.0"


def _sha256_b64(data: bytes) -> str:
  digest = hashlib.sha256(data).digest()
  return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def build_wheel() -> Path:
  DIST_DIR.mkdir(parents=True, exist_ok=True)
  whl_path = DIST_DIR / f"{DIST_NAME}-{VERSION}-py3-none-any.whl"
  dist_info = f"{DIST_NAME}-{VERSION}.dist-info"

  plugin_src = (ROOT / "orca_fillet_plugin.py").read_bytes()
  icon_svg = (ROOT / "icon.svg").read_bytes() if (ROOT / "icon.svg").exists() else b""
  logo_png = (ROOT / "logo.png").read_bytes() if (ROOT / "logo.png").exists() else b""
  tab_icon_png = (ROOT / "tab_icon.png").read_bytes() if (ROOT / "tab_icon.png").exists() else b""
  tab_icon_svg = (ROOT / "tab_icon.svg").read_bytes() if (ROOT / "tab_icon.svg").exists() else b""
  readme = (ROOT / "README.md").read_bytes() if (ROOT / "README.md").exists() else b""

  metadata = (
    f"Metadata-Version: 2.1\n"
    f"Name: OrcaFillet\n"
    f"Version: {VERSION}\n"
    f"Summary: OrcaFillet — Estúdio 3D interativo (estilo Fusion 360) para arredondar e chanfrar arestas de primitivas e peças prontas no OrcaSlicer.\n"
    f"Author: RickHardBR\n"
    f"Project-URL: Homepage, https://orcafillet.vercel.app/\n"
    f"Project-URL: Repository, https://github.com/RickHardBR/arredondar\n"
    f"Requires-Python: >=3.10\n"
    f"Requires-Dist: numpy\n"
    f"Requires-Dist: manifold3d\n"
    f"Description-Content-Type: text/markdown\n"
    f"\n"
  ).encode("utf-8") + readme

  wheel_txt = (
    "Wheel-Version: 1.0\n"
    "Generator: build_wheel.py\n"
    "Root-Is-Purelib: true\n"
    "Tag: py3-none-any\n"
  ).encode("utf-8")

  entry_points = (
    "[orca.plugins]\n"
    f"orcafillet = {PKG_NAME}.plugin:OrcaFilletPlugin\n"
  ).encode("utf-8")

  init_py = (
    b"try:\n"
    b"  from .plugin import OrcaFilletPlugin\n"
    b"  __all__ = ['OrcaFilletPlugin']\n"
    b"except ImportError:\n"
    b"  __all__ = []\n"
  )

  files = {
    f"{PKG_NAME}/__init__.py": init_py,
    f"{PKG_NAME}/plugin.py": plugin_src,
    f"{dist_info}/METADATA": metadata,
    f"{dist_info}/WHEEL": wheel_txt,
    f"{dist_info}/entry_points.txt": entry_points,
  }
  if icon_svg:
    files[f"{PKG_NAME}/icon.svg"] = icon_svg
  if logo_png:
    files[f"{PKG_NAME}/logo.png"] = logo_png
  if tab_icon_png:
    files[f"{PKG_NAME}/tab_icon.png"] = tab_icon_png
  if tab_icon_svg:
    files[f"{PKG_NAME}/tab_icon.svg"] = tab_icon_svg

  record_lines = []
  with zipfile.ZipFile(whl_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for arcname, content in files.items():
      zf.writestr(arcname, content)
      record_lines.append(f"{arcname},sha256={_sha256_b64(content)},{len(content)}")
    record_name = f"{dist_info}/RECORD"
    record_lines.append(f"{record_name},,")
    zf.writestr(record_name, ("\n".join(record_lines) + "\n").encode("utf-8"))

  print(f"Wheel gerado: {whl_path}")
  return whl_path


if __name__ == "__main__":
  build_wheel()
