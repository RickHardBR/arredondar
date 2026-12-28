"""Motor de geometria pura em Python para arredondamento (fillet) e chanfro (chamfer)
por aresta individual (estilo Fusion 360) em primitivas 3D.

Suporta:
- Caixa/Cubo (`box`): 12 arestas independentes, cada uma com seu próprio raio e estilo.
- Cilindro (`cylinder`) e Disco (`disk`): borda superior e inferior independentes.
- Cone/Tronco (`cone`): borda superior e inferior independentes.

Sem dependências externas para compatibilidade total com o Python embutido do OrcaSlicer.
"""

from __future__ import annotations

from collections import Counter
import math
import struct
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

# Cada aresta conecta dois planos de face: (face_A, face_B)
# faces: 0=+X, 1=-X, 2=+Y, 3=-Y, 4=+Z (topo), 5=-Z (base)
_BOX_EDGE_FACES: Dict[str, Tuple[int, int]] = {
  "v_pp": (0, 2),
  "v_np": (1, 2),
  "v_nn": (1, 3),
  "v_pn": (0, 3),
  "t_py": (2, 4),
  "t_ny": (3, 4),
  "t_px": (0, 4),
  "t_nx": (1, 4),
  "b_py": (2, 5),
  "b_ny": (3, 5),
  "b_px": (0, 5),
  "b_nx": (1, 5),
}

# Os 8 cantos da caixa: (face_X, face_Y, face_Z, edge_XY, edge_XZ, edge_YZ)
_BOX_CORNERS = (
  (0, 2, 4, "v_pp", "t_px", "t_py"),
  (1, 2, 4, "v_np", "t_nx", "t_py"),
  (1, 3, 4, "v_nn", "t_nx", "t_ny"),
  (0, 3, 4, "v_pn", "t_px", "t_ny"),
  (0, 2, 5, "v_pp", "b_px", "b_py"),
  (1, 2, 5, "v_np", "b_nx", "b_py"),
  (1, 3, 5, "v_nn", "b_nx", "b_ny"),
  (0, 3, 5, "v_pn", "b_px", "b_ny"),
)


def _sub(a: Vec3, b: Vec3) -> Vec3:
  return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Vec3, b: Vec3) -> Vec3:
  return (
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  )


def _norm(v: Vec3) -> float:
  return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _normalize(v: Vec3) -> Vec3:
  n = _norm(v)
  if n <= 1e-12:
    return (0.0, 0.0, 0.0)
  return (v[0] / n, v[1] / n, v[2] / n)


def _is_degenerate(a: Vec3, b: Vec3, c: Vec3, eps: float = 1e-11) -> bool:
  return _norm(_cross(_sub(b, a), _sub(c, a))) <= eps


def _add_tri(tris: List[Tri], a: Vec3, b: Vec3, c: Vec3) -> None:
  if not _is_degenerate(a, b, c):
    tris.append((a, b, c))


def _dedup_sorted(values: Iterable[float], eps: float = 1e-6) -> List[float]:
  out: List[float] = []
  for v in sorted(values):
    if not out or abs(v - out[-1]) > eps:
      out.append(v)
  return out


def _axis_samples(length: float, lo_r: float, hi_r: float, segments: int) -> List[float]:
  """Gera coordenadas ordenadas em [0, length] densas apenas nas zonas de arredondamento."""
  pts: List[float] = [0.0, length]
  segs = max(2, int(segments))

  if lo_r > 1e-5:
    lo_r = min(lo_r, length * 0.495)
    for i in range(1, segs + 1):
      # Clusterização leve em direção à extremidade para curvas mais suaves
      t = i / segs
      pts.append(lo_r * t)
    pts.append(lo_r)

  if hi_r > 1e-5:
    hi_r = min(hi_r, length * 0.495)
    start = length - hi_r
    for i in range(segs):
      t = i / segs
      pts.append(start + hi_r * t)
    pts.append(start)

  return _dedup_sorted(pts)


def normalize_edge_config(
  primitive: str,
  edge_config: Optional[Dict[str, Dict[str, Any]]],
  default_radius: float = 0.0,
  default_style: str = "fillet",
  default_edges: str = "all",
) -> Dict[str, Dict[str, Any]]:
  """Converte seleção simples ou mapa por aresta em um dicionário canônico."""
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
    if default_edges == "all":
      ids = BOX_EDGE_IDS
    elif default_edges == "vertical":
      ids = ("v_pp", "v_np", "v_nn", "v_pn")
    elif default_edges == "horizontal":
      ids = ("t_py", "t_ny", "t_px", "t_nx", "b_py", "b_ny", "b_px", "b_nx")
    elif default_edges == "top":
      ids = ("t_py", "t_ny", "t_px", "t_nx")
    elif default_edges == "bottom":
      ids = ("b_py", "b_ny", "b_px", "b_nx")
    else:
      ids = BOX_EDGE_IDS
    for eid in ids:
      result[eid] = {"radius": float(default_radius), "style": style}
  else:
    if default_edges in ("all", "horizontal", "top"):
      result["top"] = {"radius": float(default_radius), "style": style}
    if default_edges in ("all", "horizontal", "bottom"):
      result["bottom"] = {"radius": float(default_radius), "style": style}
  return result


def _project_box_vertex(
  x: float,
  y: float,
  z: float,
  hx: float,
  hy: float,
  height: float,
  active_edges: List[Tuple[int, int, float, str]],
  active_corners: List[Tuple[int, int, int, float]],
) -> Vec3:
  """Projeta um vértice da superfície da caixa nas arestas/cantos ativos (POCS)."""
  # Distâncias internas a cada uma das 6 faces: [+X, -X, +Y, -Y, +Z, -Z]
  d = [
    hx - x,
    hx + x,
    hy - y,
    hy + y,
    height - z,
    z,
  ]

  # Oposto de cada face: 0<->1 (+X/-X), 2<->3 (+Y/-Y), 4<->5 (+Z/-Z)
  opp = (1, 0, 3, 2, 5, 4)

  # 1. Resolve primeiro os cantos esféricos (3 arestas de fillet) em passe único,
  # evitando dupla deformação pelas projeções 2D das arestas do mesmo canto.
  handled_corner_faces = set()
  for fa, fb, fc, r in active_corners:
    da, db, dc = d[fa], d[fb], d[fc]
    if da < r and db < r and dc < r:
      oa, ob, oc = r - da, r - db, r - dc
      m = max(oa, ob, oc)
      dist = math.sqrt(oa * oa + ob * ob + oc * oc)
      if dist > m + 1e-9:
        sc = m / dist
        new_da = r - oa * sc
        new_db = r - ob * sc
        new_dc = r - oc * sc
        d[fa] = new_da
        d[opp[fa]] -= (new_da - da)
        d[fb] = new_db
        d[opp[fb]] -= (new_db - db)
        d[fc] = new_dc
        d[opp[fc]] -= (new_dc - dc)
      handled_corner_faces.add((fa, fb))
      handled_corner_faces.add((fb, fa))
      handled_corner_faces.add((fa, fc))
      handled_corner_faces.add((fc, fa))
      handled_corner_faces.add((fb, fc))
      handled_corner_faces.add((fc, fb))

  # 2. Aplica projeção 2D de forma não-sequencial (a partir das distâncias originais),
  # evitando dupla deformação e criando encontro em esquadria (45°) nos cantos de 2 arestas
  d_orig = list(d)
  req_delta = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
  for fa, fb, r, style in active_edges:
    if (fa, fb) in handled_corner_faces:
      continue
    da = d_orig[fa]
    db = d_orig[fb]
    if da < r and db < r:
      oa = r - da
      ob = r - db
      m = oa if oa >= ob else ob
      if style == "chamfer":
        s = oa + ob
        if s > m + 1e-9:
          sc = m / s
          new_da = r - oa * sc
          new_db = r - ob * sc
          if new_da - da > req_delta[fa]:
            req_delta[fa] = new_da - da
          if new_db - db > req_delta[fb]:
            req_delta[fb] = new_db - db
      else:
        dist = math.sqrt(oa * oa + ob * ob)
        if dist > m + 1e-9:
          sc = m / dist
          new_da = r - oa * sc
          new_db = r - ob * sc
          if new_da - da > req_delta[fa]:
            req_delta[fa] = new_da - da
          if new_db - db > req_delta[fb]:
            req_delta[fb] = new_db - db

  for f in range(6):
    if req_delta[f] > 0.0:
      d[f] += req_delta[f]
      d[opp[f]] -= req_delta[f]

  # Reconstrói (x, y, z) preservando a coordenada média entre faces opostas
  nx = 0.5 * ((hx - d[0]) + (d[1] - hx))
  ny = 0.5 * ((hy - d[2]) + (d[3] - hy))
  nz = 0.5 * ((height - d[4]) + d[5])
  return (nx, ny, nz)


def generate_rounded_box(
  width: float,
  depth: float,
  height: float,
  radius: float = 0.0,
  style: str = "fillet",
  edges: str = "all",
  segments: int = 8,
  center_z: bool = False,
  edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  """Gera uma caixa/cubo com regras independentes para cada uma das 12 arestas."""
  if width <= 0 or depth <= 0 or height <= 0:
    raise ValueError("As dimensões da caixa devem ser maiores que zero.")

  cfg = normalize_edge_config("box", edge_config, radius, style, edges)
  hx = width * 0.5
  hy = depth * 0.5
  z_shift = -height * 0.5 if center_z else 0.0

  # Limita cada raio para nunca colapsar faces opostas
  max_r_for_face = [width * 0.495, width * 0.495, depth * 0.495, depth * 0.495, height * 0.495, height * 0.495]
  active_edges: List[Tuple[int, int, float, str]] = []
  clamped_map: Dict[str, Tuple[float, str]] = {}

  # Raio máximo que precisa de subdivisão em cada extremidade de eixo
  lo_x = hi_x = lo_y = hi_y = lo_z = hi_z = 0.0

  for eid in BOX_EDGE_IDS:
    spec = cfg.get(eid)
    if not spec:
      continue
    fa, fb = _BOX_EDGE_FACES[eid]
    r_lim = min(max_r_for_face[fa], max_r_for_face[fb])
    r = min(max(0.0, float(spec["radius"])), r_lim)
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

  # Cantos esféricos quando as 3 arestas adjacentes são fillet de mesmo raio
  active_corners: List[Tuple[int, int, int, float]] = []
  for fx, fy, fz, exy, exz, eyz in _BOX_CORNERS:
    s1 = clamped_map.get(exy)
    s2 = clamped_map.get(exz)
    s3 = clamped_map.get(eyz)
    if s1 and s2 and s3 and s1[1] == "fillet" and s2[1] == "fillet" and s3[1] == "fillet":
      rs = (s1[0], s2[0], s3[0])
      if max(rs) - min(rs) <= 0.15:
        active_corners.append((fx, fy, fz, min(rs)))

  # Se todas as arestas ativas são chanfro, 1 segmento por faixa basta; senão usa `segments`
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
  nx_max = len(xs) - 1
  ny_max = len(ys) - 1
  nz_max = len(zs) - 1

  def get_pt(ix: int, iy: int, iz: int) -> Vec3:
    key = (ix, iy, iz)
    pt = cache.get(key)
    if pt is None:
      px, py, pz = _project_box_vertex(xs[ix], ys[iy], zs[iz], hx, hy, height, active_edges, active_corners)
      pt = (px, py, pz + z_shift)
      cache[key] = pt
    return pt

  tris: List[Tri] = []

  def emit_quad(a: Vec3, b: Vec3, c: Vec3, d: Vec3, _flip: bool = False) -> None:
    min1 = min(_norm(_cross(_sub(b, a), _sub(c, a))), _norm(_cross(_sub(c, a), _sub(d, a))))
    min2 = min(_norm(_cross(_sub(b, a), _sub(d, a))), _norm(_cross(_sub(c, b), _sub(d, b))))
    if min2 > min1:
      _add_tri(tris, a, b, d)
      _add_tri(tris, b, c, d)
    else:
      _add_tri(tris, a, b, c)
      _add_tri(tris, a, c, d)

  # Face +Z (topo, normal +Z)
  for ix in range(nx_max):
    for iy in range(ny_max):
      flip = (ix == nx_max - 1 and iy == 0) or (ix == 0 and iy == ny_max - 1)
      emit_quad(
        get_pt(ix, iy, nz_max),
        get_pt(ix + 1, iy, nz_max),
        get_pt(ix + 1, iy + 1, nz_max),
        get_pt(ix, iy + 1, nz_max),
        flip,
      )

  # Face -Z (base, normal -Z)
  for ix in range(nx_max):
    for iy in range(ny_max):
      flip = (ix == nx_max - 1 and iy == 0) or (ix == 0 and iy == ny_max - 1)
      emit_quad(
        get_pt(ix, iy, 0),
        get_pt(ix, iy + 1, 0),
        get_pt(ix + 1, iy + 1, 0),
        get_pt(ix + 1, iy, 0),
        flip,
      )

  # Face +X (direita, normal +X)
  for iy in range(ny_max):
    for iz in range(nz_max):
      flip = (iy == ny_max - 1 and iz == 0) or (iy == 0 and iz == nz_max - 1)
      emit_quad(
        get_pt(nx_max, iy, iz),
        get_pt(nx_max, iy + 1, iz),
        get_pt(nx_max, iy + 1, iz + 1),
        get_pt(nx_max, iy, iz + 1),
        flip,
      )

  # Face -X (esquerda, normal -X)
  for iy in range(ny_max):
    for iz in range(nz_max):
      flip = (iy == ny_max - 1 and iz == 0) or (iy == 0 and iz == nz_max - 1)
      emit_quad(
        get_pt(0, iy, iz),
        get_pt(0, iy, iz + 1),
        get_pt(0, iy + 1, iz + 1),
        get_pt(0, iy + 1, iz),
        flip,
      )

  # Face +Y (trás, normal +Y)
  for ix in range(nx_max):
    for iz in range(nz_max):
      flip = (ix == nx_max - 1 and iz == 0) or (ix == 0 and iz == nz_max - 1)
      emit_quad(
        get_pt(ix, ny_max, iz),
        get_pt(ix, ny_max, iz + 1),
        get_pt(ix + 1, ny_max, iz + 1),
        get_pt(ix + 1, ny_max, iz),
        flip,
      )

  # Face -Y (frente, normal -Y)
  for ix in range(nx_max):
    for iz in range(nz_max):
      flip = (ix == nx_max - 1 and iz == 0) or (ix == 0 and iz == nz_max - 1)
      emit_quad(
        get_pt(ix, 0, iz),
        get_pt(ix + 1, 0, iz),
        get_pt(ix + 1, 0, iz + 1),
        get_pt(ix, 0, iz + 1),
        flip,
      )

  return tris


def _profile_offset_samples_per_end(
  r_bottom: float,
  style_bottom: str,
  r_top: float,
  style_top: str,
  height: float,
  segments: int,
) -> List[Tuple[float, float]]:
  """Retorna pares (z, inset) de baixo (z=0) até o topo (z=height)."""
  samples: List[Tuple[float, float]] = []

  if r_bottom > 0.0:
    segs_b = 1 if style_bottom == "chamfer" else max(2, int(segments))
    for i in range(segs_b + 1):
      if style_bottom == "chamfer":
        z = r_bottom * i
        inset = r_bottom * (1.0 - i)
      else:
        angle = (math.pi * 0.5) * (i / segs_b)
        z = r_bottom * (1.0 - math.cos(angle))
        inset = r_bottom * (1.0 - math.sin(angle))
      samples.append((z, inset))
  else:
    samples.append((0.0, 0.0))

  z_top_start = height - r_top
  if z_top_start > samples[-1][0] + 1e-9:
    samples.append((z_top_start, 0.0))

  if r_top > 0.0:
    segs_t = 1 if style_top == "chamfer" else max(2, int(segments))
    for i in range(1, segs_t + 1):
      if style_top == "chamfer":
        z = z_top_start + r_top * i
        inset = r_top * i
      else:
        angle = (math.pi * 0.5) * (i / segs_t)
        z = z_top_start + r_top * math.sin(angle)
        inset = r_top * (1.0 - math.cos(angle))
      samples.append((z, inset))
  elif height > samples[-1][0] + 1e-9:
    samples.append((height, 0.0))

  return samples


def _revolve_profile(
  profile: Sequence[Tuple[float, float]],
  radial_segments: int,
  z_shift: float = 0.0,
) -> List[Tri]:
  segs = max(8, int(radial_segments))
  angles = [(2.0 * math.pi * i) / segs for i in range(segs)]
  rings: List[List[Vec3]] = []

  for r, z in profile:
    rr = max(0.0, float(r))
    zz = float(z) + z_shift
    rings.append([(rr * math.cos(a), rr * math.sin(a), zz) for a in angles])

  tris: List[Tri] = []
  for ri in range(len(rings) - 1):
    r0 = rings[ri]
    r1 = rings[ri + 1]
    for i in range(segs):
      j = (i + 1) % segs
      _add_tri(tris, r0[i], r0[j], r1[j])
      _add_tri(tris, r0[i], r1[j], r1[i])

  first_r, first_z = profile[0]
  if first_r > 1e-6:
    center_b: Vec3 = (0.0, 0.0, first_z + z_shift)
    ring_b = rings[0]
    for i in range(segs):
      j = (i + 1) % segs
      _add_tri(tris, center_b, ring_b[j], ring_b[i])

  last_r, last_z = profile[-1]
  if last_r > 1e-6:
    center_t: Vec3 = (0.0, 0.0, last_z + z_shift)
    ring_t = rings[-1]
    for i in range(segs):
      j = (i + 1) % segs
      _add_tri(tris, center_t, ring_t[i], ring_t[j])

  return tris


def generate_rounded_cylinder(
  diameter: float,
  height: float,
  radius: float = 0.0,
  style: str = "fillet",
  edges: str = "all",
  segments: int = 8,
  radial_segments: int = 64,
  center_z: bool = False,
  edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  if diameter <= 0 or height <= 0:
    raise ValueError("Diâmetro e altura devem ser maiores que zero.")

  cfg = normalize_edge_config("cylinder", edge_config, radius, style, edges)
  outer_r = diameter * 0.5
  top_spec = cfg.get("top")
  bot_spec = cfg.get("bottom")

  r_t = float(top_spec["radius"]) if top_spec else 0.0
  st_t = str(top_spec["style"]) if top_spec else "fillet"
  r_b = float(bot_spec["radius"]) if bot_spec else 0.0
  st_b = str(bot_spec["style"]) if bot_spec else "fillet"

  r_max_xy = outer_r * 0.99
  r_b = min(max(0.0, r_b), r_max_xy, height * 0.98)
  r_t = min(max(0.0, r_t), r_max_xy, height * 0.98)
  if r_b + r_t > height * 0.99:
    sc = (height * 0.99) / (r_b + r_t)
    r_b *= sc
    r_t *= sc

  z_samples = _profile_offset_samples_per_end(r_b, st_b, r_t, st_t, height, segments)
  profile = [(max(0.0, outer_r - inset), z) for z, inset in z_samples]
  z_shift = -height * 0.5 if center_z else 0.0
  return _revolve_profile(profile, radial_segments=radial_segments, z_shift=z_shift)


def generate_rounded_cone(
  diameter_bottom: float,
  diameter_top: float,
  height: float,
  radius: float = 0.0,
  style: str = "fillet",
  edges: str = "all",
  segments: int = 8,
  radial_segments: int = 64,
  center_z: bool = False,
  edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  if diameter_bottom <= 0 or height <= 0 or diameter_top < 0:
    raise ValueError("Dimensões inválidas para o cone.")

  cfg = normalize_edge_config("cone", edge_config, radius, style, edges)
  rb = diameter_bottom * 0.5
  rt = diameter_top * 0.5
  top_spec = cfg.get("top")
  bot_spec = cfg.get("bottom")

  r_b = min(max(0.0, float(bot_spec["radius"])), rb * 0.85, height * 0.45) if bot_spec else 0.0
  st_b = str(bot_spec["style"]) if bot_spec else "fillet"
  r_t = min(max(0.0, float(top_spec["radius"])), rt * 0.85, height * 0.45) if (top_spec and rt > 1e-4) else 0.0
  st_t = str(top_spec["style"]) if top_spec else "fillet"

  def cone_r_at(z: float) -> float:
    t = max(0.0, min(1.0, z / height))
    return rb + (rt - rb) * t

  profile: List[Tuple[float, float]] = []
  if r_b > 0.0:
    segs_b = 1 if st_b == "chamfer" else max(2, int(segments))
    for i in range(segs_b + 1):
      if st_b == "chamfer":
        z = r_b * i
        r_val = rb - r_b * (1.0 - i)
        if i == 1:
          r_val = cone_r_at(z)
      else:
        angle = (math.pi * 0.5) * (i / segs_b)
        z = r_b * (1.0 - math.cos(angle))
        inset = r_b * (1.0 - math.sin(angle))
        r_val = cone_r_at(z) - inset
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
        angle = (math.pi * 0.5) * (i / segs_t)
        z = z_top_start + r_t * math.sin(angle)
        inset = r_t * (1.0 - math.cos(angle))
        r_val = max(0.0, cone_r_at(z) - inset)
      profile.append((r_val, z))
  elif height > profile[-1][1] + 1e-9:
    profile.append((rt, height))

  z_shift = -height * 0.5 if center_z else 0.0
  return _revolve_profile(profile, radial_segments=radial_segments, z_shift=z_shift)


def generate_rounded_tube(
  outer_diameter: float,
  inner_diameter: float,
  height: float,
  radius: float = 0.0,
  style: str = "fillet",
  edges: str = "all",
  segments: int = 8,
  radial_segments: int = 64,
  center_z: bool = False,
  edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  """Gera um tubo (cilindro oco) com 4 bordas independentes:
  `top_outer`, `top_inner`, `bottom_outer`, `bottom_inner`.
  """
  if outer_diameter <= 0 or inner_diameter <= 0 or height <= 0:
    raise ValueError("Diâmetros e altura do tubo devem ser maiores que zero.")
  if inner_diameter >= outer_diameter:
    raise ValueError("O diâmetro interno deve ser menor que o externo.")

  ro = outer_diameter * 0.5
  ri = inner_diameter * 0.5
  wall = ro - ri
  max_r = min(wall * 0.48, height * 0.48)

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

  # Constrói o contorno fechado 2D (r, z) no plano RZ em sentido CCW
  loop: List[Tuple[float, float]] = []

  def _add_pt(r_val: float, z_val: float) -> None:
    if not loop or math.hypot(r_val - loop[-1][0], z_val - loop[-1][1]) > 1e-6:
      loop.append((r_val, z_val))

  # 1. Base externa (da direita para baixo-esquerda)
  if r_bo > 0:
    segs = 1 if st_bo == "chamfer" else max(2, int(segments))
    for i in range(segs + 1):
      if st_bo == "chamfer":
        _add_pt(ro - r_bo * (1.0 - i), r_bo * i)
      else:
        a = (math.pi * 0.5) * (i / segs)
        _add_pt(ro - r_bo * (1.0 - math.sin(a)), r_bo * (1.0 - math.cos(a)))
  else:
    _add_pt(ro, 0.0)

  # 2. Parede externa -> topo externo
  if r_to > 0:
    segs = 1 if st_to == "chamfer" else max(2, int(segments))
    for i in range(segs + 1):
      if st_to == "chamfer":
        _add_pt(ro - r_to * i, height - r_to * (1.0 - i))
      else:
        a = (math.pi * 0.5) * (i / segs)
        _add_pt(ro - r_to * (1.0 - math.cos(a)), height - r_to * (1.0 - math.sin(a)))
  else:
    _add_pt(ro, height)

  # 3. Topo interno -> parede interna
  if r_ti > 0:
    segs = 1 if st_ti == "chamfer" else max(2, int(segments))
    for i in range(segs + 1):
      if st_ti == "chamfer":
        _add_pt(ri + r_ti * (1.0 - i), height - r_ti * i)
      else:
        a = (math.pi * 0.5) * (i / segs)
        _add_pt(ri + r_ti * (1.0 - math.sin(a)), height - r_ti * (1.0 - math.cos(a)))
  else:
    _add_pt(ri, height)

  # 4. Base interna
  if r_bi > 0:
    segs = 1 if st_bi == "chamfer" else max(2, int(segments))
    for i in range(segs + 1):
      if st_bi == "chamfer":
        _add_pt(ri + r_bi * i, r_bi * (1.0 - i))
      else:
        a = (math.pi * 0.5) * (i / segs)
        _add_pt(ri + r_bi * (1.0 - math.cos(a)), r_bi * (1.0 - math.sin(a)))
  else:
    _add_pt(ri, 0.0)

  if len(loop) > 1 and math.hypot(loop[0][0] - loop[-1][0], loop[0][1] - loop[-1][1]) < 1e-6:
    loop.pop()

  n_prof = len(loop)
  r_segs = max(12, int(radial_segments))
  angles = [(2.0 * math.pi * i) / r_segs for i in range(r_segs)]
  z_shift = -height * 0.5 if center_z else 0.0
  rings = [
    [(r * math.cos(a), r * math.sin(a), z + z_shift) for a in angles]
    for r, z in loop
  ]

  tris: List[Tri] = []
  for pi in range(n_prof):
    r0 = rings[pi]
    r1 = rings[(pi + 1) % n_prof]
    for i in range(r_segs):
      j = (i + 1) % r_segs
      _add_tri(tris, r0[i], r0[j], r1[j])
      _add_tri(tris, r0[i], r1[j], r1[i])
  return tris


def generate_rounded_prism(
  diameter: float,
  height: float,
  sides: int = 6,
  radius: float = 0.0,
  style: str = "fillet",
  edges: str = "all",
  segments: int = 8,
  center_z: bool = False,
  edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  """Gera um prisma regular de N lados (ex.: hexágono/octógono) com bordas arredondadas."""
  if diameter <= 0 or height <= 0:
    raise ValueError("Diâmetro e altura do prisma devem ser maiores que zero.")
  n_sides = max(3, min(32, int(sides)))
  cfg = normalize_edge_config("cylinder", edge_config, radius, style, edges)
  outer_r = diameter * 0.5
  top_spec, bot_spec = cfg.get("top"), cfg.get("bottom")
  r_t = float(top_spec["radius"]) if top_spec else 0.0
  st_t = str(top_spec["style"]) if top_spec else "fillet"
  r_b = float(bot_spec["radius"]) if bot_spec else 0.0
  st_b = str(bot_spec["style"]) if bot_spec else "fillet"
  r_b = min(max(0.0, r_b), outer_r * 0.85, height * 0.48)
  r_t = min(max(0.0, r_t), outer_r * 0.85, height * 0.48)

  z_samples = _profile_offset_samples_per_end(r_b, st_b, r_t, st_t, height, segments)
  profile = [(max(0.0, outer_r - inset), z) for z, inset in z_samples]
  z_shift = -height * 0.5 if center_z else 0.0
  angles = [(2.0 * math.pi * i) / n_sides for i in range(n_sides)]
  rings = [
    [(max(0.0, float(r)) * math.cos(a), max(0.0, float(r)) * math.sin(a), float(z) + z_shift) for a in angles]
    for r, z in profile
  ]

  tris: List[Tri] = []
  for ri in range(len(rings) - 1):
    r0, r1 = rings[ri], rings[ri + 1]
    for i in range(n_sides):
      j = (i + 1) % n_sides
      _add_tri(tris, r0[i], r0[j], r1[j])
      _add_tri(tris, r0[i], r1[j], r1[i])

  first_r, first_z = profile[0]
  if first_r > 1e-6:
    cb: Vec3 = (0.0, 0.0, first_z + z_shift)
    for i in range(n_sides):
      _add_tri(tris, cb, rings[0][(i + 1) % n_sides], rings[0][i])

  last_r, last_z = profile[-1]
  if last_r > 1e-6:
    ct: Vec3 = (0.0, 0.0, last_z + z_shift)
    for i in range(n_sides):
      _add_tri(tris, ct, rings[-1][i], rings[-1][(i + 1) % n_sides])
  return tris


def generate_rounded_pyramid(
  width: float,
  depth: float,
  height: float,
  top_scale: float = 0.0,
  radius: float = 0.0,
  style: str = "fillet",
  edges: str = "all",
  segments: int = 8,
  center_z: bool = False,
  edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Tri]:
  """Gera uma pirâmide (ou tronco de pirâmide) de base retangular com bordas arredondadas."""
  if width <= 0 or depth <= 0 or height <= 0:
    raise ValueError("Dimensões da pirâmide devem ser maiores que zero.")
  ts = max(0.0, min(1.0, float(top_scale)))
  cfg = normalize_edge_config("cone", edge_config, radius, style, edges)
  top_spec, bot_spec = cfg.get("top"), cfg.get("bottom")
  r_b = min(max(0.0, float(bot_spec["radius"])), min(width, depth) * 0.4, height * 0.45) if bot_spec else 0.0
  st_b = str(bot_spec["style"]) if bot_spec else "fillet"
  r_t = min(max(0.0, float(top_spec["radius"])), min(width, depth) * max(ts, 0.05) * 0.4, height * 0.45) if (top_spec and ts > 0.05) else 0.0
  st_t = str(top_spec["style"]) if top_spec else "fillet"

  def scale_at(z: float) -> float:
    return 1.0 + (ts - 1.0) * max(0.0, min(1.0, z / height))

  z_samples = _profile_offset_samples_per_end(r_b, st_b, r_t, st_t, height, segments)
  z_shift = -height * 0.5 if center_z else 0.0
  rings: List[List[Vec3]] = []
  for z, inset in z_samples:
    sc = scale_at(z)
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
  for i in range(4):
    _add_tri(tris, cb, rings[0][(i + 1) % 4], rings[0][i])

  ct: Vec3 = (0.0, 0.0, height + z_shift)
  for i in range(4):
    _add_tri(tris, ct, rings[-1][i], rings[-1][(i + 1) % 4])
  return tris


def read_stl_triangles(path: str | Path) -> List[Tri]:
  """Lê triângulos de um arquivo STL binário ou ASCII."""
  data = Path(path).read_bytes()
  if len(data) >= 84:
    (tri_count,) = struct.unpack("<I", data[80:84])
    if 84 + tri_count * 50 == len(data):
      tris: List[Tri] = []
      offset = 84
      for _ in range(tri_count):
        vals = struct.unpack_from("<12fH", data, offset)
        offset += 50
        tris.append((
          (vals[3], vals[4], vals[5]),
          (vals[6], vals[7], vals[8]),
          (vals[9], vals[10], vals[11]),
        ))
      return tris

  text = data.decode("utf-8", errors="ignore")
  tris_ascii: List[Tri] = []
  verts: List[Vec3] = []
  for line in text.splitlines():
    parts = line.strip().split()
    if len(parts) == 4 and parts[0].lower() == "vertex":
      verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
      if len(verts) == 3:
        tris_ascii.append((verts[0], verts[1], verts[2]))
        verts = []
  return tris_ascii


def detect_sharp_edges(tris: Sequence[Tri], angle_deg: float = 35.0, precision: int = 3) -> List[Dict[str, Any]]:
  """Detecta arestas vivas (ângulo diedral >= `angle_deg`) em qualquer malha STL."""
  cos_thresh = math.cos(math.radians(angle_deg))

  def vkey(v: Vec3) -> Tuple[float, float, float]:
    return (round(v[0], precision), round(v[1], precision), round(v[2], precision))

  edge_normals: Dict[Tuple[Tuple[float, float, float], Tuple[float, float, float]], List[Tuple[Vec3, Vec3, Vec3]]] = {}
  for a, b, c in tris:
    n = _normalize(_cross(_sub(b, a), _sub(c, a)))
    if _norm(n) < 0.5:
      continue
    pts = [(a, vkey(a)), (b, vkey(b)), (c, vkey(c))]
    for i in range(3):
      pa, ka = pts[i]
      pb, kb = pts[(i + 1) % 3]
      if ka == kb:
        continue
      ekey = (ka, kb) if ka <= kb else (kb, ka)
      edge_normals.setdefault(ekey, []).append((n, pa, pb))

  sharp: List[Dict[str, Any]] = []
  idx = 0
  for entries in edge_normals.values():
    if len(entries) != 2:
      continue
    n1, pa, pb = entries[0]
    n2 = entries[1][0]
    dot = n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2]
    if dot <= cos_thresh:
      length = _norm(_sub(pb, pa))
      sharp.append({
        "id": f"e_{idx}",
        "p0": [round(pa[0], 6), round(pa[1], 6), round(pa[2], 6)],
        "p1": [round(pb[0], 6), round(pb[1], 6), round(pb[2], 6)],
        "length": round(length, 3),
        "n1": [round(n1[0], 6), round(n1[1], 6), round(n1[2], 6)],
        "n2": [round(n2[0], 6), round(n2[1], 6), round(n2[2], 6)],
      })
      idx += 1
  return sharp


def bevel_mesh_vertices(
  tris: Sequence[Tri],
  selected_edges: Sequence[Dict[str, Any]],
  distance: float = 1.0,
  precision: int = 3,
) -> List[Tri]:
  """Aplica chanfro suave nos vértices pertencentes às arestas vivas selecionadas."""
  if not selected_edges or distance <= 0:
    return list(tris)

  def vkey(v: Sequence[float]) -> Tuple[float, float, float]:
    return (round(float(v[0]), precision), round(float(v[1]), precision), round(float(v[2]), precision))

  shifts: Dict[Tuple[float, float, float], List[float]] = {}
  counts: Dict[Tuple[float, float, float], int] = {}
  for edge in selected_edges:
    n1 = edge.get("n1", [0, 0, 0])
    n2 = edge.get("n2", [0, 0, 0])
    avg = _normalize((n1[0] + n2[0], n1[1] + n2[1], n1[2] + n2[2]))
    for pt_key in (vkey(edge["p0"]), vkey(edge["p1"])):
      acc = shifts.setdefault(pt_key, [0.0, 0.0, 0.0])
      acc[0] -= avg[0] * distance
      acc[1] -= avg[1] * distance
      acc[2] -= avg[2] * distance
      counts[pt_key] = counts.get(pt_key, 0) + 1

  out: List[Tri] = []
  for a, b, c in tris:
    moved: List[Vec3] = []
    for v in (a, b, c):
      k = vkey(v)
      if k in counts:
        cnt = counts[k]
        s = shifts[k]
        moved.append((v[0] + s[0] / cnt, v[1] + s[1] / cnt, v[2] + s[2] / cnt))
      else:
        moved.append(v)
    _add_tri(out, moved[0], moved[1], moved[2])
  return out


def group_edge_loops(sharp_edges: Sequence[Dict[str, Any]], precision: int = 3) -> Dict[str, int]:
  """Agrupa arestas vivas conectadas em cadeias contínuas (edge loops) usando union-find.

  Retorna um dicionário `{edge_id: loop_id}` para seleção em 1 clique no viewport 3D.
  """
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

  def vkey(pt: Sequence[float]) -> Tuple[float, float, float]:
    return (round(float(pt[0]), precision), round(float(pt[1]), precision), round(float(pt[2]), precision))

  # Agrupa arestas que compartilham vértice E têm direção colinear ou fazem parte de borda planar
  by_vertex: Dict[Tuple[float, float, float], List[int]] = {}
  for idx, edge in enumerate(sharp_edges):
    by_vertex.setdefault(vkey(edge["p0"]), []).append(idx)
    by_vertex.setdefault(vkey(edge["p1"]), []).append(idx)

  for edges_at_v in by_vertex.values():
    if len(edges_at_v) == 2:
      union(edges_at_v[0], edges_at_v[1])
    elif len(edges_at_v) > 2:
      # Em cantos de caixa (3+ arestas), une pares que compartilham uma face normal parecida
      for i in range(len(edges_at_v)):
        ei = sharp_edges[edges_at_v[i]]
        for j in range(i + 1, len(edges_at_v)):
          ej = sharp_edges[edges_at_v[j]]
          if abs(ei["p0"][2] - ei["p1"][2]) < 1e-3 and abs(ej["p0"][2] - ej["p1"][2]) < 1e-3:
            if abs(ei["p0"][2] - ej["p0"][2]) < 1e-2:
              union(edges_at_v[i], edges_at_v[j])

  root_to_id: Dict[int, int] = {}
  result: Dict[str, int] = {}
  for idx, edge in enumerate(sharp_edges):
    r = find(idx)
    if r not in root_to_id:
      root_to_id[r] = len(root_to_id)
    result[str(edge["id"])] = root_to_id[r]
  return result


def _dot(a: Vec3, b: Vec3) -> float:
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _add(a: Vec3, b: Vec3) -> Vec3:
  return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a: Vec3, s: float) -> Vec3:
  return (a[0] * s, a[1] * s, a[2] * s)


def build_edge_cutter_tris(
  edge: Dict[str, Any],
  distance: float,
  style: str = "fillet",
  segments: int = 12,
  extend_ends: float = 0.0,
  outward_eps: float = 0.06,
  trim_start: float = 0.0,
  trim_end: float = 0.0,
  extend_start: Optional[float] = None,
  extend_end: Optional[float] = None,
) -> Optional[List[Tri]]:
  """Gera um sólido cortador fechado (watertight, volume positivo) ao longo de uma
  aresta convexa `edge` (`p0`, `p1`, `n1`, `n2`) para subtração booleana exata via `manifold3d`.
  """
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

  # Bissetriz externa entre as normais das duas faces
  bis_sum = _add(n1, n2)
  if _norm(bis_sum) < 1e-4:
    return None
  u_out = _normalize(bis_sum)

  # Vetores tangentes entrando em cada face (perpendiculares à aresta)
  t1 = _normalize(_cross(e_dir, n1))
  if _dot(t1, n2) > 0:
    t1 = _scale(t1, -1.0)
  t2 = _normalize(_cross(e_dir, n2))
  if _dot(t2, n1) > 0:
    t2 = _scale(t2, -1.0)

  # Só gera cortador para arestas convexas (t1 aponta para trás de n2)
  if _dot(t1, n2) >= -1e-4:
    return None

  # Ângulo entre normais externas `alpha` -> ângulo diedral interno `theta = pi - alpha`
  cos_a = max(-0.9999, min(0.9999, _dot(n1, n2)))
  alpha = math.acos(cos_a)
  theta = math.pi - alpha
  half = theta * 0.5
  sin_h = math.sin(half)
  tan_h = math.tan(half)
  if sin_h < 0.08 or tan_h < 0.08:
    return None

  # Base ortonormal 2D no plano perpendicular à aresta
  b1 = u_out
  b2 = _normalize(_cross(e_dir, b1))

  def to2d(v: Vec3) -> Tuple[float, float]:
    return (_dot(v, b1), _dot(v, b2))

  def from2d(u: float, w: float, z_pos: Vec3) -> Vec3:
    return _add(z_pos, _add(_scale(b1, u), _scale(b2, w)))

  # Monta perfil 2D no plano (b1, b2)
  eps = max(0.02, float(outward_eps))
  if style == "chamfer":
    d_tan = float(distance)
    t1_3 = _scale(t1, d_tan)
    t2_3 = _scale(t2, d_tan)
    o1_3 = _add(t1_3, _scale(n1, eps))
    o2_3 = _add(t2_3, _scale(n2, eps))
    apex_3 = _scale(u_out, (eps / sin_h) + eps)
    poly_2d = [to2d(o1_3), to2d(apex_3), to2d(o2_3), to2d(t2_3), to2d(t1_3)]
  else:
    r = float(distance)
    d_tan = r / tan_h
    d_cen = r / sin_h
    c_3 = _scale(u_out, -d_cen)
    t1_3 = _scale(t1, d_tan)
    t2_3 = _scale(t2, d_tan)
    o1_3 = _add(t1_3, _scale(n1, eps))
    o2_3 = _add(t2_3, _scale(n2, eps))
    apex_3 = _scale(u_out, (eps / sin_h) + eps)

    c2 = to2d(c_3)
    v1 = to2d(_sub(t1_3, c_3))
    v2 = to2d(_sub(t2_3, c_3))
    a1 = math.atan2(v1[1], v1[0])
    a2 = math.atan2(v2[1], v2[0])
    # Diferença angular pelo arco mais curto (passando pelo lado externo +b1)
    da = (a1 - a2 + math.pi) % (2.0 * math.pi) - math.pi
    segs = max(4, min(32, int(segments)))
    arc_pts = [
      (c2[0] + r * math.cos(a2 + da * (i / segs)), c2[1] + r * math.sin(a2 + da * (i / segs)))
      for i in range(segs + 1)
    ]
    poly_2d = [to2d(o1_3), to2d(apex_3), to2d(o2_3)] + arc_pts

  # Remove pontos consecutivos duplicados
  clean: List[Tuple[float, float]] = []
  for pt in poly_2d:
    if not clean or math.hypot(pt[0] - clean[-1][0], pt[1] - clean[-1][1]) > 1e-6:
      clean.append(pt)
  if len(clean) > 2 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) <= 1e-6:
    clean.pop()
  if len(clean) < 3:
    return None

  # Garante orientação CCW do polígono 2D
  area2 = sum(
    clean[i][0] * clean[(i + 1) % len(clean)][1] - clean[(i + 1) % len(clean)][0] * clean[i][1]
    for i in range(len(clean))
  )
  if abs(area2) < 1e-9:
    return None
  if area2 < 0:
    clean.reverse()

  ts = max(0.0, float(trim_start))
  te = max(0.0, float(trim_end))
  ext0 = float(extend_ends) if extend_start is None else float(extend_start)
  ext1 = float(extend_ends) if extend_end is None else float(extend_end)
  d0 = ts if ts > 0.0 else -ext0
  d1 = te if te > 0.0 else -ext1
  if d0 + d1 >= length - 0.05:
    return None
  s0 = _add(p0, _scale(e_dir, d0))
  s1 = _add(p1, _scale(e_dir, -d1))
  ring0 = [from2d(u, w, s0) for u, w in clean]
  ring1 = [from2d(u, w, s1) for u, w in clean]
  n = len(clean)

  tris: List[Tri] = []
  for i in range(n):
    j = (i + 1) % n
    _add_tri(tris, ring0[i], ring0[j], ring1[j])
    _add_tri(tris, ring0[i], ring1[j], ring1[i])

  # Tampas trianguladas em leque
  c0 = (sum(v[0] for v in ring0) / n, sum(v[1] for v in ring0) / n, sum(v[2] for v in ring0) / n)
  c1 = (sum(v[0] for v in ring1) / n, sum(v[1] for v in ring1) / n, sum(v[2] for v in ring1) / n)
  for i in range(n):
    j = (i + 1) % n
    _add_tri(tris, c0, ring0[j], ring0[i])
    _add_tri(tris, c1, ring1[i], ring1[j])

  # Garante volume assinalado positivo (normais para fora)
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
        idx = len(verts)
        vmap[k] = idx
        verts.append(v)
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
  vp = mesh.vert_properties
  tv = mesh.tri_verts
  tris: List[Tri] = []
  for f in tv:
    a, b, c = vp[int(f[0])], vp[int(f[1])], vp[int(f[2])]
    _add_tri(
      tris,
      (float(a[0]), float(a[1]), float(a[2])),
      (float(b[0]), float(b[1]), float(b[2])),
      (float(c[0]), float(c[1]), float(c[2])),
    )
  return tris


def _compute_miter_extensions(
  selected_edges: Sequence[Dict[str, Any]],
  distance: float,
  precision: int = 3,
) -> Dict[str, Tuple[float, float]]:
  """Calcula extensão automática de meia-esquadria (miter) nas pontas compartilhadas
  entre 2 ou mais arestas selecionadas, eliminando frestas/pontas nos encontros.
  """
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
    # Vetor saindo do vértice compartilhado ao longo da aresta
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
        cos_ang = max(-0.999, min(0.999, _dot(dir_i, dir_j)))
        # Ângulo interno entre as duas arestas no vértice `ang_int`
        ang_int = math.acos(cos_ang)
        turn = math.pi - ang_int
        if turn > 0.05:
          miter = min(r * math.tan(turn * 0.5) + 0.08, r * 1.15)
          if miter > best:
            best = miter
      if best > ext_map[eid_i][end_i]:
        ext_map[eid_i][end_i] = best
  return {k: (v[0], v[1]) for k, v in ext_map.items()}


def boolean_round_mesh_edges(
  tris: Sequence[Tri],
  selected_edges: Sequence[Dict[str, Any]],
  distance: float = 2.0,
  style: str = "fillet",
  segments: int = 12,
  extend_ends: float = 0.0,
  trim_start: float = 0.0,
  trim_end: float = 0.0,
  edge_trims: Optional[Dict[str, Dict[str, float]]] = None,
) -> List[Tri]:
  """Aplica fillet/chanfro EXATO por operação booleana (`manifold3d`)."""
  try:
    import numpy as np  # type: ignore[import-not-found]
    import manifold3d as m3d  # type: ignore[import-not-found]
  except ImportError as exc:
    raise RuntimeError(
      "O motor booleano exato requer 'manifold3d' e 'numpy'. "
      "Reinstale o pacote OrcaFillet v0.6.1 (.whl) para o OrcaSlicer instalar automaticamente."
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
    raise RuntimeError(
      "Nenhuma aresta convexa válida foi selecionada para corte booleano "
      "(arestas côncavas internas ainda não têm cortador positivo)."
    )

  solid = _build_solid_manifold(tris, np, m3d)
  if solid is None:
    raise RuntimeError(
      "A malha desta peça possui arestas abertas ou não-manifold e não pôde ser convertida em sólido fechado. "
      "No OrcaSlicer, tente reparar o modelo (Reparar / Fix model) ou unir as partes antes de aplicar o corte."
    )
  if len(cutters) == 1:
    result = solid - cutters[0]
  else:
    cutter_union = m3d.Manifold.batch_boolean(cutters, m3d.OpType.Add)
    result = solid - cutter_union
  out_tris = _manifold_to_tris(result)
  if not out_tris:
    raise RuntimeError(
      "O corte booleano resultou em uma malha vazia (possível auto-interseção ou partes sobrepostas). "
      "Verifique a geometria ou reduza o raio/distância."
    )
  return out_tris


def round_mesh_edges(
  tris: Sequence[Tri],
  selected_edges: Sequence[Dict[str, Any]],
  distance: float = 2.0,
  style: str = "chamfer",
  iterations: int = 2,
  precision: int = 3,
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

  sel_edge_keys = set()
  shifts: Dict[Tuple[float, float, float], List[float]] = {}
  counts: Dict[Tuple[float, float, float], int] = {}
  for edge in selected_edges:
    k0, k1 = vk(edge["p0"]), vk(edge["p1"])
    sel_edge_keys.add((k0, k1) if k0 <= k1 else (k1, k0))
    n1, n2 = edge.get("n1", [0, 0, 0]), edge.get("n2", [0, 0, 0])
    avg = _normalize((n1[0] + n2[0], n1[1] + n2[1], n1[2] + n2[2]))
    for pk in (k0, k1):
      acc = shifts.setdefault(pk, [0.0, 0.0, 0.0])
      acc[0] -= avg[0] * distance
      acc[1] -= avg[1] * distance
      acc[2] -= avg[2] * distance
      counts[pk] = counts.get(pk, 0) + 1

  n_passes = max(1, min(3, int(iterations)))
  cur_tris = list(tris)
  for _ in range(n_passes):
    nxt: List[Tri] = []
    for a, b, c in cur_tris:
      ka, kb, kc = vk(a), vk(b), vk(c)
      touches = (
        ((ka, kb) if ka <= kb else (kb, ka)) in sel_edge_keys
        or ((kb, kc) if kb <= kc else (kc, kb)) in sel_edge_keys
        or ((kc, ka) if kc <= ka else (ka, kc)) in sel_edge_keys
      )
      if touches:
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

  out: List[Tri] = []
  for a, b, c in cur_tris:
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
  primitive: str,
  width: float,
  depth: float,
  height: float,
  radius: float = 0.0,
  style: str = "fillet",
  edges: str = "all",
  segments: int = 8,
  radial_segments: int = 64,
  diameter_top: Optional[float] = None,
  center_z: bool = False,
  edge_config: Optional[Dict[str, Dict[str, Any]]] = None,
  inner_diameter: Optional[float] = None,
  sides: int = 6,
  top_scale: float = 0.0,
) -> List[Tri]:
  p = primitive.lower().strip()
  if p == "box":
    return generate_rounded_box(
      width=width,
      depth=depth,
      height=height,
      radius=radius,
      style=style,
      edges=edges,
      segments=segments,
      center_z=center_z,
      edge_config=edge_config,
    )
  if p in ("cylinder", "disk"):
    diam = max(width, depth)
    return generate_rounded_cylinder(
      diameter=diam,
      height=height,
      radius=radius,
      style=style,
      edges=edges,
      segments=segments,
      radial_segments=radial_segments,
      center_z=center_z,
      edge_config=edge_config,
    )
  if p == "cone":
    diam_b = max(width, depth)
    diam_t = 0.0 if diameter_top is None else max(0.0, float(diameter_top))
    return generate_rounded_cone(
      diameter_bottom=diam_b,
      diameter_top=diam_t,
      height=height,
      radius=radius,
      style=style,
      edges=edges,
      segments=segments,
      radial_segments=radial_segments,
      center_z=center_z,
      edge_config=edge_config,
    )
  if p == "tube":
    diam_o = max(width, depth)
    diam_i = diam_o * 0.55 if inner_diameter is None else float(inner_diameter)
    return generate_rounded_tube(
      outer_diameter=diam_o,
      inner_diameter=diam_i,
      height=height,
      radius=radius,
      style=style,
      edges=edges,
      segments=segments,
      radial_segments=radial_segments,
      center_z=center_z,
      edge_config=edge_config,
    )
  if p == "prism":
    diam = max(width, depth)
    return generate_rounded_prism(
      diameter=diam,
      height=height,
      sides=sides,
      radius=radius,
      style=style,
      edges=edges,
      segments=segments,
      center_z=center_z,
      edge_config=edge_config,
    )
  if p == "pyramid":
    return generate_rounded_pyramid(
      width=width,
      depth=depth,
      height=height,
      top_scale=top_scale,
      radius=radius,
      style=style,
      edges=edges,
      segments=segments,
      center_z=center_z,
      edge_config=edge_config,
    )
  raise ValueError(f"Primitiva não suportada: {primitive}. Opções: {', '.join(VALID_PRIMITIVES)}")


def detect_primitive_type(name: str, sx: float, sy: float, sz: float) -> str:
  lower = (name or "").lower()
  if any(k in lower for k in ("cube", "cubo", "box", "caixa")):
    return "box"
  if any(k in lower for k in ("disc", "disk", "disco")):
    return "disk"
  if any(k in lower for k in ("cone", "pirâmide", "piramide")):
    return "cone"
  if any(k in lower for k in ("cylinder", "cilindro", "cyl")):
    return "cylinder"
  if sx > 0 and sy > 0 and sz > 0 and abs(sx - sy) / max(sx, sy) < 0.05 and sz <= min(sx, sy) * 0.25:
    return "disk"
  return "box"


def compute_mesh_stats(tris: Sequence[Tri]) -> dict:
  if not tris:
    return {
      "triangles": 0,
      "volume_mm3": 0.0,
      "bbox": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
      "size": (0.0, 0.0, 0.0),
    }

  min_x = min_y = min_z = float("inf")
  max_x = max_y = max_z = float("-inf")
  vol6 = 0.0

  for a, b, c in tris:
    for v in (a, b, c):
      if v[0] < min_x:
        min_x = v[0]
      if v[1] < min_y:
        min_y = v[1]
      if v[2] < min_z:
        min_z = v[2]
      if v[0] > max_x:
        max_x = v[0]
      if v[1] > max_y:
        max_y = v[1]
      if v[2] > max_z:
        max_z = v[2]
    cx = b[1] * c[2] - b[2] * c[1]
    cy = b[2] * c[0] - b[0] * c[2]
    cz = b[0] * c[1] - b[1] * c[0]
    vol6 += a[0] * cx + a[1] * cy + a[2] * cz

  return {
    "triangles": len(tris),
    "volume_mm3": round(vol6 / 6.0, 3),
    "bbox": ((min_x, min_y, min_z), (max_x, max_y, max_z)),
    "size": (round(max_x - min_x, 3), round(max_y - min_y, 3), round(max_z - min_z, 3)),
  }


def count_open_edges(tris: Sequence[Tri], precision: int = 4) -> int:
  def key(v: Vec3) -> Tuple[float, float, float]:
    return (round(v[0], precision), round(v[1], precision), round(v[2], precision))

  edge_counts: Counter = Counter()
  for a, b, c in tris:
    ka, kb, kc = key(a), key(b), key(c)
    for u, v in ((ka, kb), (kb, kc), (kc, ka)):
      edge = (u, v) if u <= v else (v, u)
      edge_counts[edge] += 1

  return sum(1 for count in edge_counts.values() if count != 2)


def write_binary_stl(
  path: str | Path,
  tris: Iterable[Tri],
  header_text: str = "OrcaSlicer Rounded Primitives Plugin",
) -> Path:
  tri_list = list(tris)
  out_path = Path(path)
  out_path.parent.mkdir(parents=True, exist_ok=True)

  header = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
  with out_path.open("wb") as fh:
    fh.write(header)
    fh.write(struct.pack("<I", len(tri_list)))
    for a, b, c in tri_list:
      n = _normalize(_cross(_sub(b, a), _sub(c, a)))
      fh.write(
        struct.pack(
          "<12fH",
          n[0], n[1], n[2],
          a[0], a[1], a[2],
          b[0], b[1], b[2],
          c[0], c[1], c[2],
          0,
        )
      )
  return out_path
