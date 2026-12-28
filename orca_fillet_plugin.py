# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "manifold3d"]
#
# [tool.orcaslicer.plugin]
# name = "OrcaFillet"
# description = "Estúdio 3D interativo (estilo Fusion 360) com booleana exata (manifold3d) para arredondar e chanfrar arestas de primitivas e peças prontas sem deformar furos ou faces."
# author = "RickHardBR"
# version = "1.1.1"
# ///
"""OrcaFillet — Plugin OrcaSlicer (arquivo único autocontido) — v0.5.0."""

from __future__ import annotations

from collections import Counter
import json
import math
import os
import re
import struct
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

Vec3 = Tuple[float, float, float]
Tri = Tuple[Vec3, Vec3, Vec3]

VALID_PRIMITIVES = ("box", "cylinder", "disk", "cone", "tube", "prism", "pyramid")
VALID_STYLES = ("fillet", "chamfer")
VALID_EDGES = ("all", "vertical", "horizontal", "top", "bottom")

BOX_EDGE_IDS = (
  "v_pp", "v_np", "v_nn", "v_pn",
  "t_py", "t_ny", "t_px", "t_nx",
  "b_py", "b_ny", "b_px", "b_nx",
)

_BOX_EDGE_FACES: Dict[str, Tuple[int, int]] = {
  "v_pp": (0, 2), "v_np": (1, 2), "v_nn": (1, 3), "v_pn": (0, 3),
  "t_py": (2, 4), "t_ny": (3, 4), "t_px": (0, 4), "t_nx": (1, 4),
  "b_py": (2, 5), "b_ny": (3, 5), "b_px": (0, 5), "b_nx": (1, 5),
}

_BOX_CORNERS = (
  (0, 2, 4, "v_pp", "t_px", "t_py"), (1, 2, 4, "v_np", "t_nx", "t_py"),
  (1, 3, 4, "v_nn", "t_nx", "t_ny"), (0, 3, 4, "v_pn", "t_px", "t_ny"),
  (0, 2, 5, "v_pp", "b_px", "b_py"), (1, 2, 5, "v_np", "b_nx", "b_py"),
  (1, 3, 5, "v_nn", "b_nx", "b_ny"), (0, 3, 5, "v_pn", "b_px", "b_ny"),
)


def _sub(a: Vec3, b: Vec3) -> Vec3:
  return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Vec3, b: Vec3) -> Vec3:
  return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(v: Vec3) -> float:
  return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _normalize(v: Vec3) -> Vec3:
  n = _norm(v)
  return (0.0, 0.0, 0.0) if n <= 1e-12 else (v[0] / n, v[1] / n, v[2] / n)


def _add_tri(tris: List[Tri], a: Vec3, b: Vec3, c: Vec3, eps: float = 1e-11) -> None:
  if _norm(_cross(_sub(b, a), _sub(c, a))) > eps:
    tris.append((a, b, c))


def _dedup_sorted(values: Iterable[float], eps: float = 1e-6) -> List[float]:
  out: List[float] = []
  for v in sorted(values):
    if not out or abs(v - out[-1]) > eps:
      out.append(v)
  return out


def _axis_samples(length: float, lo_r: float, hi_r: float, segments: int) -> List[float]:
  pts: List[float] = [0.0, length]
  segs = max(2, int(segments))
  if lo_r > 1e-5:
    lo_r = min(lo_r, length * 0.495)
    for i in range(1, segs + 1):
      pts.append(lo_r * (i / segs))
    pts.append(lo_r)
  if hi_r > 1e-5:
    hi_r = min(hi_r, length * 0.495)
    start = length - hi_r
    for i in range(segs):
      pts.append(start + hi_r * (i / segs))
    pts.append(start)
  return _dedup_sorted(pts)


def normalize_edge_config(
  primitive: str,
  edge_config: Optional[Dict[str, Dict[str, Any]]],
  default_radius: float = 0.0,
  default_style: str = "fillet",
  default_edges: str = "all",
) -> Dict[str, Dict[str, Any]]:
  if edge_config is not None and isinstance(edge_config, dict):
    result: Dict[str, Dict[str, Any]] = {}
    for eid, spec in edge_config.items():
      if not isinstance(spec, dict):
        continue
      r = float(spec.get("radius", 0.0) or 0.0)
      style = str(spec.get("style", "fillet")).lower()
      if r > 0.0 and style in VALID_STYLES:
        result[str(eid)] = {"radius": r, "style": style}
    return result

  if default_radius <= 0.0:
    return {}
  style = default_style if default_style in VALID_STYLES else "fillet"
  p = primitive.lower().strip()
  result = {}
  if p == "box":
    mapping = {
      "all": BOX_EDGE_IDS,
      "vertical": ("v_pp", "v_np", "v_nn", "v_pn"),
      "horizontal": ("t_py", "t_ny", "t_px", "t_nx", "b_py", "b_ny", "b_px", "b_nx"),
      "top": ("t_py", "t_ny", "t_px", "t_nx"),
      "bottom": ("b_py", "b_ny", "b_px", "b_nx"),
    }
    for eid in mapping.get(default_edges, BOX_EDGE_IDS):
      result[eid] = {"radius": float(default_radius), "style": style}
  else:
    if default_edges in ("all", "horizontal", "top"):
      result["top"] = {"radius": float(default_radius), "style": style}
    if default_edges in ("all", "horizontal", "bottom"):
      result["bottom"] = {"radius": float(default_radius), "style": style}
  return result


def _project_box_vertex(
  x: float, y: float, z: float, hx: float, hy: float, height: float,
  active_edges: List[Tuple[int, int, float, str]],
  active_corners: List[Tuple[int, int, int, float]],
) -> Vec3:
  d = [hx - x, hx + x, hy - y, hy + y, height - z, z]
  opp = (1, 0, 3, 2, 5, 4)

  handled_corner_faces = set()
  for fa, fb, fc, r in active_corners:
    da, db, dc = d[fa], d[fb], d[fc]
    if da < r and db < r and dc < r:
      oa, ob, oc = r - da, r - db, r - dc
      m = max(oa, ob, oc)
      dist = math.sqrt(oa * oa + ob * ob + oc * oc)
      if dist > m + 1e-9:
        sc = m / dist
        new_da, new_db, new_dc = r - oa * sc, r - ob * sc, r - oc * sc
        d[fa], d[opp[fa]] = new_da, d[opp[fa]] - (new_da - da)
        d[fb], d[opp[fb]] = new_db, d[opp[fb]] - (new_db - db)
        d[fc], d[opp[fc]] = new_dc, d[opp[fc]] - (new_dc - dc)
      handled_corner_faces.update(((fa, fb), (fb, fa), (fa, fc), (fc, fa), (fb, fc), (fc, fb)))

  d_orig = list(d)
  req_delta = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
  for fa, fb, r, style in active_edges:
    if (fa, fb) in handled_corner_faces:
      continue
    da, db = d_orig[fa], d_orig[fb]
    if da < r and db < r:
      oa, ob = r - da, r - db
      m = oa if oa >= ob else ob
      if style == "chamfer":
        s = oa + ob
        if s > m + 1e-9:
          sc = m / s
          new_da, new_db = r - oa * sc, r - ob * sc
          if new_da - da > req_delta[fa]:
            req_delta[fa] = new_da - da
          if new_db - db > req_delta[fb]:
            req_delta[fb] = new_db - db
      else:
        dist = math.sqrt(oa * oa + ob * ob)
        if dist > m + 1e-9:
          sc = m / dist
          new_da, new_db = r - oa * sc, r - ob * sc
          if new_da - da > req_delta[fa]:
            req_delta[fa] = new_da - da
          if new_db - db > req_delta[fb]:
            req_delta[fb] = new_db - db

  for f in range(6):
    if req_delta[f] > 0.0:
      d[f] += req_delta[f]
      d[opp[f]] -= req_delta[f]

  return (
    0.5 * ((hx - d[0]) + (d[1] - hx)),
    0.5 * ((hy - d[2]) + (d[3] - hy)),
    0.5 * ((height - d[4]) + d[5]),
  )


def generate_rounded_box(
  width: float, depth: float, height: float, radius: float = 0.0,
  style: str = "fillet", edges: str = "all", segments: int = 8,
  center_z: bool = False, edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  if width <= 0 or depth <= 0 or height <= 0:
    raise ValueError("As dimensões da caixa devem ser maiores que zero.")
  cfg = normalize_edge_config("box", edge_config, radius, style, edges)
  hx, hy = width * 0.5, depth * 0.5
  z_shift = -height * 0.5 if center_z else 0.0
  max_r = [width * 0.495, width * 0.495, depth * 0.495, depth * 0.495, height * 0.495, height * 0.495]
  active_edges: List[Tuple[int, int, float, str]] = []
  clamped_map: Dict[str, Tuple[float, str]] = {}
  lo_x = hi_x = lo_y = hi_y = lo_z = hi_z = 0.0

  for eid in BOX_EDGE_IDS:
    spec = cfg.get(eid)
    if not spec:
      continue
    fa, fb = _BOX_EDGE_FACES[eid]
    r = min(max(0.0, float(spec["radius"])), min(max_r[fa], max_r[fb]))
    if r <= 1e-5:
      continue
    st = str(spec.get("style", "fillet")).lower()
    if st not in VALID_STYLES:
      st = "fillet"
    active_edges.append((fa, fb, r, st))
    clamped_map[eid] = (r, st)
    if fa == 1 or fb == 1:
      lo_x = max(lo_x, r)
    if fa == 0 or fb == 0:
      hi_x = max(hi_x, r)
    if fa == 3 or fb == 3:
      lo_y = max(lo_y, r)
    if fa == 2 or fb == 2:
      hi_y = max(hi_y, r)
    if fa == 5 or fb == 5:
      lo_z = max(lo_z, r)
    if fa == 4 or fb == 4:
      hi_z = max(hi_z, r)

  active_corners: List[Tuple[int, int, int, float]] = []
  for fx, fy, fz, exy, exz, eyz in _BOX_CORNERS:
    s1, s2, s3 = clamped_map.get(exy), clamped_map.get(exz), clamped_map.get(eyz)
    if s1 and s2 and s3 and s1[1] == "fillet" and s2[1] == "fillet" and s3[1] == "fillet":
      rs = (s1[0], s2[0], s3[0])
      if max(rs) - min(rs) <= 0.15:
        active_corners.append((fx, fy, fz, min(rs)))

  has_fillet = any(st == "fillet" for _, _, _, st in active_edges)
  segs = max(2, int(segments)) if has_fillet else 1

  def axis_pts(length: float, lo_r: float, hi_r: float) -> List[float]:
    if not has_fillet:
      pts = [0.0, length]
      if lo_r > 1e-5:
        pts.append(min(lo_r, length * 0.495))
      if hi_r > 1e-5:
        pts.append(length - min(hi_r, length * 0.495))
      return _dedup_sorted(pts)
    return _axis_samples(length, lo_r, hi_r, segs)

  xs = [p - hx for p in axis_pts(width, lo_x, hi_x)]
  ys = [p - hy for p in axis_pts(depth, lo_y, hi_y)]
  zs = axis_pts(height, lo_z, hi_z)
  cache: Dict[Tuple[int, int, int], Vec3] = {}
  nx_max, ny_max, nz_max = len(xs) - 1, len(ys) - 1, len(zs) - 1

  def get_pt(ix: int, iy: int, iz: int) -> Vec3:
    key = (ix, iy, iz)
    pt = cache.get(key)
    if pt is None:
      px, py, pz = _project_box_vertex(xs[ix], ys[iy], zs[iz], hx, hy, height, active_edges, active_corners)
      pt = (px, py, pz + z_shift)
      cache[key] = pt
    return pt

  tris: List[Tri] = []

  def emit_quad(a: Vec3, b: Vec3, c: Vec3, d: Vec3) -> None:
    min1 = min(_norm(_cross(_sub(b, a), _sub(c, a))), _norm(_cross(_sub(c, a), _sub(d, a))))
    min2 = min(_norm(_cross(_sub(b, a), _sub(d, a))), _norm(_cross(_sub(c, b), _sub(d, b))))
    if min2 > min1:
      _add_tri(tris, a, b, d)
      _add_tri(tris, b, c, d)
    else:
      _add_tri(tris, a, b, c)
      _add_tri(tris, a, c, d)

  for ix in range(nx_max):
    for iy in range(ny_max):
      emit_quad(get_pt(ix, iy, nz_max), get_pt(ix + 1, iy, nz_max), get_pt(ix + 1, iy + 1, nz_max), get_pt(ix, iy + 1, nz_max))
      emit_quad(get_pt(ix, iy, 0), get_pt(ix, iy + 1, 0), get_pt(ix + 1, iy + 1, 0), get_pt(ix + 1, iy, 0))
  for iy in range(ny_max):
    for iz in range(nz_max):
      emit_quad(get_pt(nx_max, iy, iz), get_pt(nx_max, iy + 1, iz), get_pt(nx_max, iy + 1, iz + 1), get_pt(nx_max, iy, iz + 1))
      emit_quad(get_pt(0, iy, iz), get_pt(0, iy, iz + 1), get_pt(0, iy + 1, iz + 1), get_pt(0, iy + 1, iz))
  for ix in range(nx_max):
    for iz in range(nz_max):
      emit_quad(get_pt(ix, ny_max, iz), get_pt(ix, ny_max, iz + 1), get_pt(ix + 1, ny_max, iz + 1), get_pt(ix + 1, ny_max, iz))
      emit_quad(get_pt(ix, 0, iz), get_pt(ix + 1, 0, iz), get_pt(ix + 1, 0, iz + 1), get_pt(ix, 0, iz + 1))
  return tris


def _profile_offset_samples_per_end(r_bottom: float, style_bottom: str, r_top: float, style_top: str, height: float, segments: int) -> List[Tuple[float, float]]:
  samples: List[Tuple[float, float]] = []
  if r_bottom > 0.0:
    segs_b = 1 if style_bottom == "chamfer" else max(2, int(segments))
    for i in range(segs_b + 1):
      if style_bottom == "chamfer":
        samples.append((r_bottom * i, r_bottom * (1.0 - i)))
      else:
        a = (math.pi * 0.5) * (i / segs_b)
        samples.append((r_bottom * (1.0 - math.cos(a)), r_bottom * (1.0 - math.sin(a))))
  else:
    samples.append((0.0, 0.0))

  z_top_start = height - r_top
  if z_top_start > samples[-1][0] + 1e-9:
    samples.append((z_top_start, 0.0))

  if r_top > 0.0:
    segs_t = 1 if style_top == "chamfer" else max(2, int(segments))
    for i in range(1, segs_t + 1):
      if style_top == "chamfer":
        samples.append((z_top_start + r_top * i, r_top * i))
      else:
        a = (math.pi * 0.5) * (i / segs_t)
        samples.append((z_top_start + r_top * math.sin(a), r_top * (1.0 - math.cos(a))))
  elif height > samples[-1][0] + 1e-9:
    samples.append((height, 0.0))
  return samples


def _revolve_profile(profile: Sequence[Tuple[float, float]], radial_segments: int, z_shift: float = 0.0) -> List[Tri]:
  segs = max(3, int(radial_segments))
  angles = [(2.0 * math.pi * i) / segs for i in range(segs)]
  rings = [[(max(0.0, float(r)) * math.cos(a), max(0.0, float(r)) * math.sin(a), float(z) + z_shift) for a in angles] for r, z in profile]
  tris: List[Tri] = []
  for ri in range(len(rings) - 1):
    r0, r1 = rings[ri], rings[ri + 1]
    for i in range(segs):
      j = (i + 1) % segs
      _add_tri(tris, r0[i], r0[j], r1[j])
      _add_tri(tris, r0[i], r1[j], r1[i])
  if profile[0][0] > 1e-6:
    cb: Vec3 = (0.0, 0.0, profile[0][1] + z_shift)
    for i in range(segs):
      _add_tri(tris, cb, rings[0][(i + 1) % segs], rings[0][i])
  if profile[-1][0] > 1e-6:
    ct: Vec3 = (0.0, 0.0, profile[-1][1] + z_shift)
    for i in range(segs):
      _add_tri(tris, ct, rings[-1][i], rings[-1][(i + 1) % segs])
  return tris


def generate_rounded_cylinder(
  diameter: float, height: float, radius: float = 0.0, style: str = "fillet",
  edges: str = "all", segments: int = 8, radial_segments: int = 64,
  center_z: bool = False, edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  if diameter <= 0 or height <= 0:
    raise ValueError("Diâmetro e altura devem ser maiores que zero.")
  cfg = normalize_edge_config("cylinder", edge_config, radius, style, edges)
  outer_r = diameter * 0.5
  top_spec, bot_spec = cfg.get("top"), cfg.get("bottom")
  r_t, st_t = (float(top_spec["radius"]), str(top_spec["style"])) if top_spec else (0.0, "fillet")
  r_b, st_b = (float(bot_spec["radius"]), str(bot_spec["style"])) if bot_spec else (0.0, "fillet")
  r_b = min(max(0.0, r_b), outer_r * 0.99, height * 0.98)
  r_t = min(max(0.0, r_t), outer_r * 0.99, height * 0.98)
  if r_b + r_t > height * 0.99:
    sc = (height * 0.99) / (r_b + r_t)
    r_b *= sc
    r_t *= sc
  z_samples = _profile_offset_samples_per_end(r_b, st_b, r_t, st_t, height, segments)
  return _revolve_profile([(max(0.0, outer_r - inset), z) for z, inset in z_samples], radial_segments, (-height * 0.5 if center_z else 0.0))


def generate_rounded_cone(
  diameter_bottom: float, diameter_top: float, height: float, radius: float = 0.0,
  style: str = "fillet", edges: str = "all", segments: int = 8, radial_segments: int = 64,
  center_z: bool = False, edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  if diameter_bottom <= 0 or height <= 0 or diameter_top < 0:
    raise ValueError("Dimensões inválidas para o cone.")
  cfg = normalize_edge_config("cone", edge_config, radius, style, edges)
  rb, rt = diameter_bottom * 0.5, diameter_top * 0.5
  top_spec, bot_spec = cfg.get("top"), cfg.get("bottom")
  r_b = min(max(0.0, float(bot_spec["radius"])), rb * 0.85, height * 0.45) if bot_spec else 0.0
  st_b = str(bot_spec["style"]) if bot_spec else "fillet"
  r_t = min(max(0.0, float(top_spec["radius"])), rt * 0.85, height * 0.45) if (top_spec and rt > 1e-4) else 0.0
  st_t = str(top_spec["style"]) if top_spec else "fillet"

  def cone_r_at(z: float) -> float:
    return rb + (rt - rb) * max(0.0, min(1.0, z / height))

  profile: List[Tuple[float, float]] = []
  if r_b > 0.0:
    segs_b = 1 if st_b == "chamfer" else max(2, int(segments))
    for i in range(segs_b + 1):
      if st_b == "chamfer":
        z = r_b * i
        r_val = cone_r_at(z) if i == 1 else rb - r_b * (1.0 - i)
      else:
        a = (math.pi * 0.5) * (i / segs_b)
        z = r_b * (1.0 - math.cos(a))
        r_val = cone_r_at(z) - r_b * (1.0 - math.sin(a))
      profile.append((max(0.0, r_val), z))
  else:
    profile.append((rb, 0.0))

  z_top_start = height - r_t
  if z_top_start > profile[-1][1] + 1e-9:
    profile.append((cone_r_at(z_top_start), z_top_start))
  if r_t > 0.0:
    segs_t = 1 if st_t == "chamfer" else max(2, int(segments))
    for i in range(1, segs_t + 1):
      if st_t == "chamfer":
        z = z_top_start + r_t * i
        r_val = max(0.0, cone_r_at(z_top_start) - r_t * i)
      else:
        a = (math.pi * 0.5) * (i / segs_t)
        z = z_top_start + r_t * math.sin(a)
        r_val = max(0.0, cone_r_at(z) - r_t * (1.0 - math.cos(a)))
      profile.append((r_val, z))
  elif height > profile[-1][1] + 1e-9:
    profile.append((rt, height))
  return _revolve_profile(profile, radial_segments, (-height * 0.5 if center_z else 0.0))


def generate_rounded_tube(
  outer_diameter: float, inner_diameter: float, height: float, radius: float = 0.0,
  style: str = "fillet", edges: str = "all", segments: int = 8, radial_segments: int = 64,
  center_z: bool = False, edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  if outer_diameter <= 0 or inner_diameter <= 0 or height <= 0 or inner_diameter >= outer_diameter:
    raise ValueError("Diâmetros e altura inválidos para o tubo.")
  ro, ri = outer_diameter * 0.5, inner_diameter * 0.5
  max_r = min((ro - ri) * 0.48, height * 0.48)

  def _spec(key: str, default_on: bool) -> Tuple[float, str]:
    if isinstance(edge_config, dict):
      s = edge_config.get(key)
      if isinstance(s, dict) and float(s.get("radius", 0.0) or 0.0) > 0:
        st = str(s.get("style", "fillet")).lower()
        return (min(float(s["radius"]), max_r), st if st in VALID_STYLES else "fillet")
      return (0.0, "fillet")
    if default_on and radius > 0:
      return (min(float(radius), max_r), style if style in VALID_STYLES else "fillet")
    return (0.0, "fillet")

  r_to, st_to = _spec("top_outer", edges in ("all", "horizontal", "top"))
  r_ti, st_ti = _spec("top_inner", edges in ("all", "horizontal", "top"))
  r_bo, st_bo = _spec("bottom_outer", edges in ("all", "horizontal", "bottom"))
  r_bi, st_bi = _spec("bottom_inner", edges in ("all", "horizontal", "bottom"))
  loop: List[Tuple[float, float]] = []

  def _add(rv: float, zv: float) -> None:
    if not loop or math.hypot(rv - loop[-1][0], zv - loop[-1][1]) > 1e-6:
      loop.append((rv, zv))

  if r_bo > 0:
    segs = 1 if st_bo == "chamfer" else max(2, int(segments))
    for i in range(segs + 1):
      if st_bo == "chamfer":
        _add(ro - r_bo * (1.0 - i), r_bo * i)
      else:
        a = (math.pi * 0.5) * (i / segs)
        _add(ro - r_bo * (1.0 - math.sin(a)), r_bo * (1.0 - math.cos(a)))
  else:
    _add(ro, 0.0)
  if r_to > 0:
    segs = 1 if st_to == "chamfer" else max(2, int(segments))
    for i in range(segs + 1):
      if st_to == "chamfer":
        _add(ro - r_to * i, height - r_to * (1.0 - i))
      else:
        a = (math.pi * 0.5) * (i / segs)
        _add(ro - r_to * (1.0 - math.cos(a)), height - r_to * (1.0 - math.sin(a)))
  else:
    _add(ro, height)
  if r_ti > 0:
    segs = 1 if st_ti == "chamfer" else max(2, int(segments))
    for i in range(segs + 1):
      if st_ti == "chamfer":
        _add(ri + r_ti * (1.0 - i), height - r_ti * i)
      else:
        a = (math.pi * 0.5) * (i / segs)
        _add(ri + r_ti * (1.0 - math.sin(a)), height - r_ti * (1.0 - math.cos(a)))
  else:
    _add(ri, height)
  if r_bi > 0:
    segs = 1 if st_bi == "chamfer" else max(2, int(segments))
    for i in range(segs + 1):
      if st_bi == "chamfer":
        _add(ri + r_bi * i, r_bi * (1.0 - i))
      else:
        a = (math.pi * 0.5) * (i / segs)
        _add(ri + r_bi * (1.0 - math.cos(a)), r_bi * (1.0 - math.sin(a)))
  else:
    _add(ri, 0.0)
  if len(loop) > 1 and math.hypot(loop[0][0] - loop[-1][0], loop[0][1] - loop[-1][1]) < 1e-6:
    loop.pop()

  r_segs = max(12, int(radial_segments))
  angles = [(2.0 * math.pi * i) / r_segs for i in range(r_segs)]
  z_shift = -height * 0.5 if center_z else 0.0
  rings = [[(r * math.cos(a), r * math.sin(a), z + z_shift) for a in angles] for r, z in loop]
  tris: List[Tri] = []
  for pi in range(len(loop)):
    r0, r1 = rings[pi], rings[(pi + 1) % len(loop)]
    for i in range(r_segs):
      j = (i + 1) % r_segs
      _add_tri(tris, r0[i], r0[j], r1[j])
      _add_tri(tris, r0[i], r1[j], r1[i])
  return tris


def generate_rounded_prism(
  diameter: float, height: float, sides: int = 6, radius: float = 0.0,
  style: str = "fillet", edges: str = "all", segments: int = 8,
  center_z: bool = False, edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  if diameter <= 0 or height <= 0:
    raise ValueError("Diâmetro e altura do prisma devem ser maiores que zero.")
  n_sides = max(3, min(32, int(sides)))
  cfg = normalize_edge_config("cylinder", edge_config, radius, style, edges)
  outer_r = diameter * 0.5
  top_spec, bot_spec = cfg.get("top"), cfg.get("bottom")
  r_t, st_t = (float(top_spec["radius"]), str(top_spec["style"])) if top_spec else (0.0, "fillet")
  r_b, st_b = (float(bot_spec["radius"]), str(bot_spec["style"])) if bot_spec else (0.0, "fillet")
  r_b = min(max(0.0, r_b), outer_r * 0.85, height * 0.48)
  r_t = min(max(0.0, r_t), outer_r * 0.85, height * 0.48)
  z_samples = _profile_offset_samples_per_end(r_b, st_b, r_t, st_t, height, segments)
  return _revolve_profile([(max(0.0, outer_r - inset), z) for z, inset in z_samples], n_sides, (-height * 0.5 if center_z else 0.0))


def generate_rounded_pyramid(
  width: float, depth: float, height: float, top_scale: float = 0.0, radius: float = 0.0,
  style: str = "fillet", edges: str = "all", segments: int = 8,
  center_z: bool = False, edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  if width <= 0 or depth <= 0 or height <= 0:
    raise ValueError("Dimensões da pirâmide devem ser maiores que zero.")
  ts = max(0.0, min(1.0, float(top_scale)))
  cfg = normalize_edge_config("cone", edge_config, radius, style, edges)
  top_spec, bot_spec = cfg.get("top"), cfg.get("bottom")
  r_b = min(max(0.0, float(bot_spec["radius"])), min(width, depth) * 0.4, height * 0.45) if bot_spec else 0.0
  st_b = str(bot_spec["style"]) if bot_spec else "fillet"
  r_t = min(max(0.0, float(top_spec["radius"])), min(width, depth) * max(ts, 0.05) * 0.4, height * 0.45) if (top_spec and ts > 0.05) else 0.0
  st_t = str(top_spec["style"]) if top_spec else "fillet"
  z_samples = _profile_offset_samples_per_end(r_b, st_b, r_t, st_t, height, segments)
  z_shift = -height * 0.5 if center_z else 0.0
  rings: List[List[Vec3]] = []
  for z, inset in z_samples:
    sc = 1.0 + (ts - 1.0) * max(0.0, min(1.0, z / height))
    hx = max(1e-4, width * 0.5 * sc - inset)
    hy = max(1e-4, depth * 0.5 * sc - inset)
    rings.append([(-hx, -hy, z + z_shift), (hx, -hy, z + z_shift), (hx, hy, z + z_shift), (-hx, hy, z + z_shift)])
  tris: List[Tri] = []
  for ri in range(len(rings) - 1):
    r0, r1 = rings[ri], rings[ri + 1]
    for i in range(4):
      j = (i + 1) % 4
      _add_tri(tris, r0[i], r0[j], r1[j])
      _add_tri(tris, r0[i], r1[j], r1[i])
  cb: Vec3 = (0.0, 0.0, z_shift)
  ct: Vec3 = (0.0, 0.0, height + z_shift)
  for i in range(4):
    _add_tri(tris, cb, rings[0][(i + 1) % 4], rings[0][i])
    _add_tri(tris, ct, rings[-1][i], rings[-1][(i + 1) % 4])
  return tris


def read_stl_triangles(path: str | Path) -> List[Tri]:
  data = Path(path).read_bytes()
  if len(data) >= 84:
    (tri_count,) = struct.unpack("<I", data[80:84])
    if 84 + tri_count * 50 == len(data):
      tris: List[Tri] = []
      off = 84
      for _ in range(tri_count):
        v = struct.unpack_from("<12fH", data, off)
        off += 50
        tris.append(((v[3], v[4], v[5]), (v[6], v[7], v[8]), (v[9], v[10], v[11])))
      return tris
  tris_a: List[Tri] = []
  verts: List[Vec3] = []
  for line in data.decode("utf-8", errors="ignore").splitlines():
    parts = line.strip().split()
    if len(parts) == 4 and parts[0].lower() == "vertex":
      verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
      if len(verts) == 3:
        tris_a.append((verts[0], verts[1], verts[2]))
        verts = []
  return tris_a


def detect_sharp_edges(tris: Sequence[Tri], angle_deg: float = 35.0, precision: int = 3) -> List[Dict[str, Any]]:
  cos_t = math.cos(math.radians(angle_deg))

  def vk(v: Vec3) -> Tuple[float, float, float]:
    return (round(v[0], precision), round(v[1], precision), round(v[2], precision))

  emap: Dict[Any, List[Tuple[Vec3, Vec3, Vec3]]] = {}
  for a, b, c in tris:
    n = _normalize(_cross(_sub(b, a), _sub(c, a)))
    if _norm(n) < 0.5:
      continue
    pts = [(a, vk(a)), (b, vk(b)), (c, vk(c))]
    for i in range(3):
      pa, ka = pts[i]
      pb, kb = pts[(i + 1) % 3]
      if ka != kb:
        emap.setdefault((ka, kb) if ka <= kb else (kb, ka), []).append((n, pa, pb))

  sharp: List[Dict[str, Any]] = []
  for idx, entries in enumerate(emap.values()):
    if len(entries) != 2:
      continue
    n1, pa, pb = entries[0]
    n2 = entries[1][0]
    if n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2] <= cos_t:
      sharp.append({
        "id": f"e_{len(sharp)}",
        "p0": [round(pa[0], 6), round(pa[1], 6), round(pa[2], 6)],
        "p1": [round(pb[0], 6), round(pb[1], 6), round(pb[2], 6)],
        "length": round(_norm(_sub(pb, pa)), 3),
        "n1": [round(n1[0], 6), round(n1[1], 6), round(n1[2], 6)],
        "n2": [round(n2[0], 6), round(n2[1], 6), round(n2[2], 6)],
      })
  return sharp


def group_edge_loops(sharp_edges: Sequence[Dict[str, Any]], precision: int = 3) -> Dict[str, int]:
  if not sharp_edges:
    return {}
  parent: Dict[int, int] = {i: i for i in range(len(sharp_edges))}

  def find(x: int) -> int:
    while parent[x] != x:
      parent[x] = parent[parent[x]]
      x = parent[x]
    return x

  def union(a: int, b: int) -> None:
    ra, rb = find(a), find(b)
    if ra != rb:
      parent[rb] = ra

  def vk(pt: Sequence[float]) -> Tuple[float, float, float]:
    return (round(float(pt[0]), precision), round(float(pt[1]), precision), round(float(pt[2]), precision))

  by_v: Dict[Any, List[int]] = {}
  for idx, edge in enumerate(sharp_edges):
    by_v.setdefault(vk(edge["p0"]), []).append(idx)
    by_v.setdefault(vk(edge["p1"]), []).append(idx)

  for ids in by_v.values():
    if len(ids) == 2:
      union(ids[0], ids[1])
    elif len(ids) > 2:
      for i in range(len(ids)):
        ei = sharp_edges[ids[i]]
        for j in range(i + 1, len(ids)):
          ej = sharp_edges[ids[j]]
          if abs(ei["p0"][2] - ei["p1"][2]) < 1e-3 and abs(ej["p0"][2] - ej["p1"][2]) < 1e-3 and abs(ei["p0"][2] - ej["p0"][2]) < 1e-2:
            union(ids[i], ids[j])

  r2id: Dict[int, int] = {}
  out: Dict[str, int] = {}
  for idx, edge in enumerate(sharp_edges):
    r = find(idx)
    if r not in r2id:
      r2id[r] = len(r2id)
    out[str(edge["id"])] = r2id[r]
  return out


def _dot(a: Vec3, b: Vec3) -> float:
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _add(a: Vec3, b: Vec3) -> Vec3:
  return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a: Vec3, s: float) -> Vec3:
  return (a[0] * s, a[1] * s, a[2] * s)


def build_edge_cutter_tris(
  edge: Dict[str, Any], distance: float, style: str = "fillet",
  segments: int = 12, extend_ends: float = 0.0, outward_eps: float = 0.06,
  trim_start: float = 0.0, trim_end: float = 0.0,
  extend_start: Optional[float] = None, extend_end: Optional[float] = None,
) -> Optional[List[Tri]]:
  if distance <= 1e-5:
    return None
  p0: Vec3 = (float(edge["p0"][0]), float(edge["p0"][1]), float(edge["p0"][2]))
  p1: Vec3 = (float(edge["p1"][0]), float(edge["p1"][1]), float(edge["p1"][2]))
  n1 = _normalize((float(edge["n1"][0]), float(edge["n1"][1]), float(edge["n1"][2])))
  n2 = _normalize((float(edge["n2"][0]), float(edge["n2"][1]), float(edge["n2"][2])))
  e_vec = _sub(p1, p0)
  length = _norm(e_vec)
  if length < 1e-5 or _norm(n1) < 0.5 or _norm(n2) < 0.5:
    return None
  e_dir = _scale(e_vec, 1.0 / length)
  bis_sum = _add(n1, n2)
  if _norm(bis_sum) < 1e-4:
    return None
  u_out = _normalize(bis_sum)
  t1 = _normalize(_cross(e_dir, n1))
  if _dot(t1, n2) > 0:
    t1 = _scale(t1, -1.0)
  t2 = _normalize(_cross(e_dir, n2))
  if _dot(t2, n1) > 0:
    t2 = _scale(t2, -1.0)
  if _dot(t1, n2) >= -1e-4:
    return None
  cos_a = max(-0.9999, min(0.9999, _dot(n1, n2)))
  theta = math.pi - math.acos(cos_a)
  half = theta * 0.5
  sin_h, tan_h = math.sin(half), math.tan(half)
  if sin_h < 0.08 or tan_h < 0.08:
    return None
  b1 = u_out
  b2 = _normalize(_cross(e_dir, b1))

  def to2d(v: Vec3) -> Tuple[float, float]:
    return (_dot(v, b1), _dot(v, b2))

  def from2d(u: float, w: float, z_pos: Vec3) -> Vec3:
    return _add(z_pos, _add(_scale(b1, u), _scale(b2, w)))

  eps = max(0.02, float(outward_eps))
  if style == "chamfer":
    d_tan = float(distance)
    t1_3, t2_3 = _scale(t1, d_tan), _scale(t2, d_tan)
    o1_3, o2_3 = _add(t1_3, _scale(n1, eps)), _add(t2_3, _scale(n2, eps))
    apex_3 = _scale(u_out, (eps / sin_h) + eps)
    poly_2d = [to2d(o1_3), to2d(apex_3), to2d(o2_3), to2d(t2_3), to2d(t1_3)]
  else:
    r = float(distance)
    d_tan, d_cen = r / tan_h, r / sin_h
    c_3 = _scale(u_out, -d_cen)
    t1_3, t2_3 = _scale(t1, d_tan), _scale(t2, d_tan)
    o1_3, o2_3 = _add(t1_3, _scale(n1, eps)), _add(t2_3, _scale(n2, eps))
    apex_3 = _scale(u_out, (eps / sin_h) + eps)
    c2 = to2d(c_3)
    v1, v2 = to2d(_sub(t1_3, c_3)), to2d(_sub(t2_3, c_3))
    a1, a2 = math.atan2(v1[1], v1[0]), math.atan2(v2[1], v2[0])
    da = (a1 - a2 + math.pi) % (2.0 * math.pi) - math.pi
    segs = max(4, min(32, int(segments)))
    arc_pts = [(c2[0] + r * math.cos(a2 + da * (i / segs)), c2[1] + r * math.sin(a2 + da * (i / segs))) for i in range(segs + 1)]
    poly_2d = [to2d(o1_3), to2d(apex_3), to2d(o2_3)] + arc_pts

  clean: List[Tuple[float, float]] = []
  for pt in poly_2d:
    if not clean or math.hypot(pt[0] - clean[-1][0], pt[1] - clean[-1][1]) > 1e-6:
      clean.append(pt)
  if len(clean) > 2 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) <= 1e-6:
    clean.pop()
  if len(clean) < 3:
    return None
  area2 = sum(clean[i][0] * clean[(i + 1) % len(clean)][1] - clean[(i + 1) % len(clean)][0] * clean[i][1] for i in range(len(clean)))
  if abs(area2) < 1e-9:
    return None
  if area2 < 0:
    clean.reverse()

  ts, te = max(0.0, float(trim_start)), max(0.0, float(trim_end))
  ext0 = float(extend_ends) if extend_start is None else float(extend_start)
  ext1 = float(extend_ends) if extend_end is None else float(extend_end)
  d0 = ts if ts > 0.0 else -ext0
  d1 = te if te > 0.0 else -ext1
  if d0 + d1 >= length - 0.05:
    return None
  s0, s1 = _add(p0, _scale(e_dir, d0)), _add(p1, _scale(e_dir, -d1))
  ring0, ring1 = [from2d(u, w, s0) for u, w in clean], [from2d(u, w, s1) for u, w in clean]
  n = len(clean)
  tris: List[Tri] = []
  for i in range(n):
    j = (i + 1) % n
    _add_tri(tris, ring0[i], ring0[j], ring1[j])
    _add_tri(tris, ring0[i], ring1[j], ring1[i])
  c0 = (sum(v[0] for v in ring0) / n, sum(v[1] for v in ring0) / n, sum(v[2] for v in ring0) / n)
  c1 = (sum(v[0] for v in ring1) / n, sum(v[1] for v in ring1) / n, sum(v[2] for v in ring1) / n)
  for i in range(n):
    j = (i + 1) % n
    _add_tri(tris, c0, ring0[j], ring0[i])
    _add_tri(tris, c1, ring1[i], ring1[j])
  if compute_mesh_stats(tris)["volume_mm3"] < 0:
    tris = [(a, c, b) for a, b, c in tris]
  return tris


def _tris_to_manifold(tris: Sequence[Tri], np_mod: Any, m3d_mod: Any, precision: int = 5) -> Any:
  vmap: Dict[Tuple[float, float, float], int] = {}
  verts: List[Vec3] = []
  faces: List[Tuple[int, int, int]] = []
  for a, b, c in tris:
    ids = []
    for v in (a, b, c):
      k = (round(v[0], precision), round(v[1], precision), round(v[2], precision))
      idx = vmap.get(k)
      if idx is None:
        idx = len(verts); vmap[k] = idx; verts.append(v)
      ids.append(idx)
    if ids[0] != ids[1] and ids[1] != ids[2] and ids[0] != ids[2]:
      faces.append((ids[0], ids[1], ids[2]))
  if not faces:
    return m3d_mod.Manifold()
  vp = np_mod.asarray(verts, dtype=np_mod.float32)
  tv = np_mod.asarray(faces, dtype=np_mod.uint32)
  mesh = m3d_mod.Mesh(vert_properties=vp, tri_verts=tv)
  if hasattr(mesh, "merge"):
    try:
      mesh.merge()
    except Exception:
      pass
  return m3d_mod.Manifold(mesh)


def _split_mesh_shells(tris: Sequence[Tri], precision: int = 4) -> List[List[Tri]]:
  """Separa uma malha em cascas (componentes conectados) que compartilham vértices."""
  n = len(tris)
  if n == 0:
    return []
  parent = list(range(n))

  def find(x: int) -> int:
    while parent[x] != x:
      parent[x] = parent[parent[x]]
      x = parent[x]
    return x

  def union(a: int, b: int) -> None:
    ra, rb = find(a), find(b)
    if ra != rb:
      parent[ra] = rb

  vert_owner: Dict[Tuple[float, float, float], int] = {}
  for ti, (a, b, c) in enumerate(tris):
    for v in (a, b, c):
      k = (round(v[0], precision), round(v[1], precision), round(v[2], precision))
      prev = vert_owner.get(k)
      if prev is None:
        vert_owner[k] = ti
      else:
        union(ti, prev)

  groups: Dict[int, List[Tri]] = {}
  for ti, tri in enumerate(tris):
    groups.setdefault(find(ti), []).append(tri)
  return list(groups.values())


def _is_manifold_valid(solid: Any) -> bool:
  if solid is None:
    return False
  try:
    if hasattr(solid, "is_empty") and solid.is_empty():
      return False
    return int(solid.num_tri()) > 0 if hasattr(solid, "num_tri") else True
  except Exception:
    return False


def _build_solid_manifold(tris: Sequence[Tri], np_mod: Any, m3d_mod: Any) -> Any:
  """Constrói um sólido Manifold válido, unindo múltiplas cascas/sub-volumes se necessário."""
  for prec in (5, 3):
    try:
      s = _tris_to_manifold(tris, np_mod, m3d_mod, precision=prec)
      if _is_manifold_valid(s):
        return s
    except Exception:
      pass

  shells = _split_mesh_shells(tris, precision=4)
  valid_shells = []
  for sh in shells:
    if len(sh) < 4:
      continue
    cur_sh = sh
    try:
      if compute_mesh_stats(cur_sh)["volume_mm3"] < 0:
        cur_sh = [(a, c, b) for a, b, c in cur_sh]
    except Exception:
      pass
    for prec in (5, 3):
      try:
        ms = _tris_to_manifold(cur_sh, np_mod, m3d_mod, precision=prec)
        if _is_manifold_valid(ms):
          valid_shells.append(ms)
          break
      except Exception:
        pass
  if not valid_shells:
    return None
  if len(valid_shells) == 1:
    return valid_shells[0]
  try:
    merged = m3d_mod.Manifold.batch_boolean(valid_shells, m3d_mod.OpType.Add)
    if _is_manifold_valid(merged):
      return merged
  except Exception:
    pass
  acc = valid_shells[0]
  for ms in valid_shells[1:]:
    try:
      nxt = acc + ms
      if _is_manifold_valid(nxt):
        acc = nxt
    except Exception:
      pass
  return acc if _is_manifold_valid(acc) else None


def _manifold_to_tris(solid: Any) -> List[Tri]:
  mesh = solid.to_mesh()
  vp, tv = mesh.vert_properties, mesh.tri_verts
  tris: List[Tri] = []
  for f in tv:
    a, b, c = vp[int(f[0])], vp[int(f[1])], vp[int(f[2])]
    _add_tri(tris, (float(a[0]), float(a[1]), float(a[2])), (float(b[0]), float(b[1]), float(b[2])), (float(c[0]), float(c[1]), float(c[2])))
  return tris


def _compute_miter_extensions(
  selected_edges: Sequence[Dict[str, Any]], distance: float, precision: int = 3
) -> Dict[str, Tuple[float, float]]:
  def vk(pt: Sequence[float]) -> Tuple[float, float, float]:
    return (round(float(pt[0]), precision), round(float(pt[1]), precision), round(float(pt[2]), precision))

  by_v: Dict[Tuple[float, float, float], List[Tuple[str, int, Vec3]]] = {}
  for edge in selected_edges:
    eid = str(edge.get("id", ""))
    p0: Vec3 = (float(edge["p0"][0]), float(edge["p0"][1]), float(edge["p0"][2]))
    p1: Vec3 = (float(edge["p1"][0]), float(edge["p1"][1]), float(edge["p1"][2]))
    ev = _sub(p1, p0)
    ln = _norm(ev)
    if ln < 1e-5:
      continue
    d = _scale(ev, 1.0 / ln)
    by_v.setdefault(vk(p0), []).append((eid, 0, d))
    by_v.setdefault(vk(p1), []).append((eid, 1, _scale(d, -1.0)))

  ext_map: Dict[str, List[float]] = {str(e.get("id", "")): [0.0, 0.0] for e in selected_edges}
  r = max(0.0, float(distance))
  for items in by_v.values():
    if len(items) < 2:
      continue
    for i in range(len(items)):
      eid_i, end_i, dir_i = items[i]
      best = 0.0
      for j in range(len(items)):
        if i == j:
          continue
        _, _, dir_j = items[j]
        ang_int = math.acos(max(-0.999, min(0.999, _dot(dir_i, dir_j))))
        turn = math.pi - ang_int
        if turn > 0.05:
          miter = min(r * math.tan(turn * 0.5) + 0.08, r * 1.15)
          if miter > best:
            best = miter
      if best > ext_map[eid_i][end_i]:
        ext_map[eid_i][end_i] = best
  return {k: (v[0], v[1]) for k, v in ext_map.items()}


def boolean_round_mesh_edges(
  tris: Sequence[Tri], selected_edges: Sequence[Dict[str, Any]],
  distance: float = 2.0, style: str = "fillet", segments: int = 12,
  extend_ends: float = 0.0, trim_start: float = 0.0, trim_end: float = 0.0,
  edge_trims: Optional[Dict[str, Dict[str, float]]] = None,
) -> List[Tri]:
  try:
    import numpy as np  # type: ignore[import-not-found]
    import manifold3d as m3d  # type: ignore[import-not-found]
  except ImportError as exc:
    raise RuntimeError(
      "O motor booleano exato requer 'manifold3d' e 'numpy'. "
      "Reinstale o pacote OrcaFillet v0.6.2 (.whl) para instalação automática."
    ) from exc
  if not selected_edges or distance <= 0:
    return list(tris)
  miter_map = _compute_miter_extensions(selected_edges, distance=distance)
  cutters = []
  for edge in selected_edges:
    eid = str(edge.get("id", ""))
    m0, m1 = miter_map.get(eid, (0.0, 0.0))
    tr = edge_trims.get(eid, {}) if isinstance(edge_trims, dict) else {}
    ts_e = float(tr.get("start", trim_start) or 0.0)
    te_e = float(tr.get("end", trim_end) or 0.0)
    ctris = build_edge_cutter_tris(
      edge, distance=distance, style=style, segments=segments,
      extend_ends=extend_ends, trim_start=ts_e, trim_end=te_e,
      extend_start=max(float(extend_ends), m0),
      extend_end=max(float(extend_ends), m1),
    )
    if ctris:
      cm = _tris_to_manifold(ctris, np, m3d)
      if _is_manifold_valid(cm):
        cutters.append(cm)
  if not cutters:
    raise RuntimeError("Nenhuma aresta convexa válida selecionada para corte booleano.")
  solid = _build_solid_manifold(tris, np, m3d)
  if solid is None:
    raise RuntimeError(
      "A malha desta peça possui arestas abertas ou não-manifold e não pôde ser convertida em sólido fechado. "
      "No OrcaSlicer, tente reparar o modelo (Reparar / Fix model) ou unir as partes antes de aplicar o corte."
    )
  result = (solid - cutters[0]) if len(cutters) == 1 else (solid - m3d.Manifold.batch_boolean(cutters, m3d.OpType.Add))
  out_tris = _manifold_to_tris(result)
  if not out_tris:
    raise RuntimeError(
      "O corte booleano resultou em uma malha vazia (possível auto-interseção ou partes sobrepostas). "
      "Verifique a geometria ou reduza o raio/distância."
    )
  return out_tris


def round_mesh_edges(
  tris: Sequence[Tri], selected_edges: Sequence[Dict[str, Any]],
  distance: float = 2.0, style: str = "chamfer", iterations: int = 2, precision: int = 3,
) -> List[Tri]:
  """Aplica chanfro (`chamfer`) ou fillet visível com subdivisão local (`fillet`)
  nas arestas selecionadas de uma peça pronta.
  """
  if not selected_edges or distance <= 0:
    return list(tris)
  if style == "chamfer":
    return bevel_mesh_vertices(tris, selected_edges, distance=distance, precision=precision)

  def vk(v: Sequence[float]) -> Tuple[float, float, float]:
    return (round(float(v[0]), precision), round(float(v[1]), precision), round(float(v[2]), precision))

  # 1. Subdivide apenas as faces que tocam as arestas selecionadas para criar faixa curva real
  sel_edge_keys = set()
  active_keys = set()
  shifts: Dict[Any, List[float]] = {}
  counts: Dict[Any, int] = {}
  for edge in selected_edges:
    k0, k1 = vk(edge["p0"]), vk(edge["p1"])
    sel_edge_keys.add((k0, k1) if k0 <= k1 else (k1, k0))
    active_keys.add(k0)
    active_keys.add(k1)
    n1, n2 = edge.get("n1", [0, 0, 0]), edge.get("n2", [0, 0, 0])
    avg = _normalize((n1[0] + n2[0], n1[1] + n2[1], n1[2] + n2[2]))
    for pk in (k0, k1):
      acc = shifts.setdefault(pk, [0.0, 0.0, 0.0])
      acc[0] -= avg[0] * distance
      acc[1] -= avg[1] * distance
      acc[2] -= avg[2] * distance
      counts[pk] = counts.get(pk, 0) + 1

  # Subdivisão simples 1-para-4 nas faces que contêm qualquer aresta selecionada (ou vértice ativo)
  sub_tris: List[Tri] = []
  n_passes = max(1, min(3, int(iterations)))
  cur_tris = list(tris)
  for _ in range(n_passes):
    nxt: List[Tri] = []
    for a, b, c in cur_tris:
      ka, kb, kc = vk(a), vk(b), vk(c)
      touches_edge = (
        ((ka, kb) if ka <= kb else (kb, ka)) in sel_edge_keys
        or ((kb, kc) if kb <= kc else (kc, kb)) in sel_edge_keys
        or ((kc, ka) if kc <= ka else (ka, kc)) in sel_edge_keys
      )
      if touches_edge:
        mab = (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), 0.5 * (a[2] + b[2]))
        mbc = (0.5 * (b[0] + c[0]), 0.5 * (b[1] + c[1]), 0.5 * (b[2] + c[2]))
        mca = (0.5 * (c[0] + a[0]), 0.5 * (c[1] + a[1]), 0.5 * (c[2] + a[2]))
        _add_tri(nxt, a, mab, mca)
        _add_tri(nxt, mab, b, mbc)
        _add_tri(nxt, mca, mbc, c)
        _add_tri(nxt, mab, mbc, mca)
      else:
        nxt.append((a, b, c))
    cur_tris = nxt
  sub_tris = cur_tris

  # 2. Recua os vértices da aresta selecionada na direção interna da bissetriz
  out: List[Tri] = []
  for a, b, c in sub_tris:
    mv: List[Vec3] = []
    for v in (a, b, c):
      k = vk(v)
      if k in counts:
        s, cnt = shifts[k], counts[k]
        mv.append((v[0] + s[0] / cnt, v[1] + s[1] / cnt, v[2] + s[2] / cnt))
      else:
        mv.append(v)
    _add_tri(out, mv[0], mv[1], mv[2])
  return out


def _read_mesh_tris_any(mesh: Any) -> List[Tri]:
  """Lê triângulos de um `TriangleMesh` / objeto mesh do OrcaSlicer com vários fallbacks."""
  tris: List[Tri] = []
  if mesh is None:
    return tris

  # 1. Verifica `its` (indexed_triangle_set) — padrão C++/pybind11 do PrusaSlicer/OrcaSlicer
  its_attr = getattr(mesh, "its", None)
  its = its_attr() if callable(its_attr) else its_attr
  sources = [its, mesh] if its is not None else [mesh]

  for src in sources:
    verts = None
    facets = None
    for vname in ("vertices", "verts", "points"):
      va = getattr(src, vname, None)
      if va is not None:
        try:
          verts = va() if callable(va) else va
          if verts is not None and len(verts) > 0:
            break
        except Exception:
          pass
    for fname in ("indices", "facets", "faces", "triangles"):
      fa = getattr(src, fname, None)
      if fa is not None:
        try:
          facets = fa() if callable(fa) else fa
          if facets is not None and len(facets) > 0:
            break
        except Exception:
          pass
    if verts is not None and facets is not None:
      if hasattr(verts, "tolist"):
        verts = verts.tolist()
      if hasattr(facets, "tolist"):
        facets = facets.tolist()
      vlist = [(float(v[0]), float(v[1]), float(v[2])) for v in verts]
      for f in facets:
        try:
          i0, i1, i2 = int(f[0]), int(f[1]), int(f[2])
          if 0 <= i0 < len(vlist) and 0 <= i1 < len(vlist) and 0 <= i2 < len(vlist):
            _add_tri(tris, vlist[i0], vlist[i1], vlist[i2])
        except Exception:
          continue
      if tris:
        return tris

  # 2. Fallback: lista direta de triângulos (cada item tem 3 pontos)
  for tname in ("triangles", "to_triangles", "get_triangles"):
    ta = getattr(mesh, tname, None)
    if ta is None:
      continue
    try:
      raw = ta() if callable(ta) else ta
      for tri in (raw or []):
        if len(tri) == 3:
          a, b, c = tri[0], tri[1], tri[2]
          _add_tri(
            tris,
            (float(a[0]), float(a[1]), float(a[2])),
            (float(b[0]), float(b[1]), float(b[2])),
            (float(c[0]), float(c[1]), float(c[2])),
          )
      if tris:
        return tris
    except Exception:
      pass
  return tris


def _is_model_part_volume(vol: Any) -> bool:
  """Retorna True apenas para partes sólidas da peça (ignora negativas, modificadores e suportes)."""
  for check_false in ("is_negative_volume", "is_modifier", "is_support_blocker", "is_support_enforcer"):
    fn = getattr(vol, check_false, None)
    if callable(fn):
      try:
        if fn():
          return False
      except Exception:
        pass
  fn_model = getattr(vol, "is_model_part", None)
  if callable(fn_model):
    try:
      return bool(fn_model())
    except Exception:
      pass
  # Fallback por enum/string de `type`
  vt_attr = getattr(vol, "type", None)
  if vt_attr is not None:
    try:
      vt_str = str(vt_attr() if callable(vt_attr) else vt_attr).lower()
      if any(bad in vt_str for bad in ("negative", "modifier", "support", "blocker", "enforcer", "parameter")):
        return False
    except Exception:
      pass
  return True


def _apply_volume_matrix(tris: List[Tri], vol: Any) -> List[Tri]:
  """Aplica a matriz 4x4 local do volume (se exposta pelo OrcaSlicer) para manter a montagem alinhada."""
  mat = None
  for mname in ("get_matrix", "matrix", "transform"):
    ma = getattr(vol, mname, None)
    if ma is not None:
      try:
        mat = ma() if callable(ma) else ma
        if mat is not None:
          break
      except Exception:
        pass
  if mat is None:
    return tris
  if hasattr(mat, "tolist"):
    mat = mat.tolist()
  try:
    if len(mat) == 4 and len(mat[0]) == 4:
      m = mat
      def _xform(v: Vec3) -> Vec3:
        x, y, z = v
        return (
          m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
          m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
          m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
        )
      return [(_xform(a), _xform(b), _xform(c)) for a, b, c in tris]
  except Exception:
    pass
  return tris


def extract_plate_object_tris(obj_index: int) -> Tuple[str, List[Tri]]:
  """Extrai triângulos reais apenas das partes sólidas (ignora peças negativas/modificadores)."""
  if not HAS_ORCA:
    raise RuntimeError("API do OrcaSlicer indisponível fora do aplicativo.")
  model = orca.host.model()
  objs_attr = getattr(model, "objects", None)
  raw_objects = list(objs_attr() if callable(objs_attr) else (objs_attr or []))
  if obj_index < 0 or obj_index >= len(raw_objects):
    raise IndexError(f"Objeto {obj_index} não encontrado na mesa.")
  obj = raw_objects[obj_index]
  name_attr = getattr(obj, "name", None)
  name = str(name_attr() if callable(name_attr) else (name_attr or f"Objeto_{obj_index + 1}"))
  volumes_attr = getattr(obj, "volumes", None)
  volumes = volumes_attr() if callable(volumes_attr) else (volumes_attr or [])
  tris: List[Tri] = []
  last_mesh_attrs = ""
  for vol in volumes:
    if not _is_model_part_volume(vol):
      continue
    mesh_attr = getattr(vol, "mesh", None)
    mesh = mesh_attr() if callable(mesh_attr) else mesh_attr
    if mesh is None:
      continue
    last_mesh_attrs = ", ".join(a for a in dir(mesh) if not a.startswith("_"))[:200]
    vtris = _read_mesh_tris_any(mesh)
    tris.extend(_apply_volume_matrix(vtris, vol))
  if not tris:
    raise RuntimeError(
      f"Não foi possível extrair os triângulos de '{name}' direto da mesa "
      f"(atributos do mesh: {last_mesh_attrs or 'nenhum'}). "
      f"Use a opção 'Arquivo .stl' na aba Peças Prontas (3D)."
    )

  # Aplica a escala da instância na mesa (ex.: Cubo 25x25x25 redimensionado para 78.18x78.18x78.18)
  world_size = _extract_bbox_size(obj)
  if world_size:
    raw_stats = compute_mesh_stats(tris)
    rx, ry, rz = raw_stats["size"]
    wx, wy, wz = world_size
    if rx > 1e-4 and ry > 1e-4 and rz > 1e-4 and wx > 1e-4 and wy > 1e-4 and wz > 1e-4:
      sx, sy, sz = wx / rx, wy / ry, wz / rz
      if abs(sx - 1.0) > 0.005 or abs(sy - 1.0) > 0.005 or abs(sz - 1.0) > 0.005:
        (mnx, mny, mnz), (mxx, mxy, mxz) = raw_stats["bbox"]
        cx, cy, cz = 0.5 * (mnx + mxx), 0.5 * (mny + mxy), 0.5 * (mnz + mxz)
        def _scale_pt(v: Vec3) -> Vec3:
          return (cx + (v[0] - cx) * sx, cy + (v[1] - cy) * sy, cz + (v[2] - cz) * sz)
        tris = [(_scale_pt(a), _scale_pt(b), _scale_pt(c)) for a, b, c in tris]
  return name, tris


def bevel_mesh_vertices(tris: Sequence[Tri], selected_edges: Sequence[Dict[str, Any]], distance: float = 1.0, precision: int = 3) -> List[Tri]:
  if not selected_edges or distance <= 0:
    return list(tris)

  def vk(v: Sequence[float]) -> Tuple[float, float, float]:
    return (round(float(v[0]), precision), round(float(v[1]), precision), round(float(v[2]), precision))

  shifts: Dict[Any, List[float]] = {}
  counts: Dict[Any, int] = {}
  for edge in selected_edges:
    n1, n2 = edge.get("n1", [0, 0, 0]), edge.get("n2", [0, 0, 0])
    avg = _normalize((n1[0] + n2[0], n1[1] + n2[1], n1[2] + n2[2]))
    for pk in (vk(edge["p0"]), vk(edge["p1"])):
      acc = shifts.setdefault(pk, [0.0, 0.0, 0.0])
      acc[0] -= avg[0] * distance
      acc[1] -= avg[1] * distance
      acc[2] -= avg[2] * distance
      counts[pk] = counts.get(pk, 0) + 1

  out: List[Tri] = []
  for a, b, c in tris:
    mv: List[Vec3] = []
    for v in (a, b, c):
      k = vk(v)
      if k in counts:
        s, cnt = shifts[k], counts[k]
        mv.append((v[0] + s[0] / cnt, v[1] + s[1] / cnt, v[2] + s[2] / cnt))
      else:
        mv.append(v)
    _add_tri(out, mv[0], mv[1], mv[2])
  return out


def generate_primitive(
  primitive: str, width: float, depth: float, height: float, radius: float = 0.0,
  style: str = "fillet", edges: str = "all", segments: int = 8, radial_segments: int = 64,
  diameter_top: Optional[float] = None, center_z: bool = False,
  edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
  inner_diameter: Optional[float] = None, sides: int = 6, top_scale: float = 0.0,
) -> List[Tri]:
  p = primitive.lower().strip()
  if p == "box":
    return generate_rounded_box(width, depth, height, radius, style, edges, segments, center_z, edge_config)
  if p in ("cylinder", "disk"):
    return generate_rounded_cylinder(max(width, depth), height, radius, style, edges, segments, radial_segments, center_z, edge_config)
  if p == "cone":
    return generate_rounded_cone(max(width, depth), (0.0 if diameter_top is None else max(0.0, float(diameter_top))), height, radius, style, edges, segments, radial_segments, center_z, edge_config)
  if p == "tube":
    diam_o = max(width, depth)
    return generate_rounded_tube(diam_o, (diam_o * 0.55 if inner_diameter is None else float(inner_diameter)), height, radius, style, edges, segments, radial_segments, center_z, edge_config)
  if p == "prism":
    return generate_rounded_prism(max(width, depth), height, sides, radius, style, edges, segments, center_z, edge_config)
  if p == "pyramid":
    return generate_rounded_pyramid(width, depth, height, top_scale, radius, style, edges, segments, center_z, edge_config)
  raise ValueError(f"Primitiva não suportada: {primitive}.")


def detect_primitive_type(name: str, sx: float, sy: float, sz: float) -> str:
  lower = (name or "").lower()
  if any(k in lower for k in ("tube", "tubo", "pipe", "hollow")):
    return "tube"
  if any(k in lower for k in ("prism", "prisma", "hex")):
    return "prism"
  if any(k in lower for k in ("pyramid", "pirâmide", "piramide")):
    return "pyramid"
  if any(k in lower for k in ("cube", "cubo", "box", "caixa")):
    return "box"
  if any(k in lower for k in ("disc", "disk", "disco")):
    return "disk"
  if "cone" in lower:
    return "cone"
  if any(k in lower for k in ("cylinder", "cilindro", "cyl")):
    return "cylinder"
  if sx > 0 and sy > 0 and sz > 0 and abs(sx - sy) / max(sx, sy) < 0.05 and sz <= min(sx, sy) * 0.25:
    return "disk"
  return "box"


def compute_mesh_stats(tris: Sequence[Tri]) -> dict:
  if not tris:
    return {"triangles": 0, "volume_mm3": 0.0, "bbox": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)), "size": (0.0, 0.0, 0.0)}
  min_x = min_y = min_z = float("inf")
  max_x = max_y = max_z = float("-inf")
  vol6 = 0.0
  for a, b, c in tris:
    for v in (a, b, c):
      min_x, max_x = min(min_x, v[0]), max(max_x, v[0])
      min_y, max_y = min(min_y, v[1]), max(max_y, v[1])
      min_z, max_z = min(min_z, v[2]), max(max_z, v[2])
    vol6 += a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2]) + a[2] * (b[0] * c[1] - b[1] * c[0])
  return {
    "triangles": len(tris),
    "volume_mm3": round(vol6 / 6.0, 3),
    "bbox": ((min_x, min_y, min_z), (max_x, max_y, max_z)),
    "size": (round(max_x - min_x, 3), round(max_y - min_y, 3), round(max_z - min_z, 3)),
  }


def count_open_edges(tris: Sequence[Tri], precision: int = 4) -> int:
  edge_counts: Counter = Counter()
  for a, b, c in tris:
    pts = [(round(v[0], precision), round(v[1], precision), round(v[2], precision)) for v in (a, b, c)]
    for u, v in ((pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[0])):
      edge_counts[(u, v) if u <= v else (v, u)] += 1
  return sum(1 for count in edge_counts.values() if count != 2)


def write_binary_stl(path: str | Path, tris: Iterable[Tri], header_text: str = "OrcaSlicer Rounded Primitives Plugin") -> Path:
  tri_list = list(tris)
  out_path = Path(path)
  out_path.parent.mkdir(parents=True, exist_ok=True)
  header = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
  with out_path.open("wb") as fh:
    fh.write(header)
    fh.write(struct.pack("<I", len(tri_list)))
    for a, b, c in tri_list:
      n = _normalize(_cross(_sub(b, a), _sub(c, a)))
      fh.write(struct.pack("<12fH", n[0], n[1], n[2], a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2], 0))
  return out_path


try:
  import orca  # type: ignore[import-not-found]
  HAS_ORCA = True
except ImportError:
  orca = None
  HAS_ORCA = False


def _storage_dir() -> Path:
  if HAS_ORCA:
    try:
      st = orca.host.plugin.storage()
      if st:
        return Path(str(st))
    except Exception:
      pass
  return Path(__file__).resolve().parent / ".plugin_state"


def _prefs_path() -> Path:
  return _storage_dir() / "prefs.json"


def _default_output_dir() -> Path:
  downloads = Path.home() / "Downloads"
  if downloads.exists():
    return downloads / "orca_arredondados"
  return _storage_dir() / "stl_arredondados"


def load_prefs() -> Dict[str, Any]:
  defaults = {
    "output_dir": str(_default_output_dir()),
    "segments": 8,
    "slicing_enabled": False,
    "slicing_radius": 2.0,
    "language": "",
  }
  p = _prefs_path()
  if p.exists():
    try:
      loaded = json.loads(p.read_text(encoding="utf-8"))
      if isinstance(loaded, dict):
        defaults.update(loaded)
    except Exception:
      pass
  return defaults


def save_prefs(data: Dict[str, Any]) -> Dict[str, Any]:
  cur = load_prefs()
  for k in ("output_dir", "segments", "slicing_enabled", "slicing_radius", "language"):
    if k in data:
      cur[k] = data[k]
  p = _prefs_path()
  try:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cur, indent=2, ensure_ascii=False), encoding="utf-8")
  except Exception:
    pass
  return cur


def _unique_stl_path(out_dir: Path, stem: str) -> Path:
  """Retorna um caminho `.stl` único sem sobrescrever arquivos existentes."""
  out_dir.mkdir(parents=True, exist_ok=True)
  candidate = out_dir / f"{stem}.stl"
  if not candidate.exists():
    return candidate
  idx = 2
  while True:
    cand = out_dir / f"{stem}_{idx}.stl"
    if not cand.exists():
      return cand
    idx += 1


def _find_orcaslicer_exe() -> Optional[str]:
  """Localiza o executável do OrcaSlicer para encaminhamento via Single Instance."""
  import shutil

  exe = Path(sys.executable) if sys.executable else None
  if exe and "orca" in exe.name.lower() and exe.is_file():
    return str(exe)

  for cand in (
    shutil.which("orca-slicer"),
    shutil.which("OrcaSlicer"),
    r"C:\Program Files\OrcaSlicer\orca-slicer.exe",
    r"C:\Program Files\OrcaSlicer\OrcaSlicer.exe",
    str(Path.home() / "AppData" / "Local" / "Programs" / "OrcaSlicer" / "orca-slicer.exe"),
  ):
    if cand and Path(cand).is_file():
      return str(Path(cand))
  return None


def _try_send_files_to_plate(paths: Sequence[str]) -> Dict[str, Any]:
  """Envia 1 ou mais `.stl` para a mesa aberta do OrcaSlicer via Single Instance
  (mesmo fluxo usado por Initial Name Sign / STLViewer).
  """
  import subprocess

  valid_paths = [str(Path(p)) for p in paths if Path(p).is_file()]
  if not valid_paths:
    return {"type": "plate_send_result", "ok": False, "message": "Nenhum arquivo STL válido selecionado."}

  if not HAS_ORCA:
    return {
      "type": "plate_send_result",
      "ok": False,
      "fallback_copy": "\n".join(valid_paths),
      "message": "Fora do OrcaSlicer: caminho(s) copiado(s) para a área de transferência.",
    }

  # 1. Mantém compatibilidade com eventual API nativa futura em `orca.host.plater()`
  for obj_getter in (lambda: orca.host.plater(), lambda: getattr(orca.host, "ui", None)):
    try:
      obj = obj_getter()
      if obj is None:
        continue
      for mname in ("load_files", "import_files", "add_files", "load_file", "import_file", "add_file"):
        fn = getattr(obj, mname, None)
        if not callable(fn):
          continue
        try:
          fn(valid_paths)
          return {"type": "plate_send_result", "ok": True, "method": mname, "count": len(valid_paths), "message": f"{len(valid_paths)} STL(s) enviado(s) para a mesa!"}
        except Exception:
          pass
    except Exception:
      pass

  # 2. Fluxo oficial atual (OrcaSlicer 2.5+): dispara o executável com os STLs (Single Instance)
  orca_exe = _find_orcaslicer_exe()
  if orca_exe:
    try:
      subprocess.Popen([orca_exe, *valid_paths])
      return {
        "type": "plate_send_result",
        "ok": True,
        "method": "subprocess_single_instance",
        "count": len(valid_paths),
        "message": f"{len(valid_paths)} STL(s) enviado(s) para a mesa aberta! (Se pedir permissão de execução, clique em Permitir.)",
      }
    except Exception as exc:
      return {
        "type": "plate_send_result",
        "ok": False,
        "fallback_copy": valid_paths[0],
        "message": f"Bloqueado ao enviar para a mesa ({exc}). Verifique a permissão 'process-spawn' do plugin ou use Ctrl+V.",
      }

  # 3. Fallback Windows: associação de arquivo `.stl`
  if sys.platform == "win32" and hasattr(os, "startfile"):
    try:
      for vp in valid_paths:
        os.startfile(vp)  # type: ignore[attr-defined]
      return {
        "type": "plate_send_result",
        "ok": True,
        "method": "os_startfile",
        "count": len(valid_paths),
        "message": f"{len(valid_paths)} STL(s) aberto(s) via sistema.",
      }
    except Exception as exc:
      return {
        "type": "plate_send_result",
        "ok": False,
        "fallback_copy": valid_paths[0],
        "message": f"Falha ao abrir arquivo ({exc}). Endereço copiado — use Ctrl+V.",
      }

  return {
    "type": "plate_send_result",
    "ok": False,
    "fallback_copy": valid_paths[0],
    "message": "Executável do OrcaSlicer não localizado. Endereço copiado — use Preparar → Adicionar ou Substituir por STL.",
  }


def _album_list_stls(out_dir: Path, max_files: int = 60, max_thumb_tris: int = 380) -> List[Dict[str, Any]]:
  """Lista arquivos `.stl` da pasta de saída com amostra leve de triângulos para miniatura 3D."""
  import datetime

  if not out_dir.exists():
    return []
  files = sorted(out_dir.glob("*.stl"), key=lambda p: p.stat().st_mtime, reverse=True)[:max_files]
  items: List[Dict[str, Any]] = []
  for fp in files:
    try:
      st = fp.stat()
      tris = read_stl_triangles(fp)
      n_tris = len(tris)
      step = max(1, n_tris // max_thumb_tris) if n_tris > max_thumb_tris else 1
      sampled = tris[::step][:max_thumb_tris]
      dt_str = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%d/%m %H:%M")
      items.append({
        "name": fp.name,
        "path": str(fp),
        "size_kb": round(st.st_size / 1024.0, 1),
        "modified": dt_str,
        "triangles": n_tris,
        "thumb_tris": _flatten_tris(sampled),
      })
    except Exception:
      continue
  return items


def _sanitize_filename(name: str) -> str:
  cleaned = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (name or "peca").strip())
  return cleaned.strip("_") or "peca"


def _extract_bbox_size(obj: Any) -> Optional[Tuple[float, float, float]]:
  for attr in ("bounding_box", "instance_bounding_box", "mesh_bounding_box"):
    fn = getattr(obj, attr, None)
    if callable(fn):
      try:
        bb = fn()
        size = getattr(bb, "size", None)
        s = size() if callable(size) else size
        if s is not None:
          return (float(s[0]), float(s[1]), float(s[2]))
        if hasattr(bb, "min") and hasattr(bb, "max"):
          return (float(bb.max[0] - bb.min[0]), float(bb.max[1] - bb.min[1]), float(bb.max[2] - bb.min[2]))
      except Exception:
        pass
  volumes_attr = getattr(obj, "volumes", None)
  volumes = volumes_attr() if callable(volumes_attr) else volumes_attr
  if not volumes:
    return None
  min_x = min_y = min_z = float("inf")
  max_x = max_y = max_z = float("-inf")
  found = False
  for vol in volumes:
    mesh_attr = getattr(vol, "mesh", None)
    mesh = mesh_attr() if callable(mesh_attr) else mesh_attr
    if mesh is None:
      continue
    verts_attr = getattr(mesh, "vertices", None)
    verts = verts_attr() if callable(verts_attr) else verts_attr
    if not verts:
      continue
    for v in verts:
      x, y, z = float(v[0]), float(v[1]), float(v[2])
      min_x, max_x = min(min_x, x), max(max_x, x)
      min_y, max_y = min(min_y, y), max(max_y, y)
      min_z, max_z = min(min_z, z), max(max_z, z)
      found = True
  return (max(0.0, max_x - min_x), max(0.0, max_y - min_y), max(0.0, max_z - min_z)) if found else None


def _detect_plate_info() -> Tuple[Optional[int], List[Dict[str, Any]]]:
  """Lê o índice da mesa ativa em `model.current_plate_index` (API real do OrcaSlicer)."""
  active_plate: Optional[int] = None
  if not HAS_ORCA:
    return active_plate, []
  try:
    model = orca.host.model() if hasattr(orca.host, "model") else None
  except Exception:
    model = None
  if model is not None:
    for attr in ("current_plate_index", "active_plate_index", "cur_plate_idx"):
      val = getattr(model, attr, None)
      if val is None:
        continue
      try:
        res = val() if callable(val) else val
        if isinstance(res, int) and res >= 0:
          active_plate = res
          break
      except Exception:
        pass
  return active_plate, []


def _get_object_xy_offset(obj: Any) -> Optional[Tuple[float, float]]:
  """Obtém o offset (X, Y) em mm da primeira instância do objeto."""
  try:
    inst_attr = getattr(obj, "instances", None)
    instances = inst_attr() if callable(inst_attr) else (inst_attr or [])
    if not instances:
      return None
    inst0 = instances[0]
    off_attr = getattr(inst0, "offset", None)
    off = off_attr() if callable(off_attr) else off_attr
    if off is not None and len(off) >= 2:
      return (float(off[0]), float(off[1]))
  except Exception:
    pass
  return None


def _assign_plate_indices_by_offset(offsets: List[Optional[Tuple[float, float]]]) -> Tuple[List[Optional[int]], List[Dict[str, Any]]]:
  """Agrupa peças por mesa usando as coordenadas (X, Y) das instâncias na área de impressão."""
  valid = [(i, off) for i, off in enumerate(offsets) if off is not None]
  if not valid:
    return [None] * len(offsets), []
  # Agrupa em blocos onde os centros pertencem à mesma mesa (limite prático de 260 mm por mesa).
  # Ordena por faixa de Y (linhas de mesas de 300 mm) e depois X.
  valid.sort(key=lambda item: (round(item[1][1] / 300.0), item[1][0]))
  clusters: List[Dict[str, Any]] = []
  assigned: List[Optional[int]] = [None] * len(offsets)
  for idx, (ox, oy) in valid:
    placed = False
    for c_idx, cl in enumerate(clusters):
      nx_min = min(cl["min_x"], ox)
      nx_max = max(cl["max_x"], ox)
      ny_min = min(cl["min_y"], oy)
      ny_max = max(cl["max_y"], oy)
      if (nx_max - nx_min) <= 255.0 and (ny_max - ny_min) <= 255.0:
        cl["min_x"], cl["max_x"], cl["min_y"], cl["max_y"] = nx_min, nx_max, ny_min, ny_max
        assigned[idx] = c_idx
        placed = True
        break
    if not placed:
      c_idx = len(clusters)
      clusters.append({"min_x": ox, "max_x": ox, "min_y": oy, "max_y": oy})
      assigned[idx] = c_idx
  # Reordena mesas na leitura natural: linha Y (topo->baixo ou baixo->cima) e coluna X (esquerda->direita)
  order = sorted(range(len(clusters)), key=lambda ci: (round(((clusters[ci]["min_y"] + clusters[ci]["max_y"]) * 0.5) / 300.0), (clusters[ci]["min_x"] + clusters[ci]["max_x"]) * 0.5))
  remap = {old: new for new, old in enumerate(order)}
  assigned = [remap[a] if a is not None else None for a in assigned]
  plates = [{"index": new_idx, "name": f"Mesa {new_idx + 1}"} for new_idx in range(len(order))]
  return assigned, plates


def get_plates_meta(plate_list: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
  active_plate, _ = _detect_plate_info()
  if plate_list is None:
    objs = list_plate_objects()
    seen = sorted({int(o["plate_index"]) for o in objs if isinstance(o.get("plate_index"), int)})
    plate_list = [{"index": idx, "name": f"Mesa {idx + 1}"} for idx in seen]
  return {
    "active_plate": active_plate,
    "plates": plate_list,
    "has_plate_info": bool(plate_list or active_plate is not None),
  }


def list_plate_objects() -> List[Dict[str, Any]]:
  if not HAS_ORCA:
    return []
  try:
    model = orca.host.model()
    objs_attr = getattr(model, "objects", None)
    raw_objects = objs_attr() if callable(objs_attr) else (objs_attr or [])
  except Exception:
    return []
  offsets = [_get_object_xy_offset(obj) for obj in raw_objects]
  plate_indices, _plates = _assign_plate_indices_by_offset(offsets)
  items: List[Dict[str, Any]] = []
  for idx, obj in enumerate(raw_objects):
    name_attr = getattr(obj, "name", None)
    name = name_attr() if callable(name_attr) else (name_attr or f"Objeto {idx + 1}")
    size = _extract_bbox_size(obj) or (20.0, 20.0, 20.0)
    sx, sy, sz = (round(size[0], 2), round(size[1], 2), round(size[2], 2))
    items.append({
      "index": idx,
      "name": str(name),
      "width": sx,
      "depth": sy,
      "height": sz,
      "primitive": detect_primitive_type(str(name), sx, sy, sz),
      "plate_index": plate_indices[idx] if idx < len(plate_indices) else None,
    })
  return items


def _build_tris_from_payload(payload: Dict[str, Any], is_preview: bool = False) -> Tuple[List[Tri], Dict[str, Any]]:
  primitive = str(payload.get("primitive", "box")).lower()
  width = float(payload.get("width", 25.0))
  depth = float(payload.get("depth", width))
  height = float(payload.get("height", 25.0))
  radius = float(payload.get("radius", 0.0))
  style = str(payload.get("style", "fillet")).lower()
  edges = str(payload.get("edges", "all")).lower()
  segments = int(payload.get("segments", 8))
  if is_preview:
    segments = min(segments, 10)
  radial_segments = int(payload.get("radial_segments", 36 if is_preview else 64))
  diameter_top_raw = payload.get("diameter_top", 0.0)
  diameter_top = float(diameter_top_raw) if diameter_top_raw not in (None, "") else 0.0
  inner_raw = payload.get("inner_diameter", None)
  inner_diam = float(inner_raw) if inner_raw not in (None, "") else None
  sides = int(payload.get("sides", 6) or 6)
  top_scale = float(payload.get("top_scale", 0.0) or 0.0)
  edge_config = payload.get("edge_config") if isinstance(payload.get("edge_config"), dict) else None

  tris = generate_primitive(
    primitive=primitive, width=width, depth=depth, height=height, radius=radius,
    style=style, edges=edges, segments=segments, radial_segments=radial_segments,
    diameter_top=diameter_top, edge_config=edge_config,
    inner_diameter=inner_diam, sides=sides, top_scale=top_scale,
  )
  return tris, compute_mesh_stats(tris)


def _flatten_tris(tris: Sequence[Tri]) -> List[float]:
  flat: List[float] = []
  for a, b, c in tris:
    flat.extend((
      round(a[0], 2), round(a[1], 2), round(a[2], 2),
      round(b[0], 2), round(b[1], 2), round(b[2], 2),
      round(c[0], 2), round(c[1], 2), round(c[2], 2),
    ))
  return flat


_ACTIVE_READY_NAME = "peca_pronta"
_ACTIVE_READY_TRIS: List[Tri] = []


def _load_ready_mesh(payload: Dict[str, Any]) -> Tuple[str, List[Tri]]:
  global _ACTIVE_READY_NAME, _ACTIVE_READY_TRIS
  if payload.get("source") == "plate":
    name, tris = extract_plate_object_tris(int(payload.get("index", 0)))
    _ACTIVE_READY_NAME, _ACTIVE_READY_TRIS = name, tris
    return name, tris
  stl_raw = str(payload.get("stl_path", "")).strip().strip('"')
  if stl_raw:
    p = Path(stl_raw)
    if not p.is_file():
      raise FileNotFoundError(f"Arquivo STL não encontrado: {p}")
    tris = read_stl_triangles(p)
    _ACTIVE_READY_NAME, _ACTIVE_READY_TRIS = p.stem, tris
    return p.stem, tris
  if _ACTIVE_READY_TRIS:
    return _ACTIVE_READY_NAME, _ACTIVE_READY_TRIS
  raise ValueError("Informe um arquivo STL ou escolha uma peça da mesa.")


def _handle_ready_response(name: str, tris: List[Tri], angle_deg: float) -> Dict[str, Any]:
  sharp = detect_sharp_edges(tris, angle_deg=angle_deg)
  loops = group_edge_loops(sharp)
  max_preview_tris = 80000
  too_large = len(tris) > max_preview_tris
  preview_tris = tris[:max_preview_tris] if too_large else tris
  for e in sharp:
    e["loop_id"] = loops.get(e["id"], 0)
  return {
    "type": "ready_loaded",
    "ok": True,
    "name": name,
    "sharp_edges": sharp[:600],
    "total_sharp": len(sharp),
    "tris": _flatten_tris(preview_tris),
    "stats": compute_mesh_stats(tris),
    "truncated": too_large,
  }


def _run_ready_ops(tris: List[Tri], sharp: List[Dict[str, Any]], ops: List[Dict[str, Any]]) -> Tuple[List[Tri], int]:
  """Aplica cumulativamente uma lista de operações booleanas sobre a malha base."""
  if not ops:
    return tris, 0
  cur = tris
  total_edges = 0
  sharp_by_id = {e["id"]: e for e in sharp}
  for op in ops:
    sel_ids = op.get("selected_ids") or []
    selected = [sharp_by_id[eid] for eid in sel_ids if eid in sharp_by_id] if sel_ids else sharp
    if not selected:
      continue
    total_edges += len(selected)
    cur = boolean_round_mesh_edges(
      cur,
      selected,
      distance=float(op.get("distance", 2.0)),
      style=str(op.get("style", "fillet")).lower(),
      segments=max(6, int(op.get("segments", 12))),
      extend_ends=float(op.get("extend_ends", 0.12)),
      trim_start=float(op.get("trim_start", 0.0)),
      trim_end=float(op.get("trim_end", 0.0)),
      edge_trims=op.get("edge_trims") if isinstance(op.get("edge_trims"), dict) else None,
    )
  return cur, total_edges


def handle_ui_message(data: Any) -> Dict[str, Any]:
  if isinstance(data, str):
    try:
      payload = json.loads(data)
    except json.JSONDecodeError as exc:
      return {"type": "error", "message": f"JSON inválido: {exc}"}
  elif isinstance(data, dict):
    payload = data
  else:
    return {"type": "error", "message": "Formato de mensagem não suportado."}

  msg_type = payload.get("type", "")
  try:
    if msg_type == "init":
      prefs = load_prefs()
      return {
        "type": "init_data",
        "objects": list_plate_objects(),
        "plates_meta": get_plates_meta(),
        "default_output_dir": prefs["output_dir"],
        "prefs": prefs,
        "has_orca": HAS_ORCA,
      }
    if msg_type == "refresh_objects":
      return {
        "type": "objects_data",
        "objects": list_plate_objects(),
        "plates_meta": get_plates_meta(),
      }
    if msg_type == "load_prefs":
      return {"type": "prefs_data", "prefs": load_prefs()}
    if msg_type == "save_prefs":
      return {"type": "prefs_saved", "ok": True, "prefs": save_prefs(payload)}
    if msg_type == "preview":
      tris, stats = _build_tris_from_payload(payload, is_preview=True)
      return {"type": "preview_data", "ok": True, "tris": _flatten_tris(tris), "stats": stats}
    if msg_type == "generate":
      tris, stats = _build_tris_from_payload(payload, is_preview=False)
      source_name = str(payload.get("name") or payload.get("primitive") or "peca")
      ec = payload.get("edge_config")
      out_dir_raw = str(payload.get("output_dir") or "").strip()
      out_dir = Path(out_dir_raw).expanduser() if out_dir_raw else Path(load_prefs()["output_dir"])
      if out_dir_raw:
        save_prefs({"output_dir": out_dir_raw, "segments": int(payload.get("segments", 8))})
      suffix = f"{len(ec)}arestas" if isinstance(ec, dict) and ec else "custom"
      out_path = _unique_stl_path(out_dir, f"{_sanitize_filename(source_name)}_{suffix}")
      write_binary_stl(out_path, tris, header_text=f"OrcaFillet {source_name} v0.7.0")
      return {"type": "generate_result", "ok": True, "path": str(out_path), "filename": out_path.name, "stats": stats}
    if msg_type == "load_ready_mesh":
      name, tris = _load_ready_mesh(payload)
      return _handle_ready_response(name, tris, float(payload.get("angle_deg", 35.0)))
    if msg_type == "upload_stl_and_load":
      import base64 as _b64

      raw_name = str(payload.get("filename") or "importado.stl")
      stem = _sanitize_filename(Path(raw_name).stem or "importado")
      data_b64 = str(payload.get("data_b64") or "").strip()
      if "," in data_b64:
        data_b64 = data_b64.split(",", 1)[1]
      if not data_b64:
        raise ValueError("Arquivo STL vazio ou inválido.")
      raw_bytes = _b64.b64decode(data_b64)
      imp_dir = _storage_dir() / "imported_stls"
      imp_dir.mkdir(parents=True, exist_ok=True)
      dest = imp_dir / f"{stem}.stl"
      dest.write_bytes(raw_bytes)
      tris = read_stl_triangles(dest)
      resp = _handle_ready_response(Path(raw_name).stem or stem, tris, float(payload.get("angle_deg", 35.0)))
      resp["saved_path"] = str(dest)
      return resp
    if msg_type == "preview_ready_mesh":
      name, tris = _load_ready_mesh(payload)
      angle = float(payload.get("angle_deg", 35.0))
      sharp = detect_sharp_edges(tris, angle_deg=angle)
      ops = payload.get("ops")
      if isinstance(ops, list):
        new_tris, mod_count = _run_ready_ops(tris, sharp, ops)
        last_op = ops[-1] if ops else {}
        style = str(last_op.get("style", payload.get("style", "fillet"))).lower()
        dist = float(last_op.get("distance", payload.get("distance", 2.0)))
      else:
        sel_ids = set(payload.get("selected_ids") or [])
        selected = [e for e in sharp if e["id"] in sel_ids] if sel_ids else sharp
        style = str(payload.get("style", "fillet")).lower()
        dist = float(payload.get("distance", 2.0))
        segs = max(6, int(payload.get("segments", 12)))
        ext = float(payload.get("extend_ends", 0.12))
        ts = float(payload.get("trim_start", 0.0))
        te = float(payload.get("trim_end", 0.0))
        new_tris = boolean_round_mesh_edges(tris, selected, distance=dist, style=style, segments=segs, extend_ends=ext, trim_start=ts, trim_end=te)
        mod_count = len(selected)
      max_preview_tris = 80000
      return {
        "type": "ready_preview_data",
        "ok": True,
        "name": name,
        "tris": _flatten_tris(new_tris[:max_preview_tris]),
        "stats": compute_mesh_stats(new_tris),
        "modified_edges": mod_count,
        "ops_count": len(ops) if isinstance(ops, list) else 1,
        "style": style,
        "distance": dist,
      }
    if msg_type == "apply_ready_mesh":
      name, tris = _load_ready_mesh(payload)
      angle = float(payload.get("angle_deg", 35.0))
      sharp = detect_sharp_edges(tris, angle_deg=angle)
      ops = payload.get("ops")
      if isinstance(ops, list) and len(ops) > 0:
        new_tris, _ = _run_ready_ops(tris, sharp, ops)
        last_op = ops[-1]
        style = str(last_op.get("style", "fillet")).lower()
        dist = float(last_op.get("distance", 2.0))
      else:
        sel_ids = set(payload.get("selected_ids") or [])
        selected = [e for e in sharp if e["id"] in sel_ids] if sel_ids else sharp
        style = str(payload.get("style", "fillet")).lower()
        dist = float(payload.get("distance", 2.0))
        segs = max(6, int(payload.get("segments", 12)))
        ext = float(payload.get("extend_ends", 0.12))
        ts = float(payload.get("trim_start", 0.0))
        te = float(payload.get("trim_end", 0.0))
        new_tris = boolean_round_mesh_edges(tris, selected, distance=dist, style=style, segments=segs, extend_ends=ext, trim_start=ts, trim_end=te)
      out_dir_raw = str(payload.get("output_dir") or "").strip()
      out_dir = Path(out_dir_raw).expanduser() if out_dir_raw else Path(load_prefs()["output_dir"])
      tag = f"{len(ops)}ops" if isinstance(ops, list) and len(ops) > 1 else f"{style}_{dist:g}mm"
      out_path = _unique_stl_path(out_dir, f"{_sanitize_filename(name)}_{tag}")
      write_binary_stl(out_path, new_tris, header_text=f"OrcaFillet {tag} v0.7.0")
      return {"type": "generate_result", "ok": True, "path": str(out_path), "filename": out_path.name, "stats": compute_mesh_stats(new_tris)}
    if msg_type == "inspect_stl":
      name, tris = _load_ready_mesh(payload)
      sharp = detect_sharp_edges(tris, angle_deg=float(payload.get("angle_deg", 35.0)))
      loops = group_edge_loops(sharp)
      for e in sharp:
        e["loop_id"] = loops.get(e["id"], 0)
      return {"type": "stl_inspected", "ok": True, "name": name, "path": str(payload.get("stl_path", "")), "sharp_edges": sharp[:400], "total_sharp": len(sharp), "stats": compute_mesh_stats(tris)}
    if msg_type == "bevel_stl":
      name, tris = _load_ready_mesh(payload)
      sharp = detect_sharp_edges(tris, angle_deg=float(payload.get("angle_deg", 35.0)))
      sel_ids = set(payload.get("selected_ids") or [])
      selected = [e for e in sharp if (not sel_ids or e["id"] in sel_ids)]
      style = str(payload.get("style", "chamfer")).lower()
      dist = float(payload.get("distance", 1.0))
      new_tris = round_mesh_edges(tris, selected, distance=dist, style=style)
      out_dir_raw = str(payload.get("output_dir") or "").strip()
      out_dir = Path(out_dir_raw).expanduser() if out_dir_raw else Path(load_prefs()["output_dir"])
      out_path = out_dir / f"{_sanitize_filename(name)}_{style}_{dist:g}mm.stl"
      write_binary_stl(out_path, new_tris, header_text="OrcaFillet STL v0.4.0")
      return {"type": "generate_result", "ok": True, "path": str(out_path), "filename": out_path.name, "stats": compute_mesh_stats(new_tris)}
    if msg_type == "list_album":
      out_dir_raw = str(payload.get("output_dir") or "").strip()
      out_dir = Path(out_dir_raw).expanduser() if out_dir_raw else Path(load_prefs()["output_dir"])
      return {"type": "album_data", "ok": True, "folder": str(out_dir), "items": _album_list_stls(out_dir)}
    if msg_type == "delete_album_stls":
      paths = payload.get("paths") or []
      deleted = 0
      for p_str in paths:
        try:
          fp = Path(str(p_str))
          if fp.is_file() and fp.suffix.lower() == ".stl":
            fp.unlink()
            deleted += 1
        except Exception:
          pass
      out_dir_raw = str(payload.get("output_dir") or "").strip()
      out_dir = Path(out_dir_raw).expanduser() if out_dir_raw else Path(load_prefs()["output_dir"])
      return {"type": "album_deleted", "ok": True, "deleted": deleted, "folder": str(out_dir), "items": _album_list_stls(out_dir)}
    if msg_type == "send_to_plate":
      paths = payload.get("paths") or []
      if isinstance(paths, str):
        paths = [paths]
      return _try_send_files_to_plate(paths)
    if msg_type == "open_folder":
      folder = Path(str(payload.get("path") or load_prefs()["output_dir"]))
      if folder.is_file():
        folder = folder.parent
      folder.mkdir(parents=True, exist_ok=True)
      if sys.platform == "win32" and hasattr(os, "startfile"):
        os.startfile(str(folder))  # type: ignore[attr-defined]
      return {"type": "folder_opened", "ok": True, "path": str(folder)}
    return {"type": "error", "message": f"Ação desconhecida: {msg_type}"}
  except Exception as exc:
    return {"type": "error", "message": str(exc)}


PAGE_HTML = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Arredondador de Primitivas 3D</title>
<style>
  :root {
    --bg: #1a1b1e; --panel: #25272b; --panel-alt: #1f2024; --border: #3a3d45;
    --text: #f2f3f5; --muted: #a6adb8; --accent: #00ae9b; --accent-bright: #00f5d4;
    --chamfer: #f59e0b; --hover: #ffe066; --danger: #ef4444; --radius: 8px;
  }
  * { box-sizing: border-box; }
  body { margin: 0; padding: 12px; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); font-size: 12.5px; user-select: none; }
  .header { display: flex; justify-content: flex-start; align-items: center; margin-bottom: 10px; gap: 16px; flex-wrap: wrap; }
  .header h1 { margin: 0; font-size: 17px; font-weight: 600; white-space: nowrap; }
  .tabs { display: flex; gap: 6px; flex-shrink: 0; }
  .tab-btn { padding: 5px 11px; border-radius: 6px; border: 1px solid var(--border); background: var(--panel); color: var(--muted); cursor: pointer; font-size: 12px; font-weight: 600; }
  .tab-btn.active { background: var(--accent); border-color: var(--accent); color: #081816; }
  .layout { display: grid; grid-template-columns: 225px 1fr 315px; gap: 12px; height: calc(100vh - 64px); min-height: 550px; position: relative; }
  .layout.hide-left { grid-template-columns: 1fr 315px; }
  .layout.hide-right { grid-template-columns: 225px 1fr; }
  .layout.hide-left.hide-right { grid-template-columns: 1fr; }
  .layout.hide-left .prim-left-panel { display: none; }
  .layout.hide-right .prim-right-panel { display: none; }
  .panel-restore-btn { position: absolute; top: 9px; z-index: 15; display: none; align-items: center; justify-content: center; width: 26px; height: 26px; border-radius: 6px; border: 1px solid var(--border); background: rgba(31, 32, 36, 0.94); color: var(--text); cursor: pointer; font-size: 13px; font-weight: 700; padding: 0; }
  .panel-restore-btn:hover { border-color: var(--accent-bright); color: var(--accent-bright); }
  .layout.hide-left .restore-left-btn { display: flex; left: 8px; }
  .layout.hide-right .restore-right-btn { display: flex; right: 8px; }
  .panel-collapse-btn { border: 1px solid var(--border); background: var(--panel-alt); color: var(--muted); border-radius: 5px; width: 24px; height: 22px; font-size: 12px; font-weight: 700; line-height: 1; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; padding: 0; }
  .panel-collapse-btn:hover { border-color: var(--accent-bright); color: var(--accent-bright); }
  @media (max-width: 1020px) { .layout, .layout.hide-left, .layout.hide-right, .layout.hide-left.hide-right { grid-template-columns: 1fr; height: auto; } }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 11px; display: flex; flex-direction: column; overflow: hidden; }
  .scroll { overflow-y: auto; flex: 1; padding-right: 2px; }
  .card-title { font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); margin: 0 0 7px; display: flex; justify-content: space-between; align-items: center; }
  .obj-item { background: var(--panel-alt); border: 1px solid var(--border); border-radius: 6px; padding: 7px 9px; margin-bottom: 6px; cursor: pointer; min-width: 0; overflow: hidden; }
  .obj-item:hover { border-color: var(--accent); }
  .obj-item.active { border-color: var(--accent-bright); background: rgba(0, 174, 155, 0.14); }
  .obj-name { font-weight: 600; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; word-break: break-word; line-height: 1.25; }
  .obj-meta { font-size: 10.5px; color: var(--muted); margin-top: 2px; overflow-wrap: anywhere; }
  .viewport-card { padding: 0; position: relative; background: #141518; }
  canvas { width: 100%; height: 100%; display: block; cursor: grab; }
  canvas.dragging { cursor: grabbing; }
  canvas.hover-edge { cursor: pointer; }
  .vp-toolbar { position: absolute; top: 9px; left: 9px; right: 9px; display: flex; justify-content: space-between; pointer-events: none; gap: 6px; flex-wrap: wrap; }
  .vp-group { display: flex; gap: 4px; pointer-events: auto; flex-wrap: wrap; }
  .vp-toolbar-vert { position: absolute; top: 9px; left: 9px; display: flex; flex-direction: column; gap: 4px; pointer-events: auto; z-index: 8; background: rgba(24, 25, 29, 0.86); border: 1px solid var(--border); border-radius: 7px; padding: 5px; max-height: calc(100% - 54px); overflow-y: auto; transition: left 0.15s ease; }
  .layout.hide-left .vp-toolbar-vert { left: 42px; }
  .vp-toolbar-vert .pill-btn { display: flex; align-items: center; gap: 6px; width: 100%; justify-content: flex-start; text-align: left; white-space: nowrap; padding: 5px 8px; }
  .vp-toolbar-vert .pill-btn svg { width: 14px; height: 14px; flex-shrink: 0; }
  .vp-toolbar-vert .v-sep { border-top: 1px solid var(--border); margin: 2px 0; }
  .vp-toolbar-vert .v-min-btn { justify-content: center; padding: 3px 6px; font-size: 11px; color: var(--muted); }
  .vp-toolbar-vert.minimized { padding: 4px; }
  .vp-toolbar-vert.minimized .pill-btn { width: 30px; height: 28px; justify-content: center; padding: 0; }
  .vp-toolbar-vert.minimized .pill-btn .lbl { display: none; }
  .vp-top-right { position: absolute; top: 9px; right: 9px; display: flex; gap: 4px; pointer-events: auto; z-index: 8; transition: right 0.15s ease; }
  .layout.hide-right .vp-top-right { right: 42px; }
  .vp-top-right .pill-btn { display: inline-flex; align-items: center; gap: 5px; }
  .vp-top-right .pill-btn svg { width: 14px; height: 14px; flex-shrink: 0; }
  .pill-btn.danger-outline { border-color: rgba(239, 68, 68, 0.5); color: #fca5a5; }
  .pill-btn.danger-outline:hover { border-color: var(--danger); background: rgba(239, 68, 68, 0.18); color: #fee2e2; }
  .vp-hint { position: absolute; bottom: 8px; left: 9px; right: 9px; display: flex; justify-content: space-between; font-size: 11px; color: #c7cdd8; background: rgba(18, 19, 22, 0.78); padding: 5px 9px; border-radius: 6px; pointer-events: none; }
  .pill-btn { border: 1px solid var(--border); background: rgba(31, 32, 36, 0.92); color: var(--text); border-radius: 5px; padding: 4px 8px; font-size: 11px; cursor: pointer; }
  .pill-btn:hover { border-color: var(--accent-bright); }
  .pill-btn.active { background: var(--accent); border-color: var(--accent); color: #081816; font-weight: 700; }
  .field { margin-bottom: 8px; }
  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; }
  .grid-3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px; }
  label { display: block; font-size: 10.5px; color: var(--muted); margin-bottom: 3px; }
  input[type="text"], input[type="number"], select { width: 100%; padding: 6px 8px; border-radius: 5px; border: 1px solid var(--border); background: var(--panel-alt); color: var(--text); font-size: 12px; }
  input[type="range"] { width: 100%; accent-color: var(--accent); }
  .seg-group { display: flex; gap: 5px; }
  .seg-btn { flex: 1; padding: 6px; border-radius: 5px; border: 1px solid var(--border); background: var(--panel-alt); color: var(--text); font-size: 11px; cursor: pointer; }
  .seg-btn.active-fillet { background: var(--accent); border-color: var(--accent); color: #091815; font-weight: 700; }
  .seg-btn.active-chamfer { background: var(--chamfer); border-color: var(--chamfer); color: #1b1102; font-weight: 700; }
  .seg-btn.active-none { background: #4b5563; border-color: #6b7280; color: #fff; font-weight: 600; }
  .btn { width: 100%; border: none; border-radius: 6px; padding: 8px 10px; font-weight: 700; font-size: 12px; cursor: pointer; background: var(--accent); color: #081816; }
  .btn:hover { background: #00c4ae; }
  .btn-apply { background: #2d8cff; color: #fff; margin-bottom: 7px; }
  .btn-apply:hover { background: #489cff; }
  .btn-sec { background: var(--panel-alt); color: var(--text); border: 1px solid var(--border); border-radius: 5px; padding: 5px 8px; font-size: 11px; cursor: pointer; }
  .btn-sec:hover { border-color: var(--accent); }
  .rules-list { display: flex; flex-direction: column; gap: 4px; margin-bottom: 7px; max-height: 115px; overflow-y: auto; }
  .rule-pill { display: flex; justify-content: space-between; align-items: center; background: var(--panel-alt); border: 1px solid var(--border); border-left: 3px solid var(--accent); border-radius: 5px; padding: 4px 7px; font-size: 11px; }
  .rule-pill.chamfer { border-left-color: var(--chamfer); }
  .rule-del { background: none; border: none; color: #f87171; cursor: pointer; font-weight: 700; font-size: 13px; padding: 0 4px; }
  .presets { display: grid; grid-template-columns: 1fr 1fr; gap: 5px; margin-bottom: 8px; }
  .status { margin-top: 8px; padding: 8px 9px; border-radius: 6px; font-size: 11px; display: none; word-break: break-word; user-select: text; }
  .status.ok { display: block; background: rgba(45, 199, 112, 0.14); border: 1px solid rgba(45, 199, 112, 0.5); color: #d6ffe6; }
  .status.err { display: block; background: rgba(239, 68, 68, 0.14); border: 1px solid rgba(239, 68, 68, 0.5); color: #ffd7d8; }
  .divider { border-top: 1px solid var(--border); margin: 8px 0; }
  .badge { font-size: 11px; color: var(--accent-bright); font-weight: 600; }
  .single-panel { max-width: 720px; margin: 10px auto; }
  .album-wrap { display: none; flex-direction: column; gap: 10px; height: calc(100vh - 64px); min-height: 520px; }
  .album-toolbar { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .album-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(195px, 1fr)); gap: 10px; overflow-y: auto; flex: 1; padding: 2px; align-content: start; align-items: start; }
  .album-card { background: var(--panel-alt); border: 1px solid var(--border); border-radius: 8px; padding: 8px; display: flex; flex-direction: column; gap: 6px; position: relative; height: 214px; justify-content: flex-start; }
  .album-card.checked { border-color: var(--accent-bright); background: rgba(0, 174, 155, 0.12); }
  .album-thumb { width: 100%; height: 128px; flex-shrink: 0; background: #141518; border-radius: 6px; display: block; }
  .album-check { position: absolute; top: 12px; left: 12px; width: 16px; height: 16px; accent-color: var(--accent); cursor: pointer; }
  .album-name { font-size: 11.5px; font-weight: 600; word-break: break-all; line-height: 1.3; height: 30px; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
  .album-meta { font-size: 10px; color: var(--muted); margin-top: auto; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
</style>
</head>
<body>
  <div class="header">
    <div>
      <h1>OrcaFillet <span style="font-size:11px;color:var(--muted);font-weight:400;">v1.1.1</span></h1>
    </div>
    <div class="tabs">
      <button class="tab-btn active" data-tab="prim" type="button">Peça na Mesa</button>
      <button class="tab-btn" data-tab="album" type="button">Álbum STLs</button>
      <button class="tab-btn" data-tab="slice" type="button">Fatiamento</button>
    </div>
    <select id="langSelect" aria-label="Idioma / Language" style="width:auto;min-width:118px;padding:4px 8px;font-size:11.5px;margin-left:auto;">
      <option value="pt-BR">🇧🇷 Português</option>
      <option value="en">🇺🇸 English</option>
      <option value="es">🇪🇸 Español</option>
    </select>
  </div>
  <input type="file" id="stlFilePicker" accept=".stl" style="display:none;" />

  <!-- ABA 1: Primitivas 3D -->
  <div id="tab-prim" class="layout">
    <button class="panel-restore-btn restore-left-btn" id="btnShowLeftPanel" type="button" title="Mostrar painel Peças na mesa">»</button>
    <button class="panel-restore-btn restore-right-btn" id="btnShowRightPanel" type="button" title="Mostrar painel de medidas e modificações">«</button>
    <div class="card prim-left-panel">
      <div class="card-title">
        <span>Peças na mesa</span>
        <span style="display:inline-flex;gap:4px;align-items:center;">
          <button class="btn-sec" id="btnRefresh" type="button">Atualizar</button>
          <button class="panel-collapse-btn" id="btnHideLeftPanel" type="button" title="Ocultar painel Peças na mesa">«</button>
        </span>
      </div>
      <div class="field" style="margin-bottom:6px;">
        <select id="plateFilterSelect" title="Filtrar peças por mesa" style="width:100%;font-size:11px;padding:4px 6px;">
          <option value="all">Todas as mesas</option>
        </select>
      </div>
      <div class="scroll" id="objList"><div class="obj-meta">Clique em <b>Atualizar</b> para ler as peças da mesa.</div></div>
      <div class="divider"></div>
      <div class="card-title"><span>Arquivo .stl</span></div>
      <div class="field"><input id="stlPathInputPrim" type="text" placeholder="Ex.: C:\Downloads\suporte.stl" /></div>
      <button class="btn-sec" id="btnInspectStlPrim" type="button" style="width:100%;margin-bottom:4px;">Carregar STL no 3D</button>
      <div class="divider"></div>
      <div class="card-title"><span>Presets rápidos</span></div>
      <div class="presets">
        <button class="btn-sec" data-preset="soft2" type="button">Suave 2 mm</button>
        <button class="btn-sec" data-preset="chamf15" type="button">Chanfro 1.5</button>
        <button class="btn-sec" data-preset="all3" type="button">Total 3 mm</button>
        <button class="btn-sec" data-preset="top25" type="button">Só topo 2.5</button>
      </div>
    </div>

    <div class="card viewport-card">
      <div class="vp-toolbar-vert" id="primVertToolbar">
        <button class="pill-btn v-min-btn" id="btnMinVertToolbar" type="button" title="Minimizar/Expandir barra de ferramentas">
          <span id="minVertIcon">«</span><span class="lbl" style="margin-left:4px;">Recolher</span>
        </button>
        <div class="v-sep"></div>
        <button class="pill-btn active" id="pickEdgeMode" type="button" title="Modo de seleção: Aresta">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><line x1="2.5" y1="13.5" x2="13.5" y2="2.5"/><circle cx="2.5" cy="13.5" r="1.4" fill="currentColor"/><circle cx="13.5" cy="2.5" r="1.4" fill="currentColor"/></svg>
          <span class="lbl">Aresta</span>
        </button>
        <button class="pill-btn" id="pickFaceMode" type="button" title="Modo de seleção: Face (4 arestas)">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><polygon points="8,1.8 14,5 14,11 8,14.2 2,11 2,5"/><polygon points="8,1.8 14,5 8,8.2 2,5" fill="currentColor" opacity="0.35"/></svg>
          <span class="lbl">Face (4)</span>
        </button>
        <div class="v-sep"></div>
        <button class="pill-btn" data-sel="all" type="button" title="Selecionar todas as arestas">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><rect x="2.5" y="2.5" width="11" height="11" rx="1.5"/><line x1="2.5" y1="8" x2="13.5" y2="8" stroke-dasharray="2 1.5"/><line x1="8" y1="2.5" x2="8" y2="13.5" stroke-dasharray="2 1.5"/></svg>
          <span class="lbl">Todas</span>
        </button>
        <button class="pill-btn" data-sel="top" type="button" title="Selecionar arestas do topo">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="2.5" y1="3.5" x2="13.5" y2="3.5" stroke-width="2.2"/><path d="M8 12.5V6.5M5.5 8.8L8 6.3l2.5 2.5"/></svg>
          <span class="lbl">Topo</span>
        </button>
        <button class="pill-btn" data-sel="bottom" type="button" title="Selecionar arestas da base">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="2.5" y1="12.5" x2="13.5" y2="12.5" stroke-width="2.2"/><path d="M8 3.5v6M5.5 7.2L8 9.7l2.5-2.5"/></svg>
          <span class="lbl">Base</span>
        </button>
        <button class="pill-btn" data-sel="vertical" type="button" title="Selecionar arestas verticais">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><line x1="4" y1="2.5" x2="4" y2="13.5"/><line x1="8" y1="2.5" x2="8" y2="13.5" opacity="0.45"/><line x1="12" y1="2.5" x2="12" y2="13.5"/></svg>
          <span class="lbl">Verticais</span>
        </button>
        <div class="v-sep"></div>
        <button class="pill-btn" data-sel="clear" type="button" title="Limpar seleção atual (mantém modificações)">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><rect x="2.5" y="2.5" width="11" height="11" rx="1.5" stroke-dasharray="2.5 2"/><line x1="5.5" y1="5.5" x2="10.5" y2="10.5"/><line x1="10.5" y1="5.5" x2="5.5" y2="10.5"/></svg>
          <span class="lbl">Limpar seleção</span>
        </button>
        <button class="pill-btn danger-outline" id="btnClearAllMods" type="button" title="Apagar todas as modificações e voltar ao original">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4.5h10M6 4.5V3h4v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5"/><line x1="6.8" y1="7" x2="6.8" y2="10.5"/><line x1="9.2" y1="7" x2="9.2" y2="10.5"/></svg>
          <span class="lbl">Limpar modificações</span>
        </button>
        <button class="pill-btn danger-outline" id="btnClearPrimWorkspace" type="button" title="Limpar área de trabalho e deixar a tela vazia">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2.5" width="12" height="11" rx="1.5"/><line x1="5.5" y1="5.5" x2="10.5" y2="10.5"/><line x1="10.5" y1="5.5" x2="5.5" y2="10.5"/></svg>
          <span class="lbl">Limpar área de trabalho</span>
        </button>
        <div class="v-sep"></div>
        <button class="pill-btn" id="btnUndoPrim" type="button" title="Desfazer (Ctrl+Z)">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5.5 6H2.5V3"/><path d="M2.8 6A5.5 5.5 0 1 1 4 11.5"/></svg>
          <span class="lbl">Desfazer</span>
        </button>
        <button class="pill-btn" id="btnTogglePrimLines" type="button" title="Mostrar linhas apenas no hover ou sempre">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M1.8 8s2.4-4 6.2-4 6.2 4 6.2 4-2.4 4-6.2 4-6.2-4-6.2-4z"/><circle cx="8" cy="8" r="1.8"/></svg>
          <span class="lbl" id="primLinesLbl">Linhas: Hover</span>
        </button>
      </div>
      <div class="vp-top-right">
        <button class="pill-btn" id="btnResetCam" type="button" title="Resetar câmera">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 5.5h2l1.2-1.8h4.6l1.2 1.8h2v7h-11z"/><circle cx="8" cy="9" r="2.2"/></svg>
          <span>Reset câmera</span>
        </button>
      </div>
      <canvas id="vp"></canvas>
      <div class="vp-hint">
        <span id="hoverLabel">Arraste para girar · Scroll zoom · Clique na aresta (ou modo Face)</span>
        <span id="meshStats">0 triângulos</span>
      </div>
    </div>

    <div class="card prim-right-panel">
      <div class="scroll">
        <div class="card-title">
          <span>Peça</span>
          <span style="display:inline-flex;gap:4px;align-items:center;">
            <button class="btn-sec" id="btnClearPieceFields" type="button" title="Limpar nome e medidas da peça">Limpar campos</button>
            <button class="panel-collapse-btn" id="btnHideRightPanel" type="button" title="Ocultar painel de medidas e modificações">»</button>
          </span>
        </div>
        <div class="grid-2">
          <div class="field"><label for="nameInput">Nome</label><input id="nameInput" type="text" value="cubo" /></div>
          <div class="field">
            <label for="primitiveSelect">Tipo</label>
            <select id="primitiveSelect">
              <option value="box">Cubo / Caixa</option>
              <option value="cylinder">Cilindro</option>
              <option value="disk">Disco</option>
              <option value="cone">Cone / Tronco</option>
              <option value="tube">Tubo (Oco)</option>
              <option value="prism">Prisma (N-lados)</option>
              <option value="pyramid">Pirâmide</option>
            </select>
          </div>
        </div>
        <div class="grid-3">
          <div class="field"><label id="widthLabel" for="widthInput">X (mm)</label><input id="widthInput" type="number" min="1" step="0.5" value="40" /></div>
          <div class="field" id="depthWrap"><label for="depthInput">Y (mm)</label><input id="depthInput" type="number" min="1" step="0.5" value="25" /></div>
          <div class="field"><label for="heightInput">Z (mm)</label><input id="heightInput" type="number" min="1" step="0.5" value="20" /></div>
        </div>
        <div class="field" id="coneTopWrap" style="display:none;"><label for="topDiamInput">Diâmetro topo (mm) — 0 para ponta</label><input id="topDiamInput" type="number" min="0" step="0.5" value="0" /></div>
        <div class="field" id="tubeInnerWrap" style="display:none;"><label for="innerDiamInput">Diâmetro interno do tubo (mm)</label><input id="innerDiamInput" type="number" min="0.5" step="0.5" value="20" /></div>
        <div class="field" id="prismSidesWrap" style="display:none;"><label for="sidesInput">Lados do prisma (3 a 32)</label><input id="sidesInput" type="number" min="3" max="32" step="1" value="6" /></div>
        <div class="field" id="pyrScaleWrap" style="display:none;"><label for="topScaleInput">Escala do topo (0 = ponta, 0.5 = tronco)</label><input id="topScaleInput" type="number" min="0" max="1" step="0.05" value="0.3" /></div>

        <div class="divider"></div>
        <div class="card-title"><span>Editar arestas</span><span class="badge" id="selCount">0 sel.</span></div>
        <div class="field">
          <div class="seg-group">
            <button type="button" class="seg-btn active-fillet" data-style="fillet">Fillet</button>
            <button type="button" class="seg-btn" data-style="chamfer">Chanfro</button>
            <button type="button" class="seg-btn" data-style="none">Remover</button>
          </div>
        </div>
        <div class="grid-2" id="radiusWrap">
          <div class="field"><label for="radiusRange">Raio / Chanfro</label><input id="radiusRange" type="range" min="0.2" max="15" step="0.2" value="3" /></div>
          <div class="field"><label for="radiusNum">mm</label><input id="radiusNum" type="number" min="0.2" max="50" step="0.2" value="3" /></div>
        </div>
        <button class="btn btn-apply" id="btnApplyRule" type="button">Aplicar nas arestas selecionadas</button>
        <div class="card-title"><span>Regras ativas</span><button class="btn-sec" id="btnClearRules" type="button">Limpar</button></div>
        <div class="rules-list" id="rulesList"></div>
        <div class="field"><label for="segmentsRange">Suavidade: <b id="segmentsVal">8</b> seg.</label><input id="segmentsRange" type="range" min="2" max="20" step="1" value="8" /></div>
        <div class="divider"></div>
        <div class="field"><label for="outputDirInput">Pasta de saída (salva automaticamente)</label><input id="outputDirInput" type="text" /></div>
        <div class="grid-2"><button class="btn" id="btnGenerate" type="button">Gerar STL</button><button class="btn-sec" id="btnOpenFolder" type="button">Abrir pasta</button></div>
        <div id="statusBox" class="status"></div>
      </div>
    </div>
  </div>

  <!-- ABA 2: Peças Prontas (STL / Mesa) com Editor 3D -->
  <div id="tab-stl" class="layout" style="display:none;">
    <button class="panel-restore-btn restore-left-btn" id="btnShowReadyLeftPanel" type="button" title="Mostrar painel Carregar peça pronta">»</button>
    <button class="panel-restore-btn restore-right-btn" id="btnShowReadyRightPanel" type="button" title="Mostrar painel de acabamento">«</button>
    <div class="card prim-left-panel">
      <div class="card-title">
        <span>Peças na mesa</span>
        <button class="panel-collapse-btn" id="btnHideReadyLeftPanel" type="button" title="Ocultar painel Peças na mesa">«</button>
      </div>
      <div class="field"><label for="stlPathInput">Arquivo .stl (ou clique numa peça da mesa abaixo)</label><input id="stlPathInput" type="text" placeholder="Ex.: C:\Downloads\suporte.stl" /></div>
      <div class="field"><label for="stlAngleInput">Ângulo mínimo (graus)</label><input id="stlAngleInput" type="number" min="10" max="170" step="5" value="35" /></div>
      <button class="btn-sec" id="btnInspectStl" type="button" style="width:100%;margin-bottom:8px;">Carregar STL no 3D</button>
      <div class="divider"></div>
      <div class="card-title"><span>Da mesa do OrcaSlicer</span><button class="btn-sec" id="btnRefreshReady" type="button">Atualizar</button></div>
      <div class="field" style="margin-bottom:6px;">
        <select id="readyPlateFilterSelect" title="Filtrar peças por mesa" style="width:100%;font-size:11px;padding:4px 6px;">
          <option value="all">Todas as mesas</option>
        </select>
      </div>
      <div class="scroll" id="readyObjList"><div class="obj-meta">Clique em <b>Atualizar</b> para listar peças da mesa.</div></div>
    </div>

    <div class="card viewport-card">
      <div class="vp-toolbar-vert" id="readyVertToolbar">
        <button class="pill-btn v-min-btn" id="btnMinReadyVertToolbar" type="button" title="Minimizar/Expandir barra de ferramentas">
          <span id="minReadyVertIcon">«</span><span class="lbl" style="margin-left:4px;">Recolher</span>
        </button>
        <div class="v-sep"></div>
        <button class="pill-btn active" id="readyPickEdge" type="button" title="Modo de seleção: Aresta">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><line x1="2.5" y1="13.5" x2="13.5" y2="2.5"/><circle cx="2.5" cy="13.5" r="1.4" fill="currentColor"/><circle cx="13.5" cy="2.5" r="1.4" fill="currentColor"/></svg>
          <span class="lbl">Aresta</span>
        </button>
        <button class="pill-btn" id="readyPickFace" type="button" title="Modo de seleção: Face (seleciona arestas da face)">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><polygon points="8,1.8 14,5 14,11 8,14.2 2,11 2,5"/><polygon points="8,1.8 14,5 8,8.2 2,5" fill="currentColor" opacity="0.35"/></svg>
          <span class="lbl">Face</span>
        </button>
        <button class="pill-btn" id="readyPickLoop" type="button" title="Modo de seleção: Cadeia (Loop)">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M5 10.5L3 8.5a2.8 2.8 0 0 1 4-4L8.5 6"/><path d="M11 5.5l2 2a2.8 2.8 0 0 1-4 4L7.5 10"/><line x1="6.5" y1="9.5" x2="9.5" y2="6.5"/></svg>
          <span class="lbl">Cadeia (Loop)</span>
        </button>
        <div class="v-sep"></div>
        <button class="pill-btn" id="readySelAll" type="button" title="Selecionar todas as arestas">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><rect x="2.5" y="2.5" width="11" height="11" rx="1.5"/><line x1="2.5" y1="8" x2="13.5" y2="8" stroke-dasharray="2 1.5"/><line x1="8" y1="2.5" x2="8" y2="13.5" stroke-dasharray="2 1.5"/></svg>
          <span class="lbl">Selecionar todas</span>
        </button>
        <button class="pill-btn" id="readySelTop" type="button" title="Selecionar arestas do topo">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="2.5" y1="3.5" x2="13.5" y2="3.5" stroke-width="2.2"/><path d="M8 12.5V6.5M5.5 8.8L8 6.3l2.5 2.5"/></svg>
          <span class="lbl">Topo</span>
        </button>
        <button class="pill-btn" id="readySelBottom" type="button" title="Selecionar arestas da base">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="2.5" y1="12.5" x2="13.5" y2="12.5" stroke-width="2.2"/><path d="M8 3.5v6M5.5 7.2L8 9.7l2.5-2.5"/></svg>
          <span class="lbl">Base</span>
        </button>
        <button class="pill-btn" id="readySelVertical" type="button" title="Selecionar arestas verticais">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><line x1="4" y1="2.5" x2="4" y2="13.5"/><line x1="8" y1="2.5" x2="8" y2="13.5" opacity="0.45"/><line x1="12" y1="2.5" x2="12" y2="13.5"/></svg>
          <span class="lbl">Verticais</span>
        </button>
        <div class="v-sep"></div>
        <button class="pill-btn" id="readySelClear" type="button" title="Limpar seleção atual (mantém modificações)">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><rect x="2.5" y="2.5" width="11" height="11" rx="1.5" stroke-dasharray="2.5 2"/><line x1="5.5" y1="5.5" x2="10.5" y2="10.5"/><line x1="10.5" y1="5.5" x2="5.5" y2="10.5"/></svg>
          <span class="lbl">Limpar seleção</span>
        </button>
        <button class="pill-btn danger-outline" id="btnClearReadyAllMods" type="button" title="Apagar todas as modificações e voltar ao original">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4.5h10M6 4.5V3h4v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5"/><line x1="6.8" y1="7" x2="6.8" y2="10.5"/><line x1="9.2" y1="7" x2="9.2" y2="10.5"/></svg>
          <span class="lbl">Limpar modificações</span>
        </button>
        <button class="pill-btn danger-outline" id="btnClearReadyWorkspace" type="button" title="Limpar área de trabalho e deixar a tela vazia">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2.5" width="12" height="11" rx="1.5"/><line x1="5.5" y1="5.5" x2="10.5" y2="10.5"/><line x1="10.5" y1="5.5" x2="5.5" y2="10.5"/></svg>
          <span class="lbl">Limpar área de trabalho</span>
        </button>
        <div class="v-sep"></div>
        <button class="pill-btn" id="btnUndoReady" type="button" title="Desfazer (Ctrl+Z)">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5.5 6H2.5V3"/><path d="M2.8 6A5.5 5.5 0 1 1 4 11.5"/></svg>
          <span class="lbl">Desfazer</span>
        </button>
        <button class="pill-btn" id="btnToggleHidden" type="button" title="Mostrar/ocultar linhas atrás da peça">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M1.8 8s2.4-4 6.2-4 6.2 4 6.2 4-2.4 4-6.2 4-6.2-4-6.2-4z"/><circle cx="8" cy="8" r="1.8"/></svg>
          <span class="lbl" id="hiddenLinesLbl">Atrás: Não</span>
        </button>
      </div>
      <div class="vp-top-right">
        <button class="pill-btn" id="readyResetCam" type="button" title="Resetar câmera">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 5.5h2l1.2-1.8h4.6l1.2 1.8h2v7h-11z"/><circle cx="8" cy="9" r="2.2"/></svg>
          <span>Reset câmera</span>
        </button>
      </div>
      <canvas id="vpReady"></canvas>
      <div class="vp-hint">
        <span id="readyHoverLabel">Carregue um STL ou peça da mesa · Arraste para girar · Clique nas arestas vivas</span>
        <span id="readyMeshStats">0 arestas</span>
      </div>
    </div>

    <div class="card prim-right-panel">
      <div class="scroll">
        <div class="card-title">
          <span>Acabamento da peça pronta</span>
          <span style="display:inline-flex;gap:5px;align-items:center;">
            <span class="badge" id="readySelCount">0 sel.</span>
            <button class="panel-collapse-btn" id="btnHideReadyRightPanel" type="button" title="Ocultar painel de acabamento">»</button>
          </span>
        </div>
        <div class="field">
          <label>Estilo</label>
          <div class="seg-group">
            <button type="button" class="seg-btn active-fillet" data-rstyle="fillet">Fillet (Suave)</button>
            <button type="button" class="seg-btn" data-rstyle="chamfer">Chanfro</button>
          </div>
        </div>
        <div class="grid-2">
          <div class="field"><label for="stlDistInput">Raio / Dist. (mm)</label><input id="stlDistInput" type="number" min="0.1" max="20" step="0.2" value="2.0" /></div>
          <div class="field"><label for="stlIterInput">Segmentos (Fillet)</label><input id="stlIterInput" type="number" min="4" max="32" step="2" value="12" /></div>
        </div>
        <div class="field">
          <label for="stlExtendSelect">Acabamento nas pontas (encontros / junções em T)</label>
          <select id="stlExtendSelect">
            <option value="0.12" selected>Limpar pontas (+0.12 mm — evita rebarbas)</option>
            <option value="0.25">Limpar forte (+0.25 mm)</option>
            <option value="0">Parar no vértice (0 mm — evita vincos)</option>
            <option value="-0.15">Recuar leve (-0.15 mm — paredes inclinadas)</option>
          </select>
        </div>
        <div class="field">
          <label>Passo do ajuste fino (mm)</label>
          <div class="seg-group" id="stepGroup">
            <button type="button" class="pill-btn" data-step="0.05">0.05</button>
            <button type="button" class="pill-btn active" data-step="0.1">0.1</button>
            <button type="button" class="pill-btn" data-step="0.2">0.2</button>
            <button type="button" class="pill-btn" data-step="0.4">0.4</button>
            <button type="button" class="pill-btn" data-step="0.5">0.5</button>
            <button type="button" class="pill-btn" data-step="1">1.0</button>
          </div>
        </div>
        <div class="grid-2">
          <div class="field">
            <label for="stlTrimStart" style="color:#fbbf24;">Recuo Início (● mm)</label>
            <div style="display:flex;gap:3px;">
              <button type="button" class="btn-sec" id="tsMinus" style="padding:4px 7px;">−</button>
              <input id="stlTrimStart" type="number" min="0" max="300" step="0.1" value="0" />
              <button type="button" class="btn-sec" id="tsPlus" style="padding:4px 7px;">+</button>
            </div>
          </div>
          <div class="field">
            <label for="stlTrimEnd" style="color:#4ade80;">Recuo Fim (● mm)</label>
            <div style="display:flex;gap:3px;">
              <button type="button" class="btn-sec" id="teMinus" style="padding:4px 7px;">−</button>
              <input id="stlTrimEnd" type="number" min="0" max="300" step="0.1" value="0" />
              <button type="button" class="btn-sec" id="tePlus" style="padding:4px 7px;">+</button>
            </div>
          </div>
        </div>
        <button class="btn btn-apply" id="btnPreviewReady" type="button">Aplicar na peça (acumular)</button>
        <div class="card-title" style="margin-top:6px;"><span>Cortes aplicados</span><button class="btn-sec" id="btnClearReadyOps" type="button">Limpar</button></div>
        <div class="rules-list" id="readyOpsList"><div class="obj-meta">Nenhum corte aplicado ainda.</div></div>
        <button class="btn" id="btnBevelStl" type="button" style="margin-bottom:6px;">Gerar STL arredondado</button>
        <button class="btn-sec" id="btnOpenReadyFolder" type="button" style="width:100%;">Abrir pasta de saída</button>
        <div id="stlInfo" class="obj-meta" style="margin-top:8px;"></div>
        <div id="stlStatus" class="status"></div>
      </div>
    </div>
  </div>

  <!-- ABA 3: Álbum STLs -->
  <div id="tab-album" class="card album-wrap">
    <div class="album-toolbar">
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
        <button class="btn-sec" id="btnAlbumRefresh" type="button">Atualizar álbum</button>
        <button class="btn-sec" id="btnAlbumSelAll" type="button">Marcar todos</button>
        <button class="btn-sec" id="btnAlbumClear" type="button">Desmarcar</button>
        <button class="btn-sec" id="btnAlbumOpenDir" type="button">Abrir pasta</button>
      </div>
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
        <span class="badge" id="albumSelCount">0 selecionado(s)</span>
        <button class="btn" id="btnAlbumSendPlate" type="button" style="width:auto;padding:6px 12px;">Enviar para a mesa</button>
        <button class="btn-sec" id="btnAlbumDelete" type="button" style="border-color:#ef4444;color:#fca5a5;">Deletar selecionados</button>
      </div>
    </div>
    <div id="albumFolderInfo" class="obj-meta"></div>
    <div id="albumStatus" class="status" style="margin-top:0;"></div>
    <div id="albumGrid" class="album-grid"><div class="obj-meta">Clique em <b>Atualizar álbum</b> para listar seus STLs gerados.</div></div>
  </div>

  <!-- ABA 4: Hook de Fatiamento -->
  <div id="tab-slice" class="card single-panel" style="display:none;">
    <div class="card-title"><span>Arredondamento automático no fatiamento (orca.slicing)</span></div>
    <p class="obj-meta" style="margin-bottom:12px;">Ativa o hook experimental no pipeline de fatiamento (<code>posSlice</code> / <code>posPerimeters</code>) para armazenar suas preferências de arredondamento vertical automático. Quando desativado, o fatiamento segue 100% padrão.</p>
    <div class="field" style="display:flex;align-items:center;gap:8px;">
      <input id="sliceEnabled" type="checkbox" style="width:auto;" />
      <label for="sliceEnabled" style="margin:0;color:var(--text);font-size:12.5px;">Ativar hook de fatiamento automático</label>
    </div>
    <div class="field"><label for="sliceRadius">Raio alvo para cantos verticais (mm)</label><input id="sliceRadius" type="number" min="0.2" max="15" step="0.2" value="2.0" /></div>
    <button class="btn" id="btnSavePrefs" type="button">Salvar preferências</button>
    <div id="sliceStatus" class="status"></div>
  </div>

<script>
  const $ = (id) => document.getElementById(id);
  const EDGE_LABELS = {
    v_pp: 'Vert. trás-dir', v_np: 'Vert. trás-esq', v_nn: 'Vert. frente-esq', v_pn: 'Vert. frente-dir',
    t_py: 'Topo trás', t_ny: 'Topo frente', t_px: 'Topo dir.', t_nx: 'Topo esq.',
    b_py: 'Base trás', b_ny: 'Base frente', b_px: 'Base dir.', b_nx: 'Base esq.',
    top: 'Borda sup.', bottom: 'Borda inf.',
    top_outer: 'Sup. ext.', top_inner: 'Sup. int.', bottom_outer: 'Inf. ext.', bottom_inner: 'Inf. int.',
  };

  let pickMode = 'edge';
  let editStyle = 'fillet';
  let selectedEdges = new Set();
  let edgeConfig = {};
  let hoveredEdge = null;
  let lastGeneratedPath = '';
  let previewTris = [];
  let showAllPrimLines = false;
  let selectedFace = null; // { id, edges, pts, normal }
  let arrowDrag = false, arrowHandle = null, arrowStartX = 0, arrowStartY = 0, arrowStartR = 3.0;
  let camYaw = -0.68, camPitch = 0.52, camZoom = 1.15;
  let camPanX = 0, camPanY = 0, panning = false;
  let dragging = false, dragMoved = false, lastX = 0, lastY = 0;
  let projectedEdges = [];
  let previewTimer = null;

  function post(payload) { if (window.orca && typeof window.orca.postMessage === 'function') window.orca.postMessage(payload); }

  function getDims() {
    const p = $('primitiveSelect').value;
    const w = Math.max(1, parseFloat($('widthInput').value) || 25);
    const isBoxy = (p === 'box' || p === 'pyramid');
    const d = isBoxy ? Math.max(1, parseFloat($('depthInput').value) || 25) : w;
    const h = Math.max(1, parseFloat($('heightInput').value) || 20);
    return {
      p, w, d, h,
      topD: Math.max(0, parseFloat($('topDiamInput').value) || 0),
      innerD: Math.max(0.5, parseFloat($('innerDiamInput').value) || w * 0.55),
      sides: Math.max(3, Math.min(32, parseInt($('sidesInput').value, 10) || 6)),
      topScale: Math.max(0, Math.min(1, parseFloat($('topScaleInput').value) || 0)),
    };
  }

  function requestPreview() {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(() => {
      const dm = getDims();
      post({
        type: 'preview', primitive: dm.p, width: dm.w, depth: dm.d, height: dm.h,
        diameter_top: dm.topD, inner_diameter: dm.innerD, sides: dm.sides, top_scale: dm.topScale,
        segments: parseInt($('segmentsRange').value, 10) || 8, edge_config: edgeConfig,
      });
    }, 60);
  }

  function projectPoint(x, y, z, cx, cy, scale) {
    const { h } = getDims();
    const cyw = Math.cos(camYaw), syw = Math.sin(camYaw), cpt = Math.cos(camPitch), spt = Math.sin(camPitch);
    const rx = x * cyw - y * syw, ry = x * syw + y * cyw, rz = z - h * 0.5;
    const py = ry * cpt - rz * spt, pz = ry * spt + rz * cpt;
    const persp = 280 / (280 + py * 0.5);
    return [cx + rx * scale * persp, cy - pz * scale * persp, py];
  }

  function ringPts(r, z, n = 32) {
    const pts = [];
    for (let i = 0; i <= n; i++) { const a = (Math.PI * 2 * i) / n; pts.push([r * Math.cos(a), r * Math.sin(a), z]); }
    return pts;
  }

  function buildPickableEdges() {
    const { p, w, d, h, topD, innerD, sides, topScale } = getDims();
    const hx = w * 0.5, hy = d * 0.5;
    if (p === 'box') {
      return [
        { id: 'v_pp', pts: [[hx, hy, 0], [hx, hy, h]] }, { id: 'v_np', pts: [[-hx, hy, 0], [-hx, hy, h]] },
        { id: 'v_nn', pts: [[-hx, -hy, 0], [-hx, -hy, h]] }, { id: 'v_pn', pts: [[hx, -hy, 0], [hx, -hy, h]] },
        { id: 't_py', pts: [[-hx, hy, h], [hx, hy, h]] }, { id: 't_ny', pts: [[-hx, -hy, h], [hx, -hy, h]] },
        { id: 't_px', pts: [[hx, -hy, h], [hx, hy, h]] }, { id: 't_nx', pts: [[-hx, -hy, h], [-hx, hy, h]] },
        { id: 'b_py', pts: [[-hx, hy, 0], [hx, hy, 0]] }, { id: 'b_ny', pts: [[-hx, -hy, 0], [hx, -hy, 0]] },
        { id: 'b_px', pts: [[hx, -hy, 0], [hx, hy, 0]] }, { id: 'b_nx', pts: [[-hx, -hy, 0], [-hx, hy, 0]] },
      ];
    }
    if (p === 'tube') {
      const ro = w * 0.5, ri = Math.min(innerD * 0.5, ro * 0.95);
      return [
        { id: 'top_outer', pts: ringPts(ro, h) }, { id: 'top_inner', pts: ringPts(ri, h) },
        { id: 'bottom_outer', pts: ringPts(ro, 0) }, { id: 'bottom_inner', pts: ringPts(ri, 0) },
      ];
    }
    if (p === 'prism') return [{ id: 'bottom', pts: ringPts(w * 0.5, 0, sides) }, { id: 'top', pts: ringPts(w * 0.5, h, sides) }];
    if (p === 'pyramid') {
      const list = [{ id: 'bottom', pts: [[-hx,-hy,0],[hx,-hy,0],[hx,hy,0],[-hx,hy,0],[-hx,-hy,0]] }];
      if (topScale > 0.05) { const tx = hx * topScale, ty = hy * topScale; list.push({ id: 'top', pts: [[-tx,-ty,h],[tx,-ty,h],[tx,ty,h],[-tx,ty,h],[-tx,-ty,h]] }); }
      return list;
    }
    const rb = w * 0.5, rt = (p === 'cone') ? topD * 0.5 : rb;
    const list = [{ id: 'bottom', pts: ringPts(rb, 0) }];
    if (rt > 0.2) list.push({ id: 'top', pts: ringPts(rt, h) });
    return list;
  }

  function boxFacesData() {
    const { w, d, h } = getDims();
    const hx = w * 0.5, hy = d * 0.5;
    return [
      { id: 'top', edges: ['t_py','t_ny','t_px','t_nx'], pts: [[-hx,-hy,h],[hx,-hy,h],[hx,hy,h],[-hx,hy,h]], normal: [0,0,1] },
      { id: 'bottom', edges: ['b_py','b_ny','b_px','b_nx'], pts: [[-hx,-hy,0],[-hx,hy,0],[hx,hy,0],[hx,-hy,0]], normal: [0,0,-1] },
      { id: 'right', edges: ['v_pp','v_pn','t_px','b_px'], pts: [[hx,-hy,0],[hx,hy,0],[hx,hy,h],[hx,-hy,h]], normal: [1,0,0] },
      { id: 'left', edges: ['v_np','v_nn','t_nx','b_nx'], pts: [[-hx,-hy,0],[-hx,-hy,h],[-hx,hy,h],[-hx,hy,0]], normal: [-1,0,0] },
      { id: 'back', edges: ['v_pp','v_np','t_py','b_py'], pts: [[-hx,hy,0],[-hx,hy,h],[hx,hy,h],[hx,hy,0]], normal: [0,1,0] },
      { id: 'front', edges: ['v_pn','v_nn','t_ny','b_ny'], pts: [[-hx,-hy,0],[hx,-hy,0],[hx,-hy,h],[-hx,-hy,h]], normal: [0,-1,0] },
    ];
  }

  function primitiveFacesData() {
    const { p, w, d, h, topD, sides, topScale } = getDims();
    if (p === 'box') return boxFacesData();
    const n = (p === 'prism') ? Math.max(3, Math.min(32, sides)) : (p === 'pyramid' ? 4 : 36);
    const faces = [];
    const ringPts = (rx, ry, z, count) => {
      const pts = [];
      for (let i = 0; i < count; i++) {
        const a = (i / count) * Math.PI * 2 + (p === 'pyramid' ? Math.PI / 4 : 0);
        pts.push([Math.cos(a) * rx, Math.sin(a) * ry, z]);
      }
      return pts;
    };
    const rbx = w * 0.5, rby = (p === 'pyramid' ? d * 0.5 : w * 0.5);
    const hasTop = (p === 'cone') ? topD > 0.2 : (p === 'pyramid' ? topScale > 0.05 : true);
    if (hasTop) {
      const rtx = (p === 'cone') ? topD * 0.5 : (p === 'pyramid' ? rbx * topScale : rbx);
      const rty = (p === 'cone') ? topD * 0.5 : (p === 'pyramid' ? rby * topScale : rby);
      const tEdges = (p === 'tube') ? ['top_outer', 'top_inner'] : ['top'];
      faces.push({ id: 'top', edges: tEdges, pts: ringPts(rtx, rty, h, n), normal: [0, 0, 1] });
    }
    const bEdges = (p === 'tube') ? ['bottom_outer', 'bottom_inner'] : ['bottom'];
    faces.push({ id: 'bottom', edges: bEdges, pts: ringPts(rbx, rby, 0, n), normal: [0, 0, -1] });
    return faces;
  }

  function faceEdgesFromClick(mx, my, cx, cy, scale) {
    const faces = primitiveFacesData();
    let best = null, bestDepth = Infinity;
    faces.forEach((f) => {
      const p2 = f.pts.map((pt) => projectPoint(pt[0], pt[1], pt[2], cx, cy, scale));
      let inside = false;
      for (let i = 0, j = p2.length - 1; i < p2.length; j = i++) {
        const xi = p2[i][0], yi = p2[i][1], xj = p2[j][0], yj = p2[j][1];
        if (((yi > my) !== (yj > my)) && (mx < (xj - xi) * (my - yi) / (yj - yi + 1e-9) + xi)) inside = !inside;
      }
      if (inside) {
        const avgD = p2.reduce((s, p) => s + p[2], 0) / p2.length;
        if (avgD < bestDepth) { bestDepth = avgD; best = f; }
      }
    });
    return best;
  }

  function drawScene() {
    const canvas = $('vp');
    const rect = canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    if (rect.width < 10 || rect.height < 10) return;
    if (canvas.width !== Math.round(rect.width * dpr) || canvas.height !== Math.round(rect.height * dpr)) {
      canvas.width = Math.round(rect.width * dpr);
      canvas.height = Math.round(rect.height * dpr);
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const W = rect.width, H = rect.height;
    ctx.fillStyle = '#141518'; ctx.fillRect(0, 0, W, H);
    if (primWorkspaceCleared) { projectedEdges = []; projectedFaces = []; faceArrowHit = null; return; }

    const { w, d, h } = getDims();
    const maxDim = Math.max(w, d, h, 10);
    const scale = (Math.min(W, H) * 0.52 * camZoom) / maxDim;
    const cx = W * 0.5 + camPanX, cy = H * 0.52 + camPanY;

    ctx.strokeStyle = 'rgba(255,255,255,0.06)'; ctx.lineWidth = 1;
    const gLim = maxDim * 0.9, gStep = maxDim * 0.3;
    for (let g = -gLim; g <= gLim + 0.01; g += gStep) {
      const a = projectPoint(g, -gLim, 0, cx, cy, scale), b = projectPoint(g, gLim, 0, cx, cy, scale);
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
      const c = projectPoint(-gLim, g, 0, cx, cy, scale), e = projectPoint(gLim, g, 0, cx, cy, scale);
      ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.lineTo(e[0], e[1]); ctx.stroke();
    }

    if (previewTris.length >= 9) {
      const lx = -0.45, ly = -0.65, lz = 0.72, lLen = Math.hypot(lx, ly, lz);
      const list = [];
      for (let i = 0; i < previewTris.length; i += 9) {
        const ax = previewTris[i], ay = previewTris[i+1], az = previewTris[i+2];
        const bx = previewTris[i+3], by = previewTris[i+4], bz = previewTris[i+5];
        const ex = previewTris[i+6], ey = previewTris[i+7], ez = previewTris[i+8];
        const ux = bx - ax, uy = by - ay, uz = bz - az, vx = ex - ax, vy = ey - ay, vz = ez - az;
        const nx = uy*vz - uz*vy, ny = uz*vx - ux*vz, nz = ux*vy - uy*vx;
        const nLen = Math.hypot(nx, ny, nz); if (nLen < 1e-8) continue;
        const pa = projectPoint(ax, ay, az, cx, cy, scale), pb = projectPoint(bx, by, bz, cx, cy, scale), pe = projectPoint(ex, ey, ez, cx, cy, scale);
        if ((pb[0]-pa[0])*(pe[1]-pa[1]) - (pb[1]-pa[1])*(pe[0]-pa[0]) >= 0) continue;
        list.push({ pa, pb, pe, dot: Math.max(0, (nx*lx + ny*ly + nz*lz)/(nLen*lLen)), depth: (pa[2]+pb[2]+pe[2])/3 });
      }
      list.sort((a, b) => b.depth - a.depth);
      for (let i = 0; i < list.length; i++) {
        const t = list[i], sh = 0.28 + 0.65 * t.dot;
        const r = Math.round(176*sh+12), g = Math.round(156*sh+14), b = Math.round(132*sh+16);
        ctx.fillStyle = `rgb(${r},${g},${b})`; ctx.strokeStyle = `rgba(${r},${g},${b},0.6)`; ctx.lineWidth = 0.5;
        ctx.beginPath(); ctx.moveTo(t.pa[0], t.pa[1]); ctx.lineTo(t.pb[0], t.pb[1]); ctx.lineTo(t.pe[0], t.pe[1]); ctx.closePath(); ctx.fill(); ctx.stroke();
      }
    }

    // Destaque azul + seta de arraste estilo Fusion 360 quando uma face está selecionada
    arrowHandle = null;
    if (selectedFace && pickMode === 'face') {
      const f = primitiveFacesData().find((item) => item.id === selectedFace.id);
      if (f) {
        const p2 = f.pts.map((pt) => projectPoint(pt[0], pt[1], pt[2], cx, cy, scale));
        ctx.save();
        ctx.fillStyle = 'rgba(45, 140, 255, 0.32)';
        ctx.strokeStyle = '#38bdf8';
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.moveTo(p2[0][0], p2[0][1]);
        for (let i = 1; i < p2.length; i++) ctx.lineTo(p2[i][0], p2[i][1]);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();

        // Centro da face e seta apontando PARA DENTRO (estilo Fusion 360)
        const fc3 = [0, 1, 2].map((k) => f.pts.reduce((s, pt) => s + pt[k], 0) / f.pts.length);
        const tipDist = Math.max(8, maxDim * 0.34);
        const ft3 = [fc3[0] + f.normal[0] * tipDist, fc3[1] + f.normal[1] * tipDist, fc3[2] + f.normal[2] * tipDist];
        const pc = projectPoint(fc3[0], fc3[1], fc3[2], cx, cy, scale);
        const pt = projectPoint(ft3[0], ft3[1], ft3[2], cx, cy, scale);
        // Vetor unitário apontando da ponta externa (pt) PARA A FACE (pc)
        const vx = pc[0] - pt[0], vy = pc[1] - pt[1], vLen = Math.hypot(vx, vy) || 1;
        const ux = vx / vLen, uy = vy / vLen;
        // Posição do puxador da seta ao longo do eixo tracejado (apontando para a face)
        const hx = pc[0] - vx * 0.58, hy = pc[1] - vy * 0.58;

        // Linha tracejada da base externa até o centro da face
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle = '#e0f2fe';
        ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(pt[0], pt[1]); ctx.lineTo(pc[0], pc[1]); ctx.stroke();
        ctx.setLineDash([]);

        // Cabeça da seta azul apontando no sentido da peça/face
        const head = 13;
        ctx.fillStyle = '#38bdf8';
        ctx.strokeStyle = '#f8fafc';
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(hx + ux * 6, hy + uy * 6);
        ctx.lineTo(hx - ux * head - uy * 7, hy - uy * head + ux * 7);
        ctx.lineTo(hx - ux * head + uy * 7, hy - uy * head - ux * 7);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();

        // Etiqueta flutuante com o valor atual do raio
        const rVal = parseFloat($('radiusNum').value) || 0;
        const label = `${rVal.toFixed(2)} mm`;
        const lx = hx + 16, ly = hy - 10;
        ctx.font = '600 11.5px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
        const tw = ctx.measureText(label).width;
        ctx.fillStyle = 'rgba(15, 23, 42, 0.92)';
        ctx.strokeStyle = '#38bdf8';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.roundRect ? ctx.roundRect(lx, ly - 12, tw + 14, 22, 5) : ctx.rect(lx, ly - 12, tw + 14, 22);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#f8fafc';
        ctx.fillText(label, lx + 7, ly + 3);
        ctx.restore();

        arrowHandle = { x: hx, y: hy, ux, uy };
      }
    }

    projectedEdges = [];
    buildPickableEdges().forEach((edge) => {
      const segs = [];
      const isHover = hoveredEdge === edge.id, isSel = selectedEdges.has(edge.id), rule = edgeConfig[edge.id];
      ctx.beginPath();
      for (let i = 0; i < edge.pts.length; i++) {
        const p2 = projectPoint(edge.pts[i][0], edge.pts[i][1], edge.pts[i][2], cx, cy, scale);
        if (i === 0) ctx.moveTo(p2[0], p2[1]);
        else {
          ctx.lineTo(p2[0], p2[1]);
          const pr = projectPoint(edge.pts[i-1][0], edge.pts[i-1][1], edge.pts[i-1][2], cx, cy, scale);
          segs.push([pr[0], pr[1], p2[0], p2[1]]);
        }
      }
      if (isHover) { ctx.strokeStyle = '#ffe066'; ctx.lineWidth = 4.5; }
      else if (isSel) { ctx.strokeStyle = '#00f5d4'; ctx.lineWidth = 3.2; }
      else if (rule && showAllPrimLines) { ctx.strokeStyle = rule.style === 'chamfer' ? 'rgba(245,158,11,0.75)' : 'rgba(0,174,155,0.65)'; ctx.lineWidth = 1.8; }
      else if (showAllPrimLines) { ctx.strokeStyle = 'rgba(255,255,255,0.18)'; ctx.lineWidth = 1.0; }
      else { ctx.strokeStyle = 'rgba(0,0,0,0)'; ctx.lineWidth = 0; }
      ctx.lineCap = 'round';
      if (isHover || isSel || showAllPrimLines) ctx.stroke();
      projectedEdges.push({ id: edge.id, segs });
    });
  }

  function distToSeg(px, py, x1, y1, x2, y2) {
    const dx = x2 - x1, dy = y2 - y1, l2 = dx*dx + dy*dy;
    if (l2 < 1e-4) return Math.hypot(px - x1, py - y1);
    const t = Math.max(0, Math.min(1, ((px - x1)*dx + (py - y1)*dy) / l2));
    return Math.hypot(px - (x1 + t*dx), py - (y1 + t*dy));
  }

  function pickEdgeAt(mx, my) {
    let bestId = null, bestDist = 11;
    for (const e of projectedEdges) for (const s of e.segs) {
      const d = distToSeg(mx, my, s[0], s[1], s[2], s[3]);
      if (d < bestDist) { bestDist = d; bestId = e.id; }
    }
    return bestId;
  }

  function renderRules() {
    $('selCount').textContent = `${selectedEdges.size} sel.`;
    const wrap = $('rulesList'), keys = Object.keys(edgeConfig);
    if (!keys.length) { wrap.innerHTML = '<div class="obj-meta">Nenhuma regra ativa.</div>'; return; }
    wrap.innerHTML = '';
    keys.forEach((eid) => {
      const rule = edgeConfig[eid], div = document.createElement('div');
      div.className = 'rule-pill' + (rule.style === 'chamfer' ? ' chamfer' : '');
      div.innerHTML = `<span><b>${EDGE_LABELS[eid] || eid}</b> · ${rule.style === 'chamfer' ? 'Chanfro' : 'Fillet'} ${rule.radius} mm</span><button class="rule-del" title="Remover">×</button>`;
      div.querySelector('.rule-del').onclick = () => { delete edgeConfig[eid]; renderRules(); drawScene(); requestPreview(); };
      wrap.appendChild(div);
    });
  }

  function applySelectionPreset(preset) {
    const { p, topD, topScale } = getDims();
    selectedFace = null;
    if (preset === 'clear') selectedEdges.clear();
    else if (p === 'box') {
      const map = {
        all: ['v_pp','v_np','v_nn','v_pn','t_py','t_ny','t_px','t_nx','b_py','b_ny','b_px','b_nx'],
        top: ['t_py','t_ny','t_px','t_nx'], bottom: ['b_py','b_ny','b_px','b_nx'], vertical: ['v_pp','v_np','v_nn','v_pn'],
      };
      selectedEdges = new Set(map[preset] || []);
    } else if (p === 'tube') {
      const map = { all: ['top_outer','top_inner','bottom_outer','bottom_inner'], top: ['top_outer','top_inner'], bottom: ['bottom_outer','bottom_inner'], vertical: [] };
      selectedEdges = new Set(map[preset] || []);
    } else {
      const hasTop = (p === 'cone') ? topD > 0.2 : (p === 'pyramid' ? topScale > 0.05 : true);
      if (preset === 'all') selectedEdges = new Set(hasTop ? ['top','bottom'] : ['bottom']);
      else if (preset === 'top') selectedEdges = new Set(hasTop ? ['top'] : []);
      else if (preset === 'bottom') selectedEdges = new Set(['bottom']);
      else selectedEdges = new Set();
    }
    renderRules(); drawScene();
  }

  function applyQuickPreset(name) {
    applySelectionPreset(name === 'top25' ? 'top' : 'all');
    const style = (name === 'chamf15') ? 'chamfer' : 'fillet';
    const radius = name === 'soft2' ? 2.0 : (name === 'chamf15' ? 1.5 : (name === 'all3' ? 3.0 : 2.5));
    edgeConfig = {};
    selectedEdges.forEach((eid) => { edgeConfig[eid] = { style, radius }; });
    renderRules(); drawScene(); requestPreview();
  }

  function updatePrimitiveFields() {
    const p = $('primitiveSelect').value;
    const isBoxy = (p === 'box' || p === 'pyramid');
    $('widthLabel').textContent = isBoxy ? 'X (mm)' : 'Ø base (mm)';
    $('depthWrap').style.display = isBoxy ? 'block' : 'none';
    $('coneTopWrap').style.display = (p === 'cone') ? 'block' : 'none';
    $('tubeInnerWrap').style.display = (p === 'tube') ? 'block' : 'none';
    $('prismSidesWrap').style.display = (p === 'prism') ? 'block' : 'none';
    $('pyrScaleWrap').style.display = (p === 'pyramid') ? 'block' : 'none';
    const valid = p === 'box'
      ? new Set(['v_pp','v_np','v_nn','v_pn','t_py','t_ny','t_px','t_nx','b_py','b_ny','b_px','b_nx'])
      : (p === 'tube' ? new Set(['top_outer','top_inner','bottom_outer','bottom_inner']) : new Set(['top','bottom']));
    Object.keys(edgeConfig).forEach((k) => { if (!valid.has(k)) delete edgeConfig[k]; });
    selectedEdges.forEach((k) => { if (!valid.has(k)) selectedEdges.delete(k); });
    selectedFace = null;
    renderRules(); drawScene(); requestPreview();
  }

  function showStatus(id, ok, html) { const box = $(id); box.className = 'status ' + (ok ? 'ok' : 'err'); box.innerHTML = html; }

  function copyTextToClipboard(text, btn) {
    const done = () => {
      if (!btn) return;
      const old = btn.textContent;
      btn.textContent = 'Copiado!';
      setTimeout(() => { btn.textContent = old; }, 1600);
    };
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      navigator.clipboard.writeText(text).then(done).catch(() => fallbackCopy(text, done));
    } else {
      fallbackCopy(text, done);
    }
  }

  function fallbackCopy(text, onDone) {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(ta);
    if (onDone) onDone();
  }

  function attachCopyBtn(containerId, pathText) {
    const box = $(containerId);
    if (!box) return;
    const btn = box.querySelector('[data-copy-path]');
    if (btn) btn.onclick = () => copyTextToClipboard(pathText, btn);
    const sendBtn = box.querySelector('[data-send-plate]');
    if (sendBtn) sendBtn.onclick = () => post({ type: 'send_to_plate', paths: [pathText] });
  }

  let activeWorkMode = 'prim';
  function switchTab(tabName) {
    if (tabName === 'prim' || tabName === 'stl') activeWorkMode = tabName;
    const visualTop = (tabName === 'stl') ? 'prim' : tabName;
    document.querySelectorAll('.tab-btn').forEach((b) => b.classList.toggle('active', b.dataset.tab === visualTop));
    ['prim','stl','album','slice'].forEach((t) => {
      const el = $('tab-' + t);
      if (!el) return;
      el.style.display = (tabName === t) ? (t === 'prim' || t === 'stl' ? 'grid' : 'flex') : 'none';
    });
    if (tabName === 'prim') drawScene();
    if (tabName === 'stl') drawReadyScene();
    if (tabName === 'album') post({ type: 'list_album', output_dir: $('outputDirInput').value.trim() });
  }

  // Tabs
  document.querySelectorAll('.tab-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (btn.dataset.tab === 'prim') switchTab(activeWorkMode);
      else switchTab(btn.dataset.tab);
    });
  });
  const btnStlPrim = $('btnInspectStlPrim');
  if (btnStlPrim) {
    btnStlPrim.onclick = () => {
      const p = ($('stlPathInputPrim').value || '').trim();
      if (!p) { $('stlFilePicker').value = ''; $('stlFilePicker').click(); return; }
      $('stlPathInput').value = p;
      readySource = 'file';
      switchTab('stl');
      post({ type: 'load_ready_mesh', source: 'file', stl_path: p, angle_deg: parseFloat($('stlAngleInput').value) || 35 });
    };
  }
  const stlPicker = $('stlFilePicker');
  if (stlPicker) {
    stlPicker.onchange = () => {
      const file = stlPicker.files && stlPicker.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        readySource = 'file';
        switchTab('stl');
        showStatus('stlStatus', true, `Carregando <b>${file.name}</b>...`);
        post({
          type: 'upload_stl_and_load',
          filename: file.name,
          data_b64: String(reader.result || ''),
          angle_deg: parseFloat($('stlAngleInput').value) || 35,
        });
      };
      reader.readAsDataURL(file);
    };
  }

  // Viewport events
  const canvas = $('vp');
  canvas.addEventListener('mousedown', (e) => {
    const rect = canvas.getBoundingClientRect(), mx = e.clientX - rect.left, my = e.clientY - rect.top;
    if (e.button === 1) { e.preventDefault(); panning = true; dragMoved = false; lastX = e.clientX; lastY = e.clientY; canvas.style.cursor = 'move'; return; }
    if (e.button === 0 && arrowHandle && Math.hypot(mx - arrowHandle.x, my - arrowHandle.y) <= 22) {
      e.preventDefault();
      arrowDrag = true;
      dragMoved = false;
      arrowStartX = e.clientX;
      arrowStartY = e.clientY;
      arrowStartR = parseFloat($('radiusNum').value) || 0;
      canvas.style.cursor = 'ns-resize';
      return;
    }
    dragging = true; dragMoved = false; lastX = e.clientX; lastY = e.clientY; canvas.classList.add('dragging');
  });
  window.addEventListener('mouseup', () => {
    if (arrowDrag && selectedFace) {
      const r = Math.max(0.1, parseFloat($('radiusNum').value) || 0.1);
      pushPrimUndo();
      selectedFace.edges.forEach((eid) => {
        if (editStyle === 'none') delete edgeConfig[eid];
        else edgeConfig[eid] = { style: editStyle, radius: r };
      });
      renderRules(); drawScene(); requestPreview();
    }
    arrowDrag = false;
    dragging = false; panning = false; canvas.classList.remove('dragging'); canvas.style.cursor = '';
  });
  window.addEventListener('mousemove', (e) => {
    const rect = canvas.getBoundingClientRect(), mx = e.clientX - rect.left, my = e.clientY - rect.top;
    if (arrowDrag && arrowHandle) {
      dragMoved = true;
      const dx = e.clientX - arrowStartX, dy = e.clientY - arrowStartY;
      const proj = dx * arrowHandle.ux + dy * arrowHandle.uy;
      const nextR = Math.max(0.2, Math.min(25, Math.round((arrowStartR + proj * 0.08) * 10) / 10));
      $('radiusNum').value = nextR;
      $('radiusRange').value = Math.min(15, nextR);
      if (selectedFace) {
        selectedFace.edges.forEach((eid) => { edgeConfig[eid] = { style: editStyle === 'none' ? 'fillet' : editStyle, radius: nextR }; });
      }
      drawScene();
      requestPreview();
      return;
    }
    if (panning) {
      const dx = e.clientX - lastX, dy = e.clientY - lastY;
      if (Math.hypot(dx, dy) > 2) dragMoved = true;
      camPanX += dx; camPanY += dy; lastX = e.clientX; lastY = e.clientY; drawScene(); return;
    }
    if (dragging) {
      const dx = e.clientX - lastX, dy = e.clientY - lastY;
      if (Math.hypot(dx, dy) > 2) dragMoved = true;
      camYaw += dx * 0.01; camPitch = Math.max(-1.45, Math.min(1.45, camPitch + dy * 0.01));
      lastX = e.clientX; lastY = e.clientY; drawScene();
    } else if (pickMode === 'edge' && mx >= 0 && my >= 0 && mx <= rect.width && my <= rect.height) {
      const hit = pickEdgeAt(mx, my);
      if (hit !== hoveredEdge) {
        hoveredEdge = hit; canvas.classList.toggle('hover-edge', !!hit);
        $('hoverLabel').textContent = hit ? `Aresta: ${EDGE_LABELS[hit] || hit}` : 'Arraste para girar · Scroll zoom · Clique na aresta (ou modo Face)';
        drawScene();
      }
    }
  });
  canvas.addEventListener('click', (e) => {
    if (dragMoved) return;
    const rect = canvas.getBoundingClientRect(), mx = e.clientX - rect.left, my = e.clientY - rect.top;
    if (pickMode === 'face') {
      const maxDim = Math.max(getDims().w, getDims().d, getDims().h, 10);
      const scale = (Math.min(rect.width, rect.height) * 0.52 * camZoom) / maxDim;
      const f = faceEdgesFromClick(mx, my, rect.width * 0.5 + camPanX, rect.height * 0.52 + camPanY, scale);
      if (f) {
        selectedFace = f;
        selectedEdges = new Set(f.edges);
        renderRules(); drawScene();
        return;
      }
    }
    selectedFace = null;
    const hit = pickEdgeAt(mx, my);
    if (!hit) return;
    if (e.shiftKey) {
      if (selectedEdges.has(hit)) selectedEdges.delete(hit); else selectedEdges.add(hit);
    } else {
      selectedEdges = new Set([hit]);
    }
    renderRules(); drawScene();
  });
  canvas.addEventListener('wheel', (e) => { e.preventDefault(); camZoom = Math.max(0.45, Math.min(2.8, camZoom * (e.deltaY > 0 ? 0.92 : 1.08))); drawScene(); }, { passive: false });
  canvas.addEventListener('dblclick', () => { camYaw = -0.68; camPitch = 0.52; camZoom = 1.15; camPanX = 0; camPanY = 0; drawScene(); });
  window.addEventListener('resize', drawScene);

  $('pickEdgeMode').onclick = () => { pickMode = 'edge'; $('pickEdgeMode').classList.add('active'); $('pickFaceMode').classList.remove('active'); };
  $('pickFaceMode').onclick = () => { pickMode = 'face'; $('pickFaceMode').classList.add('active'); $('pickEdgeMode').classList.remove('active'); };
  document.querySelectorAll('[data-sel]').forEach((b) => b.onclick = () => applySelectionPreset(b.dataset.sel));
  document.querySelectorAll('[data-preset]').forEach((b) => b.onclick = () => applyQuickPreset(b.dataset.preset));
  $('btnResetCam').onclick = () => { camYaw = -0.68; camPitch = 0.52; camZoom = 1.15; camPanX = 0; camPanY = 0; drawScene(); };
  document.querySelectorAll('[data-style]').forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll('[data-style]').forEach((b) => b.classList.remove('active-fillet','active-chamfer','active-none'));
      editStyle = btn.dataset.style;
      btn.classList.add(editStyle === 'fillet' ? 'active-fillet' : (editStyle === 'chamfer' ? 'active-chamfer' : 'active-none'));
      $('radiusWrap').style.display = (editStyle === 'none') ? 'none' : 'grid';
    };
  });
  $('radiusRange').oninput = () => { $('radiusNum').value = $('radiusRange').value; };
  $('radiusNum').oninput = () => { $('radiusRange').value = $('radiusNum').value; };
  $('segmentsRange').oninput = () => { $('segmentsVal').textContent = $('segmentsRange').value; requestPreview(); };
  ['widthInput','depthInput','heightInput','topDiamInput','innerDiamInput','sidesInput','topScaleInput'].forEach((id) => $(id).oninput = () => { drawScene(); requestPreview(); });
  $('primitiveSelect').onchange = updatePrimitiveFields;

  $('btnApplyRule').onclick = () => {
    if (!selectedEdges.size) return showStatus('statusBox', false, 'Selecione pelo menos uma aresta ou face no 3D.');
    pushPrimUndo();
    const r = Math.max(0.1, parseFloat($('radiusNum').value) || 3);
    selectedEdges.forEach((eid) => { if (editStyle === 'none') delete edgeConfig[eid]; else edgeConfig[eid] = { style: editStyle, radius: r }; });
    selectedFace = null;
    selectedEdges.clear();
    renderRules(); drawScene(); requestPreview();
  };
  $('btnClearRules').onclick = () => { pushPrimUndo(); edgeConfig = {}; selectedFace = null; selectedEdges.clear(); renderRules(); drawScene(); requestPreview(); };
  $('btnClearAllMods').onclick = () => {
    if (!Object.keys(edgeConfig).length && !selectedEdges.size && !selectedFace) return;
    if (!confirm('Atenção: todas as modificações feitas serão apagadas e o item voltará ao estado original. Deseja continuar?')) return;
    pushPrimUndo();
    edgeConfig = {};
    selectedFace = null;
    selectedEdges.clear();
    renderRules();
    drawScene();
    requestPreview();
    showStatus('statusBox', true, 'Modificações removidas. Item restaurado ao estado original.');
  };
  $('btnClearPrimWorkspace').onclick = () => {
    primWorkspaceCleared = true;
    previewTris = [];
    edgeConfig = {};
    selectedFace = null;
    selectedEdges.clear();
    projectedEdges = [];
    projectedFaces = [];
    faceArrowHit = null;
    document.querySelectorAll('.obj-item').forEach((n) => n.classList.remove('active'));
    $('meshStats').textContent = '0 triângulos';
    renderRules();
    drawScene();
    showStatus('statusBox', true, 'Área de trabalho limpa.');
  };
  $('btnMinVertToolbar').onclick = () => {
    const tb = $('primVertToolbar');
    const isMin = tb.classList.toggle('minimized');
    $('minVertIcon').textContent = isMin ? '»' : '«';
  };
  $('btnHideLeftPanel').onclick = () => { $('tab-prim').classList.add('hide-left'); drawScene(); };
  $('btnShowLeftPanel').onclick = () => { $('tab-prim').classList.remove('hide-left'); drawScene(); };
  $('btnHideRightPanel').onclick = () => { $('tab-prim').classList.add('hide-right'); drawScene(); };
  $('btnShowRightPanel').onclick = () => { $('tab-prim').classList.remove('hide-right'); drawScene(); };
  $('btnClearPieceFields').onclick = () => {
    $('widthInput').value = '';
    $('depthInput').value = '';
    $('heightInput').value = '';
    $('topDiamInput').value = '';
    $('innerDiamInput').value = '';
    $('sidesInput').value = '';
    $('topScaleInput').value = '';
  };
  $('btnUndoPrim').onclick = undoPrim;
  $('btnTogglePrimLines').onclick = () => {
    showAllPrimLines = !showAllPrimLines;
    $('primLinesLbl').textContent = showAllPrimLines ? 'Linhas: Sempre' : 'Linhas: Hover';
    $('btnTogglePrimLines').classList.toggle('active', showAllPrimLines);
    drawScene();
  };
  $('btnUndoReady').onclick = undoReady;
  $('btnMinReadyVertToolbar').onclick = () => {
    const tb = $('readyVertToolbar');
    const isMin = tb.classList.toggle('minimized');
    $('minReadyVertIcon').textContent = isMin ? '»' : '«';
  };
  $('btnHideReadyLeftPanel').onclick = () => { $('tab-stl').classList.add('hide-left'); drawReadyScene(); };
  $('btnShowReadyLeftPanel').onclick = () => { $('tab-stl').classList.remove('hide-left'); drawReadyScene(); };
  $('btnHideReadyRightPanel').onclick = () => { $('tab-stl').classList.add('hide-right'); drawReadyScene(); };
  $('btnShowReadyRightPanel').onclick = () => { $('tab-stl').classList.remove('hide-right'); drawReadyScene(); };
  $('btnClearReadyAllMods').onclick = () => {
    if (!readyOps.length && !readySel.size && !readyFaceTris.length) return;
    if (!confirm('Atenção: todas as modificações feitas serão apagadas e o item voltará ao estado original. Deseja continuar?')) return;
    readyOps = [];
    readySel.clear();
    readyTrims = {};
    readyFaceTris = [];
    if (currentReadyKey) delete readyPieceStates[currentReadyKey];
    renderReadyOps(true);
    refreshFilteredPlateLists();
    recomputeReadyPreview();
    drawReadyScene();
  };
  $('btnClearReadyWorkspace').onclick = () => {
    saveCurrentReadyState(true);
    currentReadyKey = null;
    readyTris = [];
    readyBaseTris = [];
    readyEdges = [];
    readySel.clear();
    readyOps = [];
    readyTrims = {};
    readyActiveEdgeId = null;
    readyFaceTris = [];
    readyProjTris = [];
    readyTrimHandles = [];
    readyProjEdges = [];
    rTrimDrag = null;
    rHoverHandle = null;
    readyHover = null;
    document.querySelectorAll('.obj-item').forEach((n) => n.classList.remove('active'));
    $('readyMeshStats').textContent = '0 arestas';
    $('readySelCount').textContent = '0 sel.';
    $('stlInfo').innerHTML = '';
    const sb = $('stlStatus'); if (sb) { sb.style.display = 'none'; sb.innerHTML = ''; }
    syncTrimInputsToActiveEdge();
    renderReadyOps(true);
    refreshFilteredPlateLists();
    drawReadyScene();
  };
  $('btnToggleHidden').onclick = () => {
    showHiddenEdges = !showHiddenEdges;
    $('hiddenLinesLbl').textContent = showHiddenEdges ? 'Atrás: Sim' : 'Atrás: Não';
    $('btnToggleHidden').classList.toggle('active', showHiddenEdges);
    drawReadyScene();
  };
  window.addEventListener('keydown', (e) => {
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
      e.preventDefault();
      if ($('tab-stl').style.display !== 'none') undoReady();
      else undoPrim();
    }
  });
  $('btnRefresh').onclick = () => post({ type: 'refresh_objects' });
  $('btnOpenFolder').onclick = () => post({ type: 'open_folder', path: lastGeneratedPath || $('outputDirInput').value });
  $('btnGenerate').onclick = () => {
    const dm = getDims();
    post({
      type: 'generate', name: $('nameInput').value || dm.p, primitive: dm.p, width: dm.w, depth: dm.d, height: dm.h,
      diameter_top: dm.topD, inner_diameter: dm.innerD, sides: dm.sides, top_scale: dm.topScale,
      segments: parseInt($('segmentsRange').value, 10) || 8, edge_config: edgeConfig, output_dir: $('outputDirInput').value.trim(),
    });
  };

  // Estado da aba Peças Prontas (3D)
  let readyTris = [], readyEdges = [], readySel = new Set(), readyHover = null;
  let readyPickMode = 'edge', readyStyle = 'fillet', readySource = 'file', readyPlateIdx = 0;
  let rYaw = -0.68, rPitch = 0.52, rZoom = 1.15, rPanX = 0, rPanY = 0, rPan = false, rDrag = false, rMoved = false, rLX = 0, rLY = 0;
  let readyProjEdges = [];
  let showHiddenEdges = false;
  let primUndoStack = [];
  let readyOps = [];
  let readyBaseTris = [];
  let readyTrims = {};
  let readyActiveEdgeId = null;
  let readyTrimHandles = [];
  let rTrimDrag = null;
  let rHoverHandle = null;
  let readyFaceTris = [];
  let readyProjTris = [];
  let primWorkspaceCleared = false;
  let readyPieceStates = {};
  let currentReadyKey = null;

  function getReadyPieceKey(source, plateIdx, stlPath) {
    if (source === 'plate') return `plate:${plateIdx}`;
    const p = String(stlPath || '').trim();
    return p ? `file:${p}` : null;
  }

  function cloneReadyOps(ops) {
    return (ops || []).map((op) => ({
      ...op,
      selected_ids: (op.selected_ids || []).slice(),
      edge_trims: op.edge_trims ? JSON.parse(JSON.stringify(op.edge_trims)) : undefined,
    }));
  }

  function saveCurrentReadyState(skipRefresh) {
    if (!currentReadyKey) return;
    if (!readyOps.length && !Object.keys(readyTrims).length) {
      delete readyPieceStates[currentReadyKey];
    } else {
      readyPieceStates[currentReadyKey] = {
        ops: cloneReadyOps(readyOps),
        trims: JSON.parse(JSON.stringify(readyTrims)),
        sel: Array.from(readySel),
        activeEdgeId: readyActiveEdgeId,
      };
    }
    if (!skipRefresh && typeof refreshFilteredPlateLists === 'function') {
      refreshFilteredPlateLists();
    }
  }

  function getEdgeTrim(eid) {
    return readyTrims[eid] || { start: 0, end: 0 };
  }

  function syncTrimInputsToActiveEdge() {
    if (!readyActiveEdgeId || !readySel.has(readyActiveEdgeId)) {
      readyActiveEdgeId = readySel.size ? Array.from(readySel)[readySel.size - 1] : null;
    }
    const tr = readyActiveEdgeId ? getEdgeTrim(readyActiveEdgeId) : { start: 0, end: 0 };
    $('stlTrimStart').value = tr.start || 0;
    $('stlTrimEnd').value = tr.end || 0;
  }

  function storeTrimFromInputs() {
    if (!readyActiveEdgeId) return;
    const s = Math.max(0, parseFloat($('stlTrimStart').value) || 0);
    const e = Math.max(0, parseFloat($('stlTrimEnd').value) || 0);
    if (s > 0 || e > 0) readyTrims[readyActiveEdgeId] = { start: s, end: e };
    else delete readyTrims[readyActiveEdgeId];
  }

  function renderReadyOps(skipSave) {
    if (!skipSave) saveCurrentReadyState(false);
    const wrap = $('readyOpsList');
    if (!wrap) return;
    if (!readyOps.length) {
      wrap.innerHTML = '<div class="obj-meta">Nenhum corte aplicado ainda.</div>';
      return;
    }
    wrap.innerHTML = '';
    readyOps.forEach((op, idx) => {
      const div = document.createElement('div');
      div.className = 'rule-pill' + (op.style === 'chamfer' ? ' chamfer' : '');
      const stTxt = op.style === 'chamfer' ? 'Chanfro' : 'Fillet';
      const trimTxt = (op.trim_start > 0 || op.trim_end > 0) ? ` · rec ${op.trim_start}/${op.trim_end}` : '';
      div.innerHTML = `<span><b>#${idx + 1}</b> ${stTxt} ${op.distance}mm (${op.selected_ids.length} ar.${trimTxt})</span><button class="rule-del" title="Remover este corte">×</button>`;
      div.querySelector('.rule-del').onclick = () => {
        readyOps.splice(idx, 1);
        renderReadyOps();
        recomputeReadyPreview();
      };
      wrap.appendChild(div);
    });
  }

  function recomputeReadyPreview() {
    if (!readyOps.length) {
      readyTris = readyBaseTris.slice();
      drawReadyScene();
      showStatus('stlStatus', true, 'Peça restaurada para o original (sem cortes aplicados).');
      return;
    }
    showStatus('stlStatus', true, `Recalculando ${readyOps.length} corte(s) acumulado(s)...`);
    post({
      type: 'preview_ready_mesh', source: readySource, index: readyPlateIdx, stl_path: $('stlPathInput').value,
      angle_deg: parseFloat($('stlAngleInput').value) || 35, ops: readyOps,
    });
  }

  function pushPrimUndo() {
    primUndoStack.push({ edgeConfig: JSON.parse(JSON.stringify(edgeConfig)), selectedEdges: Array.from(selectedEdges) });
    if (primUndoStack.length > 30) primUndoStack.shift();
  }
  function undoPrim() {
    if (!primUndoStack.length) return;
    const prev = primUndoStack.pop();
    edgeConfig = prev.edgeConfig;
    selectedEdges = new Set(prev.selectedEdges);
    renderRules(); drawScene(); requestPreview();
  }
  function undoReady() {
    if (!readyOps.length) return;
    readyOps.pop();
    readySel.clear();
    renderReadyOps();
    recomputeReadyPreview();
  }

  function isNormalFacingCamera(n) {
    if (!n || n.length < 3) return true;
    const cyw=Math.cos(rYaw), syw=Math.sin(rYaw), cpt=Math.cos(rPitch), spt=Math.sin(rPitch);
    const rx = n[0]*cyw - n[1]*syw;
    const ry = n[0]*syw + n[1]*cyw;
    const py = ry*cpt - n[2]*spt;
    // Em projReady, menor py está mais perto da câmera
    return py <= 0.08;
  }

  function readyBounds(tris) {
    if (!tris.length) return { cx: 0, cy: 0, cz: 0, zMin: 0, zMax: 0, maxDim: 30 };
    let mnX=Infinity,mxX=-Infinity,mnY=Infinity,mxY=-Infinity,mnZ=Infinity,mxZ=-Infinity;
    for (let i = 0; i < tris.length; i += 3) {
      const x=tris[i], y=tris[i+1], z=tris[i+2];
      if (x<mnX) mnX=x; if (x>mxX) mxX=x; if (y<mnY) mnY=y; if (y>mxY) mxY=y; if (z<mnZ) mnZ=z; if (z>mxZ) mxZ=z;
    }
    return { cx:(mnX+mxX)*0.5, cy:(mnY+mxY)*0.5, cz:(mnZ+mxZ)*0.5, zMin:mnZ, zMax:mxZ, maxDim:Math.max(mxX-mnX, mxY-mnY, mxZ-mnZ, 10) };
  }

  function projReady(x, y, z, b, cx, cy, sc) {
    const cyw=Math.cos(rYaw), syw=Math.sin(rYaw), cpt=Math.cos(rPitch), spt=Math.sin(rPitch);
    const lx=x-b.cx, ly=y-b.cy, lz=z-b.cz;
    const rx=lx*cyw-ly*syw, ry=lx*syw+ly*cyw;
    const py=ry*cpt-lz*spt, pz=ry*spt+lz*cpt;
    const persp=280/(280+py*0.5);
    return [cx+rx*sc*persp, cy-pz*sc*persp, py];
  }

  function drawReadyScene() {
    const canvas = $('vpReady'), rect = canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    if (rect.width < 10 || rect.height < 10) return;
    if (canvas.width !== Math.round(rect.width*dpr) || canvas.height !== Math.round(rect.height*dpr)) {
      canvas.width = Math.round(rect.width*dpr); canvas.height = Math.round(rect.height*dpr);
    }
    const ctx = canvas.getContext('2d'); ctx.setTransform(dpr,0,0,dpr,0,0);
    const W=rect.width, H=rect.height; ctx.fillStyle='#141518'; ctx.fillRect(0,0,W,H);
    const b = readyBounds(readyTris), sc = (Math.min(W,H)*0.52*rZoom)/b.maxDim, cx=W*0.5+rPanX, cy=H*0.52+rPanY;

    readyProjTris = [];
    if (readyTris.length >= 9) {
      const lx=-0.45, ly=-0.65, lz=0.72, lLen=Math.hypot(lx,ly,lz), list=[];
      for (let i=0;i<readyTris.length;i+=9) {
        const ax=readyTris[i],ay=readyTris[i+1],az=readyTris[i+2],bx=readyTris[i+3],by=readyTris[i+4],bz=readyTris[i+5],ex=readyTris[i+6],ey=readyTris[i+7],ez=readyTris[i+8];
        const ux=bx-ax,uy=by-ay,uz=bz-az,vx=ex-ax,vy=ey-ay,vz=ez-az;
        const nx=uy*vz-uz*vy,ny=uz*vx-ux*vz,nz=ux*vy-uy*vx,nLen=Math.hypot(nx,ny,nz); if (nLen<1e-8) continue;
        const pa=projReady(ax,ay,az,b,cx,cy,sc),pb=projReady(bx,by,bz,b,cx,cy,sc),pe=projReady(ex,ey,ez,b,cx,cy,sc);
        if ((pb[0]-pa[0])*(pe[1]-pa[1])-(pb[1]-pa[1])*(pe[0]-pa[0]) >= 0) continue;
        const depth=(pa[2]+pb[2]+pe[2])/3;
        list.push({pa,pb,pe,dot:Math.max(0,(nx*lx+ny*ly+nz*lz)/(nLen*lLen)),depth});
        readyProjTris.push({ idx: i, pa, pb, pe, depth });
      }
      list.sort((a,c)=>c.depth-a.depth);
      for (let i=0;i<list.length;i++) {
        const t=list[i], sh=0.38+0.54*t.dot;
        const r=Math.round(145*sh+18), g=Math.round(165*sh+20), bl=Math.round(182*sh+22);
        ctx.fillStyle=`rgb(${r},${g},${bl})`; ctx.strokeStyle=`rgb(${r},${g},${bl})`; ctx.lineWidth=0.65;
        ctx.beginPath(); ctx.moveTo(t.pa[0],t.pa[1]); ctx.lineTo(t.pb[0],t.pb[1]); ctx.lineTo(t.pe[0],t.pe[1]); ctx.closePath(); ctx.fill(); ctx.stroke();
      }
    }
    if (readyFaceTris.length) {
      ctx.fillStyle = 'rgba(59,130,246,0.34)';
      ctx.strokeStyle = 'rgba(96,165,250,0.45)';
      ctx.lineWidth = 0.5;
      for (let k=0;k<readyFaceTris.length;k++) {
        const ti = readyFaceTris[k];
        if (ti + 8 >= readyTris.length) continue;
        const pa = projReady(readyTris[ti], readyTris[ti+1], readyTris[ti+2], b, cx, cy, sc);
        const pb = projReady(readyTris[ti+3], readyTris[ti+4], readyTris[ti+5], b, cx, cy, sc);
        const pe = projReady(readyTris[ti+6], readyTris[ti+7], readyTris[ti+8], b, cx, cy, sc);
        ctx.beginPath(); ctx.moveTo(pa[0], pa[1]); ctx.lineTo(pb[0], pb[1]); ctx.lineTo(pe[0], pe[1]); ctx.closePath(); ctx.fill(); ctx.stroke();
      }
    }

    readyProjEdges = [];
    readyTrimHandles = [];
    readyEdges.forEach((e) => {
      const isSel = readySel.has(e.id);
      const isHov = readyHover === e.id;
      const isFront = isNormalFacingCamera(e.n1) || isNormalFacingCamera(e.n2);
      if (!showHiddenEdges && !isSel && !isHov && !isFront) return;
      const p0 = projReady(e.p0[0], e.p0[1], e.p0[2], b, cx, cy, sc);
      const p1 = projReady(e.p1[0], e.p1[1], e.p1[2], b, cx, cy, sc);
      const tr = getEdgeTrim(e.id);
      const tsVal = tr.start || 0;
      const teVal = tr.end || 0;
      const drawHandle = (px, py, color, isEndActive) => {
        const rad = isEndActive ? 7.0 : 5.2;
        ctx.fillStyle = color;
        ctx.strokeStyle = isEndActive ? '#ffffff' : 'rgba(15,23,42,0.85)';
        ctx.lineWidth = isEndActive ? 2.0 : 1.2;
        ctx.beginPath(); ctx.arc(px, py, rad, 0, Math.PI*2); ctx.fill(); ctx.stroke();
      };
      if (isSel && (tsVal > 0 || teVal > 0) && e.length > 0.1) {
        const dx = e.p1[0]-e.p0[0], dy = e.p1[1]-e.p0[1], dz = e.p1[2]-e.p0[2];
        const f0 = Math.min(0.49, tsVal / e.length), f1 = Math.min(0.49, teVal / e.length);
        const s0 = projReady(e.p0[0]+dx*f0, e.p0[1]+dy*f0, e.p0[2]+dz*f0, b, cx, cy, sc);
        const s1 = projReady(e.p1[0]-dx*f1, e.p1[1]-dy*f1, e.p1[2]-dz*f1, b, cx, cy, sc);
        ctx.save(); ctx.setLineDash([4,4]); ctx.strokeStyle='rgba(249,115,22,0.85)'; ctx.lineWidth=2;
        ctx.beginPath(); ctx.moveTo(p0[0],p0[1]); ctx.lineTo(s0[0],s0[1]); ctx.moveTo(s1[0],s1[1]); ctx.lineTo(p1[0],p1[1]); ctx.stroke(); ctx.restore();
        ctx.beginPath(); ctx.moveTo(s0[0],s0[1]); ctx.lineTo(s1[0],s1[1]); ctx.strokeStyle='#00f5d4'; ctx.lineWidth=3.6; ctx.lineCap='round'; ctx.stroke();
        const actS = (rTrimDrag && rTrimDrag.id === e.id && rTrimDrag.end === 'start') || (rHoverHandle && rHoverHandle.id === e.id && rHoverHandle.end === 'start');
        const actE = (rTrimDrag && rTrimDrag.id === e.id && rTrimDrag.end === 'end') || (rHoverHandle && rHoverHandle.id === e.id && rHoverHandle.end === 'end');
        drawHandle(s0[0], s0[1], '#fbbf24', actS);
        drawHandle(s1[0], s1[1], '#4ade80', actE);
        readyTrimHandles.push({ id: e.id, end: 'start', hx: s0[0], hy: s0[1], x0: p0[0], y0: p0[1], x1: p1[0], y1: p1[1], length: e.length });
        readyTrimHandles.push({ id: e.id, end: 'end', hx: s1[0], hy: s1[1], x0: p0[0], y0: p0[1], x1: p1[0], y1: p1[1], length: e.length });
      } else {
        ctx.beginPath(); ctx.moveTo(p0[0], p0[1]); ctx.lineTo(p1[0], p1[1]);
        if (isHov) { ctx.strokeStyle='#ffe066'; ctx.lineWidth=4.5; }
        else if (isSel) { ctx.strokeStyle='#00f5d4'; ctx.lineWidth=3.2; }
        else { ctx.strokeStyle = isFront ? 'rgba(255,255,255,0.16)' : 'rgba(255,255,255,0.08)'; ctx.lineWidth = isFront ? 1.0 : 0.7; }
        ctx.lineCap='round'; ctx.stroke();
        if (isSel) {
          const actS = (rTrimDrag && rTrimDrag.id === e.id && rTrimDrag.end === 'start') || (rHoverHandle && rHoverHandle.id === e.id && rHoverHandle.end === 'start');
          const actE = (rTrimDrag && rTrimDrag.id === e.id && rTrimDrag.end === 'end') || (rHoverHandle && rHoverHandle.id === e.id && rHoverHandle.end === 'end');
          drawHandle(p0[0], p0[1], '#fbbf24', actS);
          drawHandle(p1[0], p1[1], '#4ade80', actE);
          if (e.length > 0.1) {
            readyTrimHandles.push({ id: e.id, end: 'start', hx: p0[0], hy: p0[1], x0: p0[0], y0: p0[1], x1: p1[0], y1: p1[1], length: e.length });
            readyTrimHandles.push({ id: e.id, end: 'end', hx: p1[0], hy: p1[1], x0: p0[0], y0: p0[1], x1: p1[0], y1: p1[1], length: e.length });
          }
        }
      }
      readyProjEdges.push({ id: e.id, loop_id: e.loop_id, x1: p0[0], y1: p0[1], x2: p1[0], y2: p1[1] });
    });
    $('readySelCount').textContent = `${readySel.size} sel.`;
  }

  function pickTrimHandle(mx, my) {
    let best = null, bd = 12;
    for (const h of readyTrimHandles) {
      const d = Math.hypot(mx - h.hx, my - h.hy);
      if (d <= bd) { bd = d; best = h; }
    }
    return best;
  }

  function qKey3(x, y, z) {
    return `${Math.round(x * 100)},${Math.round(y * 100)},${Math.round(z * 100)}`;
  }

  function ptInTri2D(px, py, a, b, c) {
    const s = (px - c[0]) * (a[1] - c[1]) - (a[0] - c[0]) * (py - c[1]);
    const t = (px - a[0]) * (b[1] - a[1]) - (b[0] - a[0]) * (py - a[1]);
    if ((s < 0) !== (t < 0) && s !== 0 && t !== 0) return false;
    const d = (px - b[0]) * (c[1] - b[1]) - (c[0] - b[0]) * (py - b[1]);
    return d === 0 || (d < 0) === (s + t <= 0);
  }

  function pickReadyFace(mx, my) {
    let best = null, bestDepth = Infinity;
    for (let i = 0; i < readyProjTris.length; i++) {
      const tr = readyProjTris[i];
      if (ptInTri2D(mx, my, tr.pa, tr.pb, tr.pe) && tr.depth < bestDepth) {
        bestDepth = tr.depth;
        best = tr.idx;
      }
    }
    if (best === null) return null;
    const getNorm = (idx) => {
      const ax=readyTris[idx],ay=readyTris[idx+1],az=readyTris[idx+2];
      const bx=readyTris[idx+3],by=readyTris[idx+4],bz=readyTris[idx+5];
      const ex=readyTris[idx+6],ey=readyTris[idx+7],ez=readyTris[idx+8];
      const ux=bx-ax,uy=by-ay,uz=bz-az,vx=ex-ax,vy=ey-ay,vz=ez-az;
      const nx=uy*vz-uz*vy,ny=uz*vx-ux*vz,nz=ux*vy-uy*vx,len=Math.hypot(nx,ny,nz)||1;
      return [nx/len, ny/len, nz/len];
    };
    const n0 = getNorm(best);
    const d0 = n0[0]*readyTris[best] + n0[1]*readyTris[best+1] + n0[2]*readyTris[best+2];
    const vertMap = new Map();
    for (let i = 0; i < readyTris.length; i += 9) {
      for (let v = 0; v < 9; v += 3) {
        const k = qKey3(readyTris[i+v], readyTris[i+v+1], readyTris[i+v+2]);
        let arr = vertMap.get(k);
        if (!arr) { arr = []; vertMap.set(k, arr); }
        arr.push(i);
      }
    }
    const visited = new Set([best]);
    const queue = [best];
    const triIndices = [];
    const faceVerts = new Set();
    while (queue.length) {
      const cur = queue.shift();
      const nc = getNorm(cur);
      const dot = nc[0]*n0[0] + nc[1]*n0[1] + nc[2]*n0[2];
      if (dot < 0.96) continue;
      const pd = Math.abs(n0[0]*readyTris[cur] + n0[1]*readyTris[cur+1] + n0[2]*readyTris[cur+2] - d0);
      if (pd > 0.15) continue;
      triIndices.push(cur);
      for (let v = 0; v < 9; v += 3) {
        const k = qKey3(readyTris[cur+v], readyTris[cur+v+1], readyTris[cur+v+2]);
        faceVerts.add(k);
        const nb = vertMap.get(k);
        if (!nb) continue;
        for (let j = 0; j < nb.length; j++) {
          const ni = nb[j];
          if (!visited.has(ni)) { visited.add(ni); queue.push(ni); }
        }
      }
    }
    const edgeIds = [];
    // Usa distância real (0.08 mm) com grade espacial 1 mm para evitar falhas de arredondamento
    // entre `readyTris` (2 casas decimais) e `readyEdges` (6 casas decimais).
    const fvBuckets = new Map();
    const bKey = (x, y, z) => `${Math.floor(x)},${Math.floor(y)},${Math.floor(z)}`;
    triIndices.forEach((ti) => {
      for (let v = 0; v < 9; v += 3) {
        const vx = readyTris[ti+v], vy = readyTris[ti+v+1], vz = readyTris[ti+v+2];
        const bk = bKey(vx, vy, vz);
        let arr = fvBuckets.get(bk);
        if (!arr) { arr = []; fvBuckets.set(bk, arr); }
        arr.push([vx, vy, vz]);
      }
    });
    const nearFaceVert = (pt) => {
      const bx = Math.floor(pt[0]), by = Math.floor(pt[1]), bz = Math.floor(pt[2]);
      const maxD2 = 0.08 * 0.08;
      for (let dx = -1; dx <= 1; dx++) {
        for (let dy = -1; dy <= 1; dy++) {
          for (let dz = -1; dz <= 1; dz++) {
            const arr = fvBuckets.get(`${bx+dx},${by+dy},${bz+dz}`);
            if (!arr) continue;
            for (let j = 0; j < arr.length; j++) {
              const f = arr[j];
              const ddx = pt[0]-f[0], ddy = pt[1]-f[1], ddz = pt[2]-f[2];
              if (ddx*ddx + ddy*ddy + ddz*ddz <= maxD2) return true;
            }
          }
        }
      }
      return false;
    };
    readyEdges.forEach((ed) => {
      const dA = Math.abs(n0[0]*ed.p0[0] + n0[1]*ed.p0[1] + n0[2]*ed.p0[2] - d0);
      const dB = Math.abs(n0[0]*ed.p1[0] + n0[1]*ed.p1[1] + n0[2]*ed.p1[2] - d0);
      if (dA <= 0.15 && dB <= 0.15 && nearFaceVert(ed.p0) && nearFaceVert(ed.p1)) {
        edgeIds.push(ed.id);
      }
    });
    return { triIndices, edgeIds };
  }

  function pickReadyEdge(mx, my) {
    let best = null, bd = 10;
    for (const e of readyProjEdges) {
      const d = distToSeg(mx, my, e.x1, e.y1, e.x2, e.y2);
      if (d < bd) { bd = d; best = e; }
    }
    return best;
  }

  function renderReadyPlateObjects(list) {
    const wrap = $('readyObjList');
    if (!wrap) return;
    if (!Array.isArray(list) || !list.length) { wrap.innerHTML = '<div class="obj-meta">Nenhuma peça na mesa.</div>'; return; }
    wrap.innerHTML = '';
    list.forEach((obj) => {
      const el = document.createElement('div'); el.className = 'obj-item';
      const safeTitle = String(obj.name || '').replace(/"/g, '&quot;');
      const plateTag = typeof obj.plate_index === 'number' ? ` · Mesa ${obj.plate_index + 1}` : '';
      const st = readyPieceStates[`plate:${obj.index}`];
      const modTag = (st && st.ops && st.ops.length) ? ` · <span style="color:#5eead4;font-weight:600;">● ${st.ops.length} corte(s)</span>` : '';
      el.innerHTML = `<div class="obj-name" title="${safeTitle}">${obj.name}</div><div class="obj-meta">${obj.width}×${obj.depth}×${obj.height} mm${plateTag}${modTag}</div><div style="margin-top:5px;display:flex;gap:4px;"><button type="button" class="btn-sec" data-act="real" style="padding:3px 6px;font-size:10px;border-color:#00ae9b;color:#5eead4;">Malha real 3D</button><button type="button" class="btn-sec" data-act="prim" style="padding:3px 6px;font-size:10px;">Primitiva</button></div>`;
      if (currentReadyKey === `plate:${obj.index}`) el.classList.add('active');
      el.querySelector('[data-act="real"]').onclick = (ev) => {
        ev.stopPropagation();
        saveCurrentReadyState(true);
        readySource = 'plate'; readyPlateIdx = obj.index;
        post({ type: 'load_ready_mesh', source: 'plate', index: obj.index, angle_deg: parseFloat($('stlAngleInput').value) || 35 });
      };
      el.querySelector('[data-act="prim"]').onclick = (ev) => {
        ev.stopPropagation();
        primWorkspaceCleared = false;
        $('nameInput').value = obj.name; $('primitiveSelect').value = obj.primitive;
        $('widthInput').value = obj.width; $('depthInput').value = obj.depth; $('heightInput').value = obj.height;
        edgeConfig = {}; selectedFace = null; selectedEdges.clear();
        updatePrimitiveFields();
        switchTab('prim');
      };
      el.onclick = () => {
        saveCurrentReadyState(true);
        readySource = 'plate'; readyPlateIdx = obj.index;
        post({ type: 'load_ready_mesh', source: 'plate', index: obj.index, angle_deg: parseFloat($('stlAngleInput').value) || 35 });
      };
      wrap.appendChild(el);
    });
  }

  const vpR = $('vpReady');
  vpR.addEventListener('mousedown', (e) => {
    const rect = vpR.getBoundingClientRect(), mx = e.clientX - rect.left, my = e.clientY - rect.top;
    if (e.button === 1) { e.preventDefault(); rPan=true; rMoved=false; rLX=e.clientX; rLY=e.clientY; vpR.style.cursor='move'; return; }
    if (e.button === 0) {
      const h = pickTrimHandle(mx, my);
      if (h) {
        e.preventDefault();
        rTrimDrag = h;
        rMoved = true;
        readyActiveEdgeId = h.id;
        syncTrimInputsToActiveEdge();
        vpR.style.cursor = 'ew-resize';
        drawReadyScene();
        return;
      }
    }
    rDrag=true; rMoved=false; rLX=e.clientX; rLY=e.clientY; vpR.classList.add('dragging');
  });
  window.addEventListener('mouseup', () => {
    if (rTrimDrag) { rTrimDrag = null; vpR.style.cursor = ''; drawReadyScene(); }
    rDrag=false; rPan=false; vpR.classList.remove('dragging'); vpR.style.cursor='';
  });
  window.addEventListener('mousemove', (e) => {
    const rect=vpR.getBoundingClientRect(), mx=e.clientX-rect.left, my=e.clientY-rect.top;
    if (rTrimDrag) {
      const dx = rTrimDrag.x1 - rTrimDrag.x0, dy = rTrimDrag.y1 - rTrimDrag.y0;
      const l2 = dx*dx + dy*dy || 1;
      const t = Math.max(0, Math.min(1, ((mx - rTrimDrag.x0)*dx + (my - rTrimDrag.y0)*dy) / l2));
      const cur = getEdgeTrim(rTrimDrag.id);
      const step = adjustStep || 0.1;
      const maxLen = Math.max(0, rTrimDrag.length * 0.49);
      let s = cur.start || 0, en = cur.end || 0;
      if (rTrimDrag.end === 'start') {
        const raw = Math.max(0, Math.min(maxLen, t * rTrimDrag.length));
        s = Math.round(raw / step) * step;
        s = Math.round(s * 100) / 100;
      } else {
        const raw = Math.max(0, Math.min(maxLen, (1 - t) * rTrimDrag.length));
        en = Math.round(raw / step) * step;
        en = Math.round(en * 100) / 100;
      }
      if (s > 0 || en > 0) readyTrims[rTrimDrag.id] = { start: s, end: en };
      else delete readyTrims[rTrimDrag.id];
      readyActiveEdgeId = rTrimDrag.id;
      $('stlTrimStart').value = s;
      $('stlTrimEnd').value = en;
      $('readyHoverLabel').textContent = rTrimDrag.end === 'start'
        ? `Recuo Início: ${s.toFixed(2)} mm`
        : `Recuo Fim: ${en.toFixed(2)} mm`;
      drawReadyScene();
      return;
    }
    if (rPan) {
      const dx=e.clientX-rLX, dy=e.clientY-rLY; if (Math.hypot(dx,dy)>2) rMoved=true;
      rPanX += dx; rPanY += dy; rLX=e.clientX; rLY=e.clientY; drawReadyScene(); return;
    }
    if (rDrag) {
      const dx=e.clientX-rLX, dy=e.clientY-rLY; if (Math.hypot(dx,dy)>2) rMoved=true;
      rYaw += dx*0.01; rPitch = Math.max(-1.45, Math.min(1.45, rPitch + dy*0.01));
      rLX=e.clientX; rLY=e.clientY; drawReadyScene();
    } else if (mx>=0 && my>=0 && mx<=rect.width && my<=rect.height && $('tab-stl').style.display !== 'none') {
      const hh = pickTrimHandle(mx, my);
      const prevH = rHoverHandle ? `${rHoverHandle.id}:${rHoverHandle.end}` : null;
      const nextH = hh ? `${hh.id}:${hh.end}` : null;
      if (hh) {
        rHoverHandle = hh;
        vpR.style.cursor = 'ew-resize';
        $('readyHoverLabel').textContent = hh.end === 'start' ? 'Arraste ● para ajustar Recuo Início' : 'Arraste ● para ajustar Recuo Fim';
        if (prevH !== nextH) drawReadyScene();
        return;
      }
      if (prevH) { rHoverHandle = null; vpR.style.cursor = ''; drawReadyScene(); }
      if (readyPickMode === 'face') {
        if (readyHover !== null) { readyHover = null; drawReadyScene(); }
        let overFace = false;
        for (let i = 0; i < readyProjTris.length; i++) {
          const tr = readyProjTris[i];
          if (ptInTri2D(mx, my, tr.pa, tr.pb, tr.pe)) { overFace = true; break; }
        }
        vpR.classList.remove('hover-edge');
        vpR.style.cursor = overFace ? 'crosshair' : 'grab';
        $('readyHoverLabel').textContent = overFace
          ? 'Clique para selecionar esta face'
          : 'Arraste para girar · Passe sobre uma face para selecionar';
        return;
      }
      const hit = pickReadyEdge(mx, my);
      const hid = hit ? hit.id : null;
      vpR.style.cursor = hid ? 'pointer' : 'grab';
      if (hid !== readyHover) {
        readyHover = hid; vpR.classList.toggle('hover-edge', !!hid);
        $('readyHoverLabel').textContent = hit ? `Aresta ${hit.id} (Loop #${hit.loop_id})` : 'Arraste para girar · Clique nas arestas vivas';
        drawReadyScene();
      }
    }
  });
  vpR.addEventListener('click', (e) => {
    if (rMoved) return;
    const rect=vpR.getBoundingClientRect(), mx=e.clientX-rect.left, my=e.clientY-rect.top;
    if (readyPickMode === 'face') {
      const face = pickReadyFace(mx, my);
      if (!face || !face.edgeIds.length) return;
      if (e.shiftKey) {
        const allOn = face.edgeIds.every((id) => readySel.has(id));
        face.edgeIds.forEach((id) => { if (allOn) readySel.delete(id); else readySel.add(id); });
      } else {
        readySel = new Set(face.edgeIds);
      }
      readyFaceTris = face.triIndices;
      readyActiveEdgeId = readySel.size ? Array.from(readySel)[readySel.size - 1] : null;
      syncTrimInputsToActiveEdge();
      $('readyHoverLabel').textContent = `Face selecionada (${face.edgeIds.length} arestas)`;
      drawReadyScene();
      return;
    }
    const hit=pickReadyEdge(mx, my);
    if (!hit) return;
    readyFaceTris = [];
    if (readyPickMode === 'loop') {
      const same = readyEdges.filter((ed) => ed.loop_id === hit.loop_id).map((ed) => ed.id);
      if (e.shiftKey) {
        const allOn = same.every((id) => readySel.has(id));
        same.forEach((id) => { if (allOn) readySel.delete(id); else readySel.add(id); });
      } else {
        readySel = new Set(same);
      }
    } else {
      if (e.shiftKey) {
        if (readySel.has(hit.id)) readySel.delete(hit.id); else readySel.add(hit.id);
      } else {
        readySel = new Set([hit.id]);
      }
    }
    readyActiveEdgeId = readySel.has(hit.id) ? hit.id : (readySel.size ? Array.from(readySel)[readySel.size - 1] : null);
    syncTrimInputsToActiveEdge();
    drawReadyScene();
  });
  vpR.addEventListener('wheel', (e) => { e.preventDefault(); rZoom=Math.max(0.45,Math.min(3.0,rZoom*(e.deltaY>0?0.92:1.08))); drawReadyScene(); }, { passive: false });

  function setReadyPickMode(m) {
    readyPickMode = m;
    $('readyPickEdge').classList.toggle('active', m === 'edge');
    $('readyPickFace').classList.toggle('active', m === 'face');
    $('readyPickLoop').classList.toggle('active', m === 'loop');
    $('readyHoverLabel').textContent = m === 'face'
      ? 'Clique em uma face plana para selecionar suas arestas'
      : 'Arraste para girar · Clique nas arestas vivas';
  }
  $('readyPickEdge').onclick = () => setReadyPickMode('edge');
  $('readyPickFace').onclick = () => setReadyPickMode('face');
  $('readyPickLoop').onclick = () => setReadyPickMode('loop');
  $('readySelAll').onclick = () => { readyFaceTris = []; readySel = new Set(readyEdges.map((e) => e.id)); drawReadyScene(); };
  $('readySelTop').onclick = () => {
    readyFaceTris = [];
    const b = readyBounds(readyTris), tol = Math.max(0.2, b.maxDim * 0.015);
    readySel = new Set(readyEdges.filter((e) => Math.abs(e.p0[2] - b.zMax) <= tol && Math.abs(e.p1[2] - b.zMax) <= tol).map((e) => e.id));
    syncTrimInputsToActiveEdge(); drawReadyScene();
  };
  $('readySelBottom').onclick = () => {
    readyFaceTris = [];
    const b = readyBounds(readyTris), tol = Math.max(0.2, b.maxDim * 0.015);
    readySel = new Set(readyEdges.filter((e) => Math.abs(e.p0[2] - b.zMin) <= tol && Math.abs(e.p1[2] - b.zMin) <= tol).map((e) => e.id));
    syncTrimInputsToActiveEdge(); drawReadyScene();
  };
  $('readySelVertical').onclick = () => {
    readyFaceTris = [];
    readySel = new Set(readyEdges.filter((e) => Math.abs(e.p1[2] - e.p0[2]) / Math.max(e.length, 1e-6) > 0.85).map((e) => e.id));
    syncTrimInputsToActiveEdge(); drawReadyScene();
  };
  $('readySelClear').onclick = () => { readySel.clear(); readyFaceTris = []; drawReadyScene(); };
  $('readyResetCam').onclick = () => { rYaw=-0.68; rPitch=0.52; rZoom=1.15; rPanX=0; rPanY=0; drawReadyScene(); };
  document.querySelectorAll('[data-rstyle]').forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll('[data-rstyle]').forEach((b) => b.classList.remove('active-fillet','active-chamfer'));
      readyStyle = btn.dataset.rstyle;
      btn.classList.add(readyStyle === 'fillet' ? 'active-fillet' : 'active-chamfer');
    };
  });
  $('btnRefreshReady').onclick = () => post({ type: 'refresh_objects' });
  $('btnOpenReadyFolder').onclick = () => post({ type: 'open_folder', path: lastGeneratedPath || $('outputDirInput').value });
  $('btnInspectStl').onclick = () => {
    const p = ($('stlPathInput').value || '').trim();
    if (!p) { $('stlFilePicker').value = ''; $('stlFilePicker').click(); return; }
    readySource = 'file';
    post({ type: 'load_ready_mesh', source: 'file', stl_path: p, angle_deg: parseFloat($('stlAngleInput').value) || 35 });
  };
  let adjustStep = 0.1;
  document.querySelectorAll('#stepGroup [data-step]').forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll('#stepGroup [data-step]').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      adjustStep = parseFloat(btn.dataset.step) || 0.1;
      $('stlTrimStart').step = adjustStep;
      $('stlTrimEnd').step = adjustStep;
      $('stlDistInput').step = adjustStep;
    };
  });
  function nudgeInput(id, dir) {
    const el = $(id);
    const cur = parseFloat(el.value) || 0;
    const next = Math.max(0, Math.round((cur + dir * adjustStep) * 1000) / 1000);
    el.value = next;
    storeTrimFromInputs();
    drawReadyScene();
  }
  $('tsMinus').onclick = () => nudgeInput('stlTrimStart', -1);
  $('tsPlus').onclick = () => nudgeInput('stlTrimStart', 1);
  $('teMinus').onclick = () => nudgeInput('stlTrimEnd', -1);
  $('tePlus').onclick = () => nudgeInput('stlTrimEnd', 1);
  $('stlTrimStart').oninput = () => { storeTrimFromInputs(); drawReadyScene(); };
  $('stlTrimEnd').oninput = () => { storeTrimFromInputs(); drawReadyScene(); };
  $('btnClearReadyOps').onclick = () => {
    readyOps = [];
    readySel.clear();
    renderReadyOps();
    recomputeReadyPreview();
  };
  function collectSelectedTrims() {
    const out = {};
    readySel.forEach((eid) => {
      const tr = readyTrims[eid];
      if (tr && (tr.start > 0 || tr.end > 0)) out[eid] = { start: tr.start, end: tr.end };
    });
    return out;
  }

  $('btnPreviewReady').onclick = () => {
    if (!readySel.size) {
      showStatus('stlStatus', false, 'Selecione pelo menos uma aresta (ou segure Shift para selecionar várias).');
      return;
    }
    const selTrims = collectSelectedTrims();
    readyOps.push({
      selected_ids: Array.from(readySel),
      style: readyStyle,
      distance: parseFloat($('stlDistInput').value) || 2.0,
      segments: parseInt($('stlIterInput').value, 10) || 12,
      extend_ends: parseFloat($('stlExtendSelect').value),
      trim_start: 0,
      trim_end: 0,
      edge_trims: selTrims,
    });
    readySel.clear();
    renderReadyOps();
    recomputeReadyPreview();
  };
  $('btnBevelStl').onclick = () => {
    const opsToSave = readyOps.slice();
    if (!opsToSave.length && readySel.size) {
      opsToSave.push({
        selected_ids: Array.from(readySel),
        style: readyStyle,
        distance: parseFloat($('stlDistInput').value) || 2.0,
        segments: parseInt($('stlIterInput').value, 10) || 12,
        extend_ends: parseFloat($('stlExtendSelect').value),
        trim_start: 0,
        trim_end: 0,
        edge_trims: collectSelectedTrims(),
      });
    }
    showStatus('stlStatus', true, 'Aplicando booleana exata e exportando STL...');
    post({
      type: 'apply_ready_mesh', source: readySource, index: readyPlateIdx, stl_path: $('stlPathInput').value,
      angle_deg: parseFloat($('stlAngleInput').value) || 35,
      ops: opsToSave,
      output_dir: $('outputDirInput').value.trim(),
    });
  };
  // Álbum de STLs gerados
  let albumItems = [];
  let albumSelected = new Set();

  function drawAlbumThumb(canvas, flatTris) {
    if (!canvas || !flatTris || flatTris.length < 9) return;
    const dpr = window.devicePixelRatio || 1;
    const W = canvas.clientWidth || 180, H = canvas.clientHeight || 128;
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    const ctx = canvas.getContext('2d'); ctx.setTransform(dpr,0,0,dpr,0,0);
    ctx.fillStyle = '#141518'; ctx.fillRect(0,0,W,H);
    const b = readyBounds(flatTris);
    const sc = (Math.min(W, H) * 0.72) / b.maxDim;
    const cx = W * 0.5, cy = H * 0.52;
    const cyw = Math.cos(-0.68), syw = Math.sin(-0.68), cpt = Math.cos(0.52), spt = Math.sin(0.52);
    const proj = (x, y, z) => {
      const lx = x - b.cx, ly = y - b.cy, lz = z - b.cz;
      const rx = lx * cyw - ly * syw, ry = lx * syw + ly * cyw;
      const py = ry * cpt - lz * spt, pz = ry * spt + lz * cpt;
      return [cx + rx * sc, cy - pz * sc, py];
    };
    const lx = -0.45, ly = -0.65, lz = 0.72, lLen = Math.hypot(lx, ly, lz);
    const list = [];
    for (let i = 0; i < flatTris.length; i += 9) {
      const ax=flatTris[i], ay=flatTris[i+1], az=flatTris[i+2];
      const bx=flatTris[i+3], by=flatTris[i+4], bz=flatTris[i+5];
      const ex=flatTris[i+6], ey=flatTris[i+7], ez=flatTris[i+8];
      const ux=bx-ax, uy=by-ay, uz=bz-az, vx=ex-ax, vy=ey-ay, vz=ez-az;
      const nx=uy*vz-uz*vy, ny=uz*vx-ux*vz, nz=ux*vy-uy*vx, nLen=Math.hypot(nx,ny,nz);
      if (nLen < 1e-8) continue;
      const pa=proj(ax,ay,az), pb=proj(bx,by,bz), pe=proj(ex,ey,ez);
      list.push({ pa, pb, pe, dot: Math.max(0, (nx*lx+ny*ly+nz*lz)/(nLen*lLen)), depth: (pa[2]+pb[2]+pe[2])/3 });
    }
    list.sort((a,c) => c.depth - a.depth);
    for (let i = 0; i < list.length; i++) {
      const t = list[i], sh = 0.30 + 0.65 * t.dot;
      const r = Math.round(135*sh+18), g = Math.round(178*sh+18), bl = Math.round(176*sh+20);
      ctx.fillStyle = `rgb(${r},${g},${bl})`;
      ctx.strokeStyle = `rgba(${r},${g},${bl},0.4)`;
      ctx.lineWidth = 0.4;
      ctx.beginPath(); ctx.moveTo(t.pa[0], t.pa[1]); ctx.lineTo(t.pb[0], t.pb[1]); ctx.lineTo(t.pe[0], t.pe[1]); ctx.closePath(); ctx.fill(); ctx.stroke();
    }
  }

  function updateAlbumSelCount() {
    $('albumSelCount').textContent = `${albumSelected.size} selecionado(s)`;
  }

  function renderAlbum(items, folder) {
    albumItems = Array.isArray(items) ? items : [];
    const validSet = new Set(albumItems.map((it) => it.path));
    albumSelected.forEach((p) => { if (!validSet.has(p)) albumSelected.delete(p); });
    $('albumFolderInfo').textContent = `Pasta: ${folder || $('outputDirInput').value} · ${albumItems.length} arquivo(s) .stl`;
    const grid = $('albumGrid');
    if (!albumItems.length) {
      grid.innerHTML = '<div class="obj-meta">Nenhum arquivo .stl encontrado nesta pasta ainda.</div>';
      updateAlbumSelCount();
      return;
    }
    grid.innerHTML = '';
    albumItems.forEach((item) => {
      const card = document.createElement('div');
      card.className = 'album-card' + (albumSelected.has(item.path) ? ' checked' : '');
      const chk = document.createElement('input');
      chk.type = 'checkbox'; chk.className = 'album-check'; chk.checked = albumSelected.has(item.path);
      chk.onchange = () => {
        if (chk.checked) albumSelected.add(item.path); else albumSelected.delete(item.path);
        card.classList.toggle('checked', chk.checked);
        updateAlbumSelCount();
      };
      const cvs = document.createElement('canvas');
      cvs.className = 'album-thumb';
      cvs.onclick = () => { chk.checked = !chk.checked; chk.onchange(); };
      const nm = document.createElement('div'); nm.className = 'album-name'; nm.textContent = item.name; nm.title = item.name;
      const mt = document.createElement('div'); mt.className = 'album-meta'; mt.textContent = `${item.triangles} tri · ${item.size_kb} KB · ${item.modified}`;
      card.appendChild(chk); card.appendChild(cvs); card.appendChild(nm); card.appendChild(mt);
      grid.appendChild(card);
      requestAnimationFrame(() => drawAlbumThumb(cvs, item.thumb_tris));
    });
    updateAlbumSelCount();
  }

  $('btnAlbumRefresh').onclick = () => post({ type: 'list_album', output_dir: $('outputDirInput').value.trim() });
  $('btnAlbumSelAll').onclick = () => { albumSelected = new Set(albumItems.map((i) => i.path)); renderAlbum(albumItems, ''); };
  $('btnAlbumClear').onclick = () => { albumSelected.clear(); renderAlbum(albumItems, ''); };
  $('btnAlbumOpenDir').onclick = () => post({ type: 'open_folder', path: $('outputDirInput').value.trim() });
  $('btnAlbumSendPlate').onclick = () => {
    if (!albumSelected.size) return showStatus('albumStatus', false, 'Marque pelo menos um STL no álbum.');
    post({ type: 'send_to_plate', paths: Array.from(albumSelected) });
  };
  $('btnAlbumDelete').onclick = () => {
    if (!albumSelected.size) return showStatus('albumStatus', false, 'Marque pelo menos um STL para deletar.');
    if (!confirm(`Deletar ${albumSelected.size} arquivo(s) .stl da pasta?`)) return;
    post({ type: 'delete_album_stls', paths: Array.from(albumSelected), output_dir: $('outputDirInput').value.trim() });
  };

  $('btnSavePrefs').onclick = () => post({ type: 'save_prefs', slicing_enabled: $('sliceEnabled').checked, slicing_radius: parseFloat($('sliceRadius').value) || 2.0, output_dir: $('outputDirInput').value.trim(), segments: parseInt($('segmentsRange').value, 10) || 8 });

  let allPlateObjects = [];
  let platesMeta = { active_plate: null, plates: [], has_plate_info: false };
  let plateFilterValue = 'all';

  function populatePlateFilters(list, meta) {
    const known = new Map();
    if (meta && Array.isArray(meta.plates)) {
      meta.plates.forEach((p) => { known.set(p.index, p.name || `Mesa ${p.index + 1}`); });
    }
    if (Array.isArray(list)) {
      list.forEach((o) => {
        if (typeof o.plate_index === 'number' && o.plate_index >= 0 && !known.has(o.plate_index)) {
          known.set(o.plate_index, `Mesa ${o.plate_index + 1}`);
        }
      });
    }
    const active = meta && typeof meta.active_plate === 'number' ? meta.active_plate : null;
    const opts = [`<option value="all">Todas as mesas</option>`];
    if (active !== null) {
      const aName = known.get(active) || `Mesa ${active + 1}`;
      opts.push(`<option value="active">Mesa ativa (${aName})</option>`);
    }
    Array.from(known.keys()).sort((a, b) => a - b).forEach((idx) => {
      opts.push(`<option value="${idx}">${known.get(idx)}</option>`);
    });
    const html = opts.join('');
    ['plateFilterSelect', 'readyPlateFilterSelect'].forEach((sid) => {
      const sel = $(sid);
      if (!sel) return;
      sel.innerHTML = html;
      const hasVal = Array.from(sel.options).some((op) => op.value === plateFilterValue);
      sel.value = hasVal ? plateFilterValue : 'all';
      sel.title = known.size || active !== null
        ? 'Filtrar peças por mesa'
        : 'Esta versão do OrcaSlicer não informou o número das mesas (exibindo todas).';
    });
    if (!['all', 'active'].includes(plateFilterValue) && !known.has(Number(plateFilterValue))) {
      plateFilterValue = 'all';
    } else if (plateFilterValue === 'active' && active === null) {
      plateFilterValue = 'all';
    }
  }

  function applyPlateFilter(list) {
    if (!Array.isArray(list)) return [];
    if (plateFilterValue === 'all') return list;
    let targetIdx = null;
    if (plateFilterValue === 'active') {
      targetIdx = (platesMeta && typeof platesMeta.active_plate === 'number') ? platesMeta.active_plate : null;
    } else {
      const parsed = parseInt(plateFilterValue, 10);
      if (!Number.isNaN(parsed)) targetIdx = parsed;
    }
    if (targetIdx === null) return list;
    return list.filter((o) => o.plate_index === targetIdx);
  }

  function refreshFilteredPlateLists() {
    const filtered = applyPlateFilter(allPlateObjects);
    renderPrimPlateObjects(filtered);
    renderReadyPlateObjects(filtered);
  }

  ['plateFilterSelect', 'readyPlateFilterSelect'].forEach((sid) => {
    const sel = $(sid);
    if (!sel) return;
    sel.onchange = () => {
      plateFilterValue = sel.value;
      const other = sid === 'plateFilterSelect' ? $('readyPlateFilterSelect') : $('plateFilterSelect');
      if (other) other.value = plateFilterValue;
      refreshFilteredPlateLists();
    };
  });

  function renderPrimPlateObjects(list) {
    const wrap = $('objList');
    if (!wrap) return;
    if (!Array.isArray(list) || !list.length) {
      wrap.innerHTML = '<div class="obj-meta">Nenhuma peça na mesa.</div>';
      return;
    }
    const labels = { box:'Cubo/Caixa', cylinder:'Cilindro', disk:'Disco', cone:'Cone', tube:'Tubo', prism:'Prisma', pyramid:'Pirâmide' };
    wrap.innerHTML = '';
    list.forEach((obj) => {
      const el = document.createElement('div'); el.className = 'obj-item';
      const safeTitle = String(obj.name || '').replace(/"/g, '&quot;');
      const plateTag = typeof obj.plate_index === 'number' ? ` · Mesa ${obj.plate_index + 1}` : '';
      const st = readyPieceStates[`plate:${obj.index}`];
      const modTag = (st && st.ops && st.ops.length) ? ` · <span style="color:#5eead4;font-weight:600;">● ${st.ops.length} corte(s)</span>` : '';
      el.innerHTML = `<div class="obj-name" title="${safeTitle}">${obj.name}</div><div class="obj-meta">${labels[obj.primitive] || obj.primitive} · ${obj.width}×${obj.depth}×${obj.height} mm${plateTag}${modTag}</div><div style="margin-top:5px;display:flex;gap:4px;"><button type="button" class="btn-sec" data-act="real" style="padding:3px 6px;font-size:10px;border-color:#00ae9b;color:#5eead4;">Malha real 3D</button><button type="button" class="btn-sec" data-act="prim" style="padding:3px 6px;font-size:10px;">Primitiva</button></div>`;
      if (currentReadyKey === `plate:${obj.index}`) el.classList.add('active');
      const openReal = () => {
        saveCurrentReadyState(true);
        document.querySelectorAll('.obj-item').forEach((n) => n.classList.remove('active')); el.classList.add('active');
        readySource = 'plate'; readyPlateIdx = obj.index;
        switchTab('stl');
        post({ type: 'load_ready_mesh', source: 'plate', index: obj.index, angle_deg: parseFloat($('stlAngleInput').value) || 35 });
      };
      const openPrim = () => {
        document.querySelectorAll('.obj-item').forEach((n) => n.classList.remove('active')); el.classList.add('active');
        primWorkspaceCleared = false;
        $('nameInput').value = obj.name; $('primitiveSelect').value = obj.primitive;
        $('widthInput').value = obj.width; $('depthInput').value = obj.depth; $('heightInput').value = obj.height;
        edgeConfig = {}; selectedFace = null; selectedEdges.clear();
        updatePrimitiveFields();
      };
      el.querySelector('[data-act="real"]').onclick = (ev) => { ev.stopPropagation(); openReal(); };
      el.querySelector('[data-act="prim"]').onclick = (ev) => { ev.stopPropagation(); openPrim(); };
      el.onclick = openReal;
      wrap.appendChild(el);
    });
  }

  if (window.orca && typeof window.orca.onMessage === 'function') {
    window.orca.onMessage((msg) => {
      if (!msg || typeof msg !== 'object') return;
      if (msg.type === 'init_data') {
        allPlateObjects = msg.objects || [];
        platesMeta = msg.plates_meta || { active_plate: null, plates: [], has_plate_info: false };
        populatePlateFilters(allPlateObjects, platesMeta);
        refreshFilteredPlateLists();
        if (msg.prefs) {
          $('outputDirInput').value = msg.prefs.output_dir || msg.default_output_dir || '';
          $('segmentsRange').value = msg.prefs.segments || 8; $('segmentsVal').textContent = $('segmentsRange').value;
          $('sliceEnabled').checked = !!msg.prefs.slicing_enabled;
          $('sliceRadius').value = msg.prefs.slicing_radius || 2.0;
          const prefLang = msg.prefs.language || detectDefaultLang();
          if ($('langSelect')) $('langSelect').value = prefLang;
          applyLanguage(prefLang);
        }
        // Tela começa limpa até o usuário escolher uma peça ou preset
        previewTris = [];
        drawScene();
      } else if (msg.type === 'objects_data') {
        allPlateObjects = msg.objects || [];
        platesMeta = msg.plates_meta || platesMeta;
        populatePlateFilters(allPlateObjects, platesMeta);
        refreshFilteredPlateLists();
      } else if (msg.type === 'preview_data') {
        primWorkspaceCleared = false;
        previewTris = msg.tris || [];
        $('meshStats').textContent = `${(msg.stats || {}).triangles || 0} triângulos · ${(msg.stats || {}).volume_mm3 || 0} mm³`;
        drawScene();
      } else if (msg.type === 'ready_loaded') {
        if (msg.saved_path) {
          $('stlPathInput').value = msg.saved_path;
          if ($('stlPathInputPrim')) $('stlPathInputPrim').value = msg.saved_path;
        }
        const nextKey = getReadyPieceKey(readySource, readyPlateIdx, msg.saved_path || $('stlPathInput').value);
        currentReadyKey = nextKey;
        const saved = nextKey ? readyPieceStates[nextKey] : null;
        readyBaseTris = (msg.tris || []).slice();
        readyTris = msg.tris || []; readyEdges = msg.sharp_edges || [];
        readyFaceTris = []; readyProjTris = [];
        if (saved) {
          readyOps = cloneReadyOps(saved.ops);
          readyTrims = JSON.parse(JSON.stringify(saved.trims || {}));
          readySel = new Set(saved.sel || []);
          readyActiveEdgeId = saved.activeEdgeId || null;
        } else {
          readySel = new Set(); readyOps = []; readyTrims = {}; readyActiveEdgeId = null;
        }
        syncTrimInputsToActiveEdge();
        renderReadyOps(true);
        refreshFilteredPlateLists();
        $('readyMeshStats').textContent = `${msg.total_sharp} arestas · ${(msg.stats || {}).triangles || 0} triângulos`;
        $('stlInfo').innerHTML = msg.truncated ? `<b>Aviso:</b> malha grande — prévia limitada a 80.000 triângulos (exportação usa a malha completa).` : `Peça <b>${msg.name}</b> carregada: <b>${msg.total_sharp}</b> arestas vivas.`;
        if (saved && readyOps.length) {
          showStatus('stlStatus', true, `Peça <b>${msg.name}</b> restaurada com <b>${readyOps.length}</b> corte(s) anterior(es)!`);
          recomputeReadyPreview();
        } else {
          showStatus('stlStatus', true, `Peça <b>${msg.name}</b> pronta! Clique para selecionar 1 aresta ou <b>Shift+clique</b> para várias.`);
          drawReadyScene();
        }
      } else if (msg.type === 'ready_preview_data') {
        readyTris = msg.tris || [];
        readyFaceTris = [];
        readyProjTris = [];
        $('readyMeshStats').textContent = `${(msg.stats || {}).triangles || 0} triângulos · ${(msg.stats || {}).volume_mm3 || 0} mm³`;
        showStatus('stlStatus', true, `Prévia atualizada: <b>${msg.modified_edges || 0}</b> aresta(s) com <b>${msg.style === 'chamfer' ? 'Chanfro' : 'Fillet'} ${msg.distance} mm</b>.`);
        drawReadyScene();
      } else if (msg.type === 'generate_result') {
        lastGeneratedPath = msg.path;
        const s = msg.stats || {};
        copyTextToClipboard(msg.path, null);
        const actionBtns = '<div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap;"><button type="button" class="btn-sec" data-copy-path="1" style="padding:4px 9px;font-size:11px;border-color:#00ae9b;color:#5eead4;">Copiar endereço</button><button type="button" class="btn-sec" data-send-plate="1" style="padding:4px 9px;font-size:11px;border-color:#2d8cff;color:#93c5fd;">Enviar para a mesa</button></div>';
        showStatus('statusBox', true, `<b>STL gerado (endereço copiado)!</b><br/><code>${msg.path}</code>${actionBtns}<div style="margin-top:4px;">${s.triangles} triângulos · ${s.volume_mm3} mm³</div>`);
        showStatus('stlStatus', true, `<b>STL salvo (endereço copiado)!</b><br/><code>${msg.path}</code>${actionBtns}<div style="margin-top:4px;">${s.triangles} triângulos</div>`);
        attachCopyBtn('statusBox', msg.path);
        attachCopyBtn('stlStatus', msg.path);
      } else if (msg.type === 'album_data') {
        renderAlbum(msg.items, msg.folder);
      } else if (msg.type === 'album_deleted') {
        renderAlbum(msg.items, msg.folder);
        showStatus('albumStatus', true, `${msg.deleted} arquivo(s) .stl removido(s).`);
      } else if (msg.type === 'plate_send_result') {
        if (msg.fallback_copy) copyTextToClipboard(msg.fallback_copy, null);
        showStatus('albumStatus', !!msg.ok, msg.message || '');
        showStatus('statusBox', !!msg.ok, msg.message || '');
        showStatus('stlStatus', !!msg.ok, msg.message || '');
      } else if (msg.type === 'stl_inspected') {
        readyEdges = msg.sharp_edges || [];
        $('stlInfo').innerHTML = `Encontradas <b>${msg.total_sharp}</b> arestas vivas.`;
        showStatus('stlStatus', true, `Malha lida: <b>${msg.total_sharp}</b> arestas vivas.`);
      } else if (msg.type === 'prefs_saved') {
        showStatus('sliceStatus', true, `Preferências salvas! Hook: <b>${msg.prefs.slicing_enabled ? 'Ativado' : 'Desativado'}</b> · Raio: <b>${msg.prefs.slicing_radius} mm</b>`);
      } else if (msg.type === 'error') {
        showStatus('statusBox', false, `<b>Erro:</b> ${msg.message}`);
        showStatus('stlStatus', false, `<b>Erro:</b> ${msg.message}`);
      }
    });
  }

  // i18n (pt-BR / en / es)
  const I18N = {
    'pt-BR': {
      tab_prim: 'Peça na Mesa', tab_album: 'Álbum STLs', tab_slice: 'Fatiamento',
      refresh: 'Atualizar', load_stl: 'Carregar STL no 3D',
      edge: 'Aresta', face: 'Face (4)', loop: 'Cadeia (Loop)',
      all: 'Todas', sel_all: 'Selecionar todas', top: 'Topo', bottom: 'Base', vertical: 'Verticais',
      clear_sel: 'Limpar seleção', clear_mods: 'Limpar modificações', clear_workspace: 'Limpar área de trabalho', undo: 'Desfazer',
      face_mesh: 'Face',
      collapse: 'Recolher', reset_cam: 'Reset câmera',
      clear_fields: 'Limpar campos', apply_prim: 'Aplicar nas arestas selecionadas',
      apply_ready: 'Aplicar na peça (acumular)', gen_stl: 'Gerar STL',
      gen_stl_ready: 'Gerar STL arredondado', open_folder: 'Abrir pasta',
      open_folder_ready: 'Abrir pasta de saída',
      stl_ph: 'Ex.: C:\\Downloads\\suporte.stl',
      hint_prim: 'Arraste para girar · Scroll zoom · Clique na aresta (ou modo Face)',
      hint_ready: 'Carregue um STL ou peça da mesa · Arraste para girar · Clique nas arestas vivas',
    },
    en: {
      tab_prim: 'Part on Plate', tab_album: 'STL Album', tab_slice: 'Slicing',
      refresh: 'Refresh', load_stl: 'Load STL in 3D',
      edge: 'Edge', face: 'Face (4)', loop: 'Chain (Loop)',
      all: 'All', sel_all: 'Select all', top: 'Top', bottom: 'Bottom', vertical: 'Vertical',
      clear_sel: 'Clear selection', clear_mods: 'Clear edits', clear_workspace: 'Clear workspace', undo: 'Undo',
      face_mesh: 'Face',
      collapse: 'Collapse', reset_cam: 'Reset camera',
      clear_fields: 'Clear fields', apply_prim: 'Apply to selected edges',
      apply_ready: 'Apply to part (stack)', gen_stl: 'Generate STL',
      gen_stl_ready: 'Generate rounded STL', open_folder: 'Open folder',
      open_folder_ready: 'Open output folder',
      stl_ph: 'E.g.: C:\\Downloads\\bracket.stl',
      hint_prim: 'Drag to orbit · Scroll zoom · Click edge (or Face mode)',
      hint_ready: 'Load an STL or plate part · Drag to orbit · Click sharp edges',
    },
    es: {
      tab_prim: 'Pieza en Mesa', tab_album: 'Álbum STLs', tab_slice: 'Laminado',
      refresh: 'Actualizar', load_stl: 'Cargar STL en 3D',
      edge: 'Arista', face: 'Cara (4)', loop: 'Cadena (Loop)',
      all: 'Todas', sel_all: 'Seleccionar todas', top: 'Tope', bottom: 'Base', vertical: 'Verticales',
      clear_sel: 'Limpiar selección', clear_mods: 'Limpiar cambios', clear_workspace: 'Limpiar área', undo: 'Deshacer',
      face_mesh: 'Cara',
      collapse: 'Contraer', reset_cam: 'Reset cámara',
      clear_fields: 'Limpiar campos', apply_prim: 'Aplicar a aristas seleccionadas',
      apply_ready: 'Aplicar a pieza (acumular)', gen_stl: 'Generar STL',
      gen_stl_ready: 'Generar STL redondeado', open_folder: 'Abrir carpeta',
      open_folder_ready: 'Abrir carpeta de salida',
      stl_ph: 'Ej.: C:\\Downloads\\soporte.stl',
      hint_prim: 'Arrastra para girar · Scroll zoom · Clic en arista (o modo Cara)',
      hint_ready: 'Carga un STL o pieza de la mesa · Arrastra para girar · Clic en aristas',
    },
  };
  function detectDefaultLang() {
    const nav = (navigator.language || '').toLowerCase();
    if (nav.startsWith('pt')) return 'pt-BR';
    if (nav.startsWith('es')) return 'es';
    return 'en';
  }
  function setLbl(sel, text) {
    const el = document.querySelector(sel);
    if (!el) return;
    const lbl = el.querySelector('.lbl');
    if (lbl) lbl.textContent = text;
    else el.textContent = text;
  }
  function applyLanguage(lang) {
    const d = I18N[lang] || I18N['pt-BR'];
    setLbl('.tab-btn[data-tab="prim"]', d.tab_prim);
    setLbl('.tab-btn[data-tab="album"]', d.tab_album);
    setLbl('.tab-btn[data-tab="slice"]', d.tab_slice);
    setLbl('#btnRefresh', d.refresh); setLbl('#btnRefreshReady', d.refresh);
    setLbl('#btnInspectStlPrim', d.load_stl); setLbl('#btnInspectStl', d.load_stl);
    setLbl('#pickEdgeMode', d.edge); setLbl('#readyPickEdge', d.edge);
    setLbl('#pickFaceMode', d.face); setLbl('#readyPickFace', d.face_mesh); setLbl('#readyPickLoop', d.loop);
    setLbl('#tab-prim [data-sel="all"]', d.all); setLbl('#readySelAll', d.sel_all);
    setLbl('#tab-prim [data-sel="top"]', d.top); setLbl('#readySelTop', d.top);
    setLbl('#tab-prim [data-sel="bottom"]', d.bottom); setLbl('#readySelBottom', d.bottom);
    setLbl('#tab-prim [data-sel="vertical"]', d.vertical); setLbl('#readySelVertical', d.vertical);
    setLbl('#tab-prim [data-sel="clear"]', d.clear_sel); setLbl('#readySelClear', d.clear_sel);
    setLbl('#btnClearAllMods', d.clear_mods); setLbl('#btnClearReadyAllMods', d.clear_mods);
    setLbl('#btnClearPrimWorkspace', d.clear_workspace); setLbl('#btnClearReadyWorkspace', d.clear_workspace);
    setLbl('#btnUndoPrim', d.undo); setLbl('#btnUndoReady', d.undo);
    setLbl('#btnMinVertToolbar', d.collapse); setLbl('#btnMinReadyVertToolbar', d.collapse);
    const rc1 = document.querySelector('#btnResetCam span'); if (rc1) rc1.textContent = d.reset_cam;
    const rc2 = document.querySelector('#readyResetCam span'); if (rc2) rc2.textContent = d.reset_cam;
    setLbl('#btnClearPieceFields', d.clear_fields);
    setLbl('#btnApplyRule', d.apply_prim); setLbl('#btnPreviewReady', d.apply_ready);
    setLbl('#btnGenerate', d.gen_stl); setLbl('#btnBevelStl', d.gen_stl_ready);
    setLbl('#btnOpenFolder', d.open_folder); setLbl('#btnOpenReadyFolder', d.open_folder_ready);
    if ($('stlPathInputPrim')) $('stlPathInputPrim').placeholder = d.stl_ph;
    if ($('stlPathInput')) $('stlPathInput').placeholder = d.stl_ph;
    if ($('hoverLabel')) $('hoverLabel').textContent = d.hint_prim;
    if ($('readyHoverLabel')) $('readyHoverLabel').textContent = d.hint_ready;
  }
  if ($('langSelect')) {
    $('langSelect').onchange = () => {
      const lang = $('langSelect').value;
      applyLanguage(lang);
      post({ type: 'save_prefs', language: lang });
    };
  }

  renderRules(); drawScene(); post({ type: 'init' });
</script>
</body>
</html>
"""


if HAS_ORCA:
  def _tab_icon_path() -> str:
    base_dir = Path(__file__).resolve().parent
    for candidate in (base_dir / "tab_icon.svg", base_dir / "tab_icon.png", base_dir / "logo.png", base_dir / "docs" / "logo.png", base_dir / "icon.svg"):
      if candidate.is_file():
        return str(candidate)
    return ""

  class FilletPage(orca.pages.PagesPluginCapabilityBase):
    def get_name(self) -> str:
      return "OrcaFillet"

    def get_icon(self) -> str:
      return _tab_icon_path()

    def get_ui(self) -> str:
      return PAGE_HTML

    def on_message(self, data: Any) -> None:
      self.post_message(handle_ui_message(data))

  class FilletScript(orca.script.ScriptPluginCapabilityBase):
    def get_name(self) -> str:
      return "Inspecionar primitivas da mesa"

    def execute(self):
      items = list_plate_objects()
      if not items:
        return orca.ExecutionResult.success("Nenhum objeto encontrado na mesa.")
      summary = ", ".join(f"{it['name']} ({it['primitive']} {it['width']}x{it['depth']}x{it['height']}mm)" for it in items)
      return orca.ExecutionResult.success(f"Peças detectadas: {summary}")

  _HAS_SLICING = hasattr(orca, "slicing") and hasattr(orca.slicing, "SlicingPipelineCapabilityBase")
  if _HAS_SLICING:
    class CornerRoundingSlicingHook(orca.slicing.SlicingPipelineCapabilityBase):
      def get_name(self) -> str:
        return "Arredondamento vertical (beta)"

      def execute(self, ctx):
        prefs = load_prefs()
        if not prefs.get("slicing_enabled"):
          return orca.ExecutionResult.success("Hook inativo (desabilitado nas preferências).")
        step = getattr(ctx, "step", None)
        radius = float(prefs.get("slicing_radius", 2.0))
        return orca.ExecutionResult.success(f"Hook monitorado em {step} (raio alvo: {radius:g} mm).")

  @orca.plugin
  class OrcaFilletPlugin(orca.base):
    def register_capabilities(self) -> None:
      if hasattr(orca, "request_permissions"):
        out_dir = str(Path.home() / "Downloads" / "orca_arredondados")
        out_dir_slash = out_dir.rstrip("\\/") + os.sep
        out_dir_glob = out_dir_slash + "*"
        store_dir = str(_storage_dir())
        store_dir_glob = store_dir.rstrip("\\/") + os.sep + "*"
        orca_exe = _find_orcaslicer_exe()
        rw_paths = [out_dir, out_dir_slash, out_dir_glob, store_dir, store_dir_glob]
        perm_kwargs: Dict[str, Any] = {
          "fs_read": rw_paths,
          "fs_readwrite": rw_paths,
        }
        if orca_exe:
          perm_kwargs["process"] = [orca_exe]
        # Tenta chamada combinada completa; se alguma chave não existir na build, tenta versão enxuta
        try:
          orca.request_permissions(**perm_kwargs)
        except TypeError:
          try:
            minimal: Dict[str, Any] = {"fs_readwrite": [out_dir, store_dir]}
            if orca_exe:
              minimal["process"] = [orca_exe]
            orca.request_permissions(**minimal)
          except Exception:
            pass
        except Exception:
          pass
      orca.register_capability(FilletPage)
      orca.register_capability(FilletScript)
      if _HAS_SLICING:
        orca.register_capability(CornerRoundingSlicingHook)
