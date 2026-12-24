"""Testes unitários para o motor de geometria e handler do plugin OrcaSlicer."""

import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
  sys.path.insert(0, str(ROOT))

from fillet_geometry import (
  bevel_mesh_vertices,
  build_edge_cutter_tris,
  compute_mesh_stats,
  count_open_edges,
  detect_primitive_type,
  detect_sharp_edges,
  generate_primitive,
  generate_rounded_box,
  generate_rounded_cone,
  generate_rounded_cylinder,
  generate_rounded_prism,
  generate_rounded_pyramid,
  generate_rounded_tube,
  group_edge_loops,
  read_stl_triangles,
  round_mesh_edges,
  write_binary_stl,
)
from orca_fillet_plugin import handle_ui_message


class TestRoundedBox(unittest.TestCase):
  def test_all_edges_fillet_is_watertight_and_positive_volume(self):
    tris = generate_rounded_box(20, 30, 15, radius=3.0, style="fillet", edges="all", segments=8)
    stats = compute_mesh_stats(tris)
    self.assertEqual(count_open_edges(tris), 0)
    self.assertGreater(stats["volume_mm3"], 0.0)
    # Volume deve ser menor que a caixa bruta (20*30*15 = 9000)
    self.assertLess(stats["volume_mm3"], 9000.0)
    self.assertAlmostEqual(stats["size"][0], 20.0, delta=0.1)
    self.assertAlmostEqual(stats["size"][1], 30.0, delta=0.1)
    self.assertAlmostEqual(stats["size"][2], 15.0, delta=0.1)

  def test_all_edge_modes_and_styles(self):
    for style in ("fillet", "chamfer"):
      for edges in ("all", "vertical", "horizontal", "top", "bottom"):
        with self.subTest(style=style, edges=edges):
          tris = generate_rounded_box(20, 20, 20, radius=2.5, style=style, edges=edges, segments=6)
          self.assertEqual(count_open_edges(tris), 0)
          stats = compute_mesh_stats(tris)
          self.assertGreater(stats["volume_mm3"], 0.0)
          self.assertLess(stats["volume_mm3"], 8000.0)

  def test_large_radius_is_clamped_safely(self):
    tris = generate_rounded_box(10, 10, 10, radius=50.0, style="fillet", edges="all", segments=6)
    self.assertEqual(count_open_edges(tris), 0)
    self.assertGreater(compute_mesh_stats(tris)["volume_mm3"], 0.0)

  def test_single_edge_fillet_keeps_rest_sharp(self):
    import math

    r = 4.8
    w, d, h = 40.0, 25.0, 20.0
    tris = generate_rounded_box(
      w, d, h,
      edge_config={"t_ny": {"style": "fillet", "radius": r}},
      segments=8,
    )
    self.assertEqual(count_open_edges(tris), 0)
    stats = compute_mesh_stats(tris)
    # Volume exato removido por 1/4 de cilindro: (1 - pi/4) * r^2 * w
    expected_vol = w * d * h - (1.0 - math.pi / 4.0) * (r * r) * w
    self.assertAlmostEqual(stats["volume_mm3"], expected_vol, delta=40.0)
    # Verifica que os vértices da curva ficam exatamente a distância r do eixo do cilindro
    cy = -d * 0.5 + r
    cz = h - r
    curve_pts = [
      (v[1], v[2])
      for t in tris
      for v in t
      if v[1] < cy - 1e-3 and v[2] > cz + 1e-3
    ]
    self.assertTrue(curve_pts)
    for y, z in curve_pts:
      dist = math.hypot(y - cy, z - cz)
      self.assertLessEqual(dist, r + 1e-3, f"Vértice fora do raio do fillet: {dist:.4f} > {r}")

  def test_mixed_per_edge_fillet_and_chamfer(self):
    tris = generate_rounded_box(
      40, 25, 20,
      edge_config={
        "t_ny": {"style": "fillet", "radius": 4.0},
        "v_pn": {"style": "chamfer", "radius": 2.5},
        "v_pp": {"style": "fillet", "radius": 3.0},
        "b_py": {"style": "chamfer", "radius": 1.5},
      },
      segments=6,
    )
    self.assertEqual(count_open_edges(tris), 0)
    stats = compute_mesh_stats(tris)
    self.assertGreater(stats["volume_mm3"], 0.0)
    self.assertLess(stats["volume_mm3"], 20000.0)

  def test_top_plus_vertical_fillet_creates_smooth_spherical_corners(self):
    import math

    r = 4.0
    w, d, h = 60.0, 24.0, 20.0
    cfg = {eid: {"style": "fillet", "radius": r} for eid in ("t_py", "t_ny", "t_px", "t_nx", "v_pp", "v_np", "v_nn", "v_pn")}
    tris = generate_rounded_box(w, d, h, edge_config=cfg, segments=8)
    self.assertEqual(count_open_edges(tris), 0)
    # Verifica que todo vértice do canto (+X, +Y, +Z) respeita o octante de esfera de raio r
    cx, cy, cz = w * 0.5 - r, d * 0.5 - r, h - r
    corner_pts = [v for t in tris for v in t if v[0] > cx + 1e-3 and v[1] > cy + 1e-3 and v[2] > cz + 1e-3]
    self.assertTrue(corner_pts)
    for x, y, z in corner_pts:
      dist = math.sqrt((x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2)
      self.assertLessEqual(dist, r + 1e-3, f"Canto 3D fora da esfera de raio {r}: dist={dist:.4f}")

  def test_mismatched_face_radii_have_no_corner_protrusions(self):
    w, d, h = 40.0, 40.0, 40.0
    cfg = {
      "t_px": {"style": "fillet", "radius": 10.0},
      "b_px": {"style": "fillet", "radius": 10.0},
      "v_pp": {"style": "fillet", "radius": 10.0},
      "v_pn": {"style": "fillet", "radius": 10.0},
      "t_py": {"style": "fillet", "radius": 3.0},
      "t_ny": {"style": "fillet", "radius": 3.0},
      "b_py": {"style": "fillet", "radius": 3.0},
      "b_ny": {"style": "fillet", "radius": 3.0},
      "t_nx": {"style": "fillet", "radius": 3.0},
      "b_nx": {"style": "fillet", "radius": 3.0},
      "v_np": {"style": "fillet", "radius": 3.0},
      "v_nn": {"style": "fillet", "radius": 3.0},
    }
    tris = generate_rounded_box(w, d, h, edge_config=cfg, segments=8)
    self.assertEqual(count_open_edges(tris), 0)
    stats = compute_mesh_stats(tris)
    self.assertGreater(stats["volume_mm3"], 0.0)
    self.assertLessEqual(stats["size"][0], w + 1e-3)
    self.assertLessEqual(stats["size"][1], d + 1e-3)
    self.assertLessEqual(stats["size"][2], h + 1e-3)
    # Na face +X com raio 10, nenhum vértice pode formar "pezinho" perto do canto extremo (x > 19.5, |y| > 18, z > 38)
    protrusions = [
      v for t in tris for v in t
      if v[0] > w * 0.5 - 0.5 and abs(v[1]) > d * 0.5 - 2.0 and (v[2] > h - 2.0 or v[2] < 2.0)
    ]
    self.assertEqual(protrusions, [], f"Vértices salientes nos cantos (pezinhos): {protrusions[:5]}")


class TestRoundedCylinderAndCone(unittest.TestCase):
  def test_cylinder_fillet_and_chamfer(self):
    for style in ("fillet", "chamfer"):
      for edges in ("all", "top", "bottom"):
        with self.subTest(style=style, edges=edges):
          tris = generate_rounded_cylinder(
            diameter=30, height=20, radius=3.0, style=style, edges=edges, segments=8, radial_segments=48
          )
          self.assertEqual(count_open_edges(tris), 0)
          stats = compute_mesh_stats(tris)
          self.assertGreater(stats["volume_mm3"], 0.0)
          self.assertAlmostEqual(stats["size"][2], 20.0, delta=0.1)

  def test_disk_via_unified_generator(self):
    tris = generate_primitive("disk", width=40, depth=40, height=4, radius=1.5, style="fillet", edges="top")
    self.assertEqual(count_open_edges(tris), 0)
    self.assertGreater(compute_mesh_stats(tris)["volume_mm3"], 0.0)

  def test_pointed_cone_and_frustum(self):
    for top_d in (0.0, 12.0):
      for style in ("fillet", "chamfer"):
        with self.subTest(top_d=top_d, style=style):
          tris = generate_rounded_cone(
            diameter_bottom=30,
            diameter_top=top_d,
            height=25,
            radius=2.5,
            style=style,
            edges="all",
            segments=6,
            radial_segments=48,
          )
          self.assertEqual(count_open_edges(tris), 0)
          self.assertGreater(compute_mesh_stats(tris)["volume_mm3"], 0.0)


class TestSTLAndHelpers(unittest.TestCase):
  def test_write_binary_stl_format(self):
    tris = generate_rounded_box(15, 15, 15, radius=2.0, style="fillet", edges="all", segments=4)
    with tempfile.TemporaryDirectory() as tmp:
      out = Path(tmp) / "teste.stl"
      write_binary_stl(out, tris)
      data = out.read_bytes()
      self.assertEqual(len(data), 84 + 50 * len(tris))
      (tri_count,) = struct.unpack("<I", data[80:84])
      self.assertEqual(tri_count, len(tris))

  def test_detect_primitive_type(self):
    self.assertEqual(detect_primitive_type("Cubo", 20, 20, 20), "box")
    self.assertEqual(detect_primitive_type("Cylinder_1", 20, 20, 30), "cylinder")
    self.assertEqual(detect_primitive_type("Disco", 30, 30, 3), "disk")
    self.assertEqual(detect_primitive_type("Cone", 25, 25, 25), "cone")
    self.assertEqual(detect_primitive_type("Peça sem nome", 40, 40, 4), "disk")

  def test_handle_ui_message_generate(self):
    with tempfile.TemporaryDirectory() as tmp:
      resp = handle_ui_message({
        "type": "generate",
        "name": "Cubo Teste",
        "primitive": "box",
        "style": "fillet",
        "edges": "all",
        "width": 20,
        "depth": 20,
        "height": 20,
        "radius": 3,
        "segments": 6,
        "output_dir": tmp,
      })
      self.assertTrue(resp["ok"])
      self.assertEqual(resp["type"], "generate_result")
      self.assertTrue(Path(resp["path"]).exists())
      self.assertGreater(resp["stats"]["triangles"], 0)

  def test_handle_ui_message_invalid_action(self):
    resp = handle_ui_message({"type": "acao_inexistente"})
    self.assertEqual(resp["type"], "error")

  def test_handle_ui_message_preview(self):
    resp = handle_ui_message({
      "type": "preview",
      "primitive": "box",
      "width": 40,
      "depth": 25,
      "height": 20,
      "segments": 4,
      "edge_config": {"t_ny": {"style": "fillet", "radius": 3.0}},
    })
    self.assertTrue(resp["ok"])
    self.assertEqual(resp["type"], "preview_data")
    self.assertGreater(len(resp["tris"]), 0)
    self.assertEqual(len(resp["tris"]) % 9, 0)

  def test_cylinder_independent_top_and_bottom(self):
    tris = generate_rounded_cylinder(
      diameter=30,
      height=20,
      edge_config={
        "top": {"style": "fillet", "radius": 3.5},
        "bottom": {"style": "chamfer", "radius": 1.5},
      },
      segments=6,
      radial_segments=48,
    )
    self.assertEqual(count_open_edges(tris), 0)
    self.assertGreater(compute_mesh_stats(tris)["volume_mm3"], 0.0)

  def test_tube_watertight_and_independent_edges(self):
    tris = generate_rounded_tube(
      outer_diameter=40,
      inner_diameter=22,
      height=18,
      edge_config={
        "top_outer": {"style": "fillet", "radius": 2.5},
        "top_inner": {"style": "chamfer", "radius": 1.5},
        "bottom_outer": {"style": "chamfer", "radius": 1.0},
      },
      segments=6,
      radial_segments=48,
    )
    self.assertEqual(count_open_edges(tris), 0)
    self.assertGreater(compute_mesh_stats(tris)["volume_mm3"], 0.0)

  def test_prism_hexagon_and_octagon(self):
    for sides in (6, 8):
      with self.subTest(sides=sides):
        tris = generate_rounded_prism(
          diameter=30, height=20, sides=sides, radius=2.0, style="fillet", edges="all", segments=6
        )
        self.assertEqual(count_open_edges(tris), 0)
        self.assertGreater(compute_mesh_stats(tris)["volume_mm3"], 0.0)

  def test_pyramid_pointed_and_frustum(self):
    for top_scale in (0.0, 0.45):
      with self.subTest(top_scale=top_scale):
        tris = generate_rounded_pyramid(
          width=30, depth=24, height=22, top_scale=top_scale, radius=2.0, style="fillet", edges="all", segments=6
        )
        self.assertEqual(count_open_edges(tris), 0)
        self.assertGreater(compute_mesh_stats(tris)["volume_mm3"], 0.0)

  def test_stl_reader_and_sharp_edges_on_box(self):
    tris = generate_rounded_box(20, 20, 20, radius=0.0)
    with tempfile.TemporaryDirectory() as tmp:
      stl_path = Path(tmp) / "cubo_reto.stl"
      write_binary_stl(stl_path, tris)
      loaded = read_stl_triangles(stl_path)
      self.assertEqual(len(loaded), len(tris))
      sharp = detect_sharp_edges(loaded, angle_deg=35.0)
      self.assertEqual(len(sharp), 12)
      beveled = bevel_mesh_vertices(loaded, sharp, distance=1.0)
      self.assertGreater(compute_mesh_stats(beveled)["volume_mm3"], 0.0)

      resp_inspect = handle_ui_message({"type": "inspect_stl", "stl_path": str(stl_path), "angle_deg": 35})
      self.assertTrue(resp_inspect["ok"])
      self.assertEqual(resp_inspect["total_sharp"], 12)

      resp_bevel = handle_ui_message({"type": "bevel_stl", "stl_path": str(stl_path), "angle_deg": 35, "distance": 1.0, "output_dir": tmp})
      self.assertTrue(resp_bevel["ok"])
      self.assertTrue(Path(resp_bevel["path"]).exists())

  def test_save_and_load_prefs_roundtrip(self):
    resp = handle_ui_message({"type": "save_prefs", "slicing_enabled": True, "slicing_radius": 2.5, "segments": 10, "language": "en"})
    self.assertTrue(resp["ok"])
    loaded = handle_ui_message({"type": "load_prefs"})
    self.assertTrue(loaded["prefs"]["slicing_enabled"])
    self.assertEqual(loaded["prefs"]["slicing_radius"], 2.5)
    self.assertEqual(loaded["prefs"]["segments"], 10)
    self.assertEqual(loaded["prefs"]["language"], "en")
    # Restaura padrão desativado
    handle_ui_message({"type": "save_prefs", "slicing_enabled": False, "slicing_radius": 2.0, "segments": 8, "language": ""})

  def test_upload_stl_and_load_sets_saved_path(self):
    import base64

    tris = generate_rounded_box(20, 20, 20, radius=0.0)
    with tempfile.TemporaryDirectory() as tmp:
      stl_file = Path(tmp) / "upload_teste.stl"
      write_binary_stl(stl_file, tris)
      b64 = base64.b64encode(stl_file.read_bytes()).decode("ascii")
      resp = handle_ui_message({
        "type": "upload_stl_and_load",
        "filename": "upload_teste.stl",
        "data_b64": f"data:application/octet-stream;base64,{b64}",
        "angle_deg": 35,
      })
      self.assertTrue(resp["ok"])
      self.assertEqual(resp["type"], "ready_loaded")
      self.assertEqual(resp["total_sharp"], 12)
      self.assertTrue(Path(resp["saved_path"]).is_file())

  def test_ready_mesh_edge_loops_and_fillet_workflow(self):
    tris = generate_rounded_box(20, 20, 20, radius=0.0)
    sharp = detect_sharp_edges(tris, angle_deg=35.0)
    loops = group_edge_loops(sharp)
    self.assertEqual(len(loops), 12)
    self.assertLess(len(set(loops.values())), 12)

    filleted = round_mesh_edges(tris, sharp, distance=1.0, style="fillet", iterations=2)
    self.assertGreater(compute_mesh_stats(filleted)["volume_mm3"], 0.0)

    with tempfile.TemporaryDirectory() as tmp:
      stl_path = Path(tmp) / "peca_pronta.stl"
      write_binary_stl(stl_path, tris)
      r_load = handle_ui_message({"type": "load_ready_mesh", "source": "file", "stl_path": str(stl_path), "angle_deg": 35})
      self.assertTrue(r_load["ok"])
      self.assertEqual(r_load["total_sharp"], 12)
      self.assertGreater(len(r_load["tris"]), 0)

      r_prev = handle_ui_message({"type": "preview_ready_mesh", "source": "file", "stl_path": str(stl_path), "style": "fillet", "distance": 1.0, "segments": 8})
      if r_prev.get("type") == "error":
        self.assertIn("manifold3d", r_prev["message"])
      else:
        self.assertTrue(r_prev["ok"])
        self.assertEqual(r_prev["type"], "ready_preview_data")

      r_apply = handle_ui_message({"type": "apply_ready_mesh", "source": "file", "stl_path": str(stl_path), "style": "chamfer", "distance": 1.0, "output_dir": tmp})
      if r_apply.get("type") == "error":
        self.assertIn("manifold3d", r_apply["message"])
      else:
        self.assertTrue(r_apply["ok"])
        self.assertTrue(Path(r_apply["path"]).exists())

  def test_edge_cutter_solid_is_watertight_and_positive_volume(self):
    edge_90 = {
      "id": "e_0",
      "p0": [0.0, 0.0, 10.0],
      "p1": [40.0, 0.0, 10.0],
      "n1": [0.0, 0.0, 1.0],
      "n2": [0.0, -1.0, 0.0],
    }
    for style in ("fillet", "chamfer"):
      with self.subTest(style=style):
        cutter = build_edge_cutter_tris(edge_90, distance=3.0, style=style, segments=12)
        self.assertIsNotNone(cutter)
        self.assertEqual(count_open_edges(cutter), 0)
        self.assertGreater(compute_mesh_stats(cutter)["volume_mm3"], 0.0)

        # Teste de corte parcial (trim_start=10, trim_end=10 em aresta de 40mm -> 20mm úteis)
        trimmed = build_edge_cutter_tris(edge_90, distance=3.0, style=style, segments=12, trim_start=10.0, trim_end=10.0)
        self.assertIsNotNone(trimmed)
        self.assertEqual(count_open_edges(trimmed), 0)
        self.assertAlmostEqual(compute_mesh_stats(trimmed)["size"][0], 20.0, delta=0.1)

  def test_plugin_landing_page_exists(self):
    page = ROOT / "docs" / "index.html"
    self.assertTrue(page.is_file())
    text = page.read_text(encoding="utf-8")
    self.assertIn("OrcaFillet", text)
    self.assertIn("1.0.1", text)

  def test_album_unique_paths_list_and_delete(self):
    from orca_fillet_plugin import _unique_stl_path

    tris = generate_rounded_box(20, 20, 20, radius=2.0, style="fillet", edges="all", segments=4)
    with tempfile.TemporaryDirectory() as tmp:
      tmp_dir = Path(tmp)
      p1 = _unique_stl_path(tmp_dir, "peca")
      write_binary_stl(p1, tris)
      p2 = _unique_stl_path(tmp_dir, "peca")
      self.assertNotEqual(p1, p2)
      self.assertTrue(p2.name.endswith("_2.stl"))
      write_binary_stl(p2, tris)

      resp_list = handle_ui_message({"type": "list_album", "output_dir": tmp})
      self.assertTrue(resp_list["ok"])
      self.assertEqual(len(resp_list["items"]), 2)
      self.assertGreater(len(resp_list["items"][0]["thumb_tris"]), 0)
      self.assertEqual(len(resp_list["items"][0]["thumb_tris"]) % 9, 0)

      resp_del = handle_ui_message({"type": "delete_album_stls", "output_dir": tmp, "paths": [str(p1)]})
      self.assertTrue(resp_del["ok"])
      self.assertEqual(resp_del["deleted"], 1)
      self.assertEqual(len(resp_del["items"]), 1)
      self.assertFalse(p1.exists())
      self.assertTrue(p2.exists())

      resp_send = handle_ui_message({"type": "send_to_plate", "paths": [str(p2)]})
      self.assertEqual(resp_send["type"], "plate_send_result")

  def test_high_precision_stl_vertices_match_detected_edges(self):
    # Simula uma peça real com coordenadas de 6 casas decimais (onde round(..., 3) != round(..., 4))
    ox, oy, oz = 12.345678, -7.891234, 3.141592
    base = generate_rounded_box(40, 25, 20, radius=0.0)
    tris = [
      ((a[0] + ox, a[1] + oy, a[2] + oz), (b[0] + ox, b[1] + oy, b[2] + oz), (c[0] + ox, c[1] + oy, c[2] + oz))
      for a, b, c in base
    ]
    orig_vol = compute_mesh_stats(tris)["volume_mm3"]
    sharp = detect_sharp_edges(tris, angle_deg=35.0)
    self.assertEqual(len(sharp), 12)
    chamf = round_mesh_edges(tris, [sharp[0]], distance=2.5, style="chamfer")
    fillet = round_mesh_edges(tris, [sharp[0]], distance=2.5, style="fillet", iterations=2)
    self.assertLess(compute_mesh_stats(chamf)["volume_mm3"], orig_vol - 10.0)
    self.assertLess(compute_mesh_stats(fillet)["volume_mm3"], orig_vol - 10.0)

  def test_pep723_header_and_standalone_file(self):
    import re
    import tomllib

    src = (ROOT / "orca_fillet_plugin.py").read_text(encoding="utf-8")
    match = re.search(r"# /// script\r?\n(.*?)\r?\n# ///", src, re.DOTALL)
    self.assertIsNotNone(match, "Bloco PEP 723 '# /// script' não encontrado.")
    toml_lines = [line[2:] if line.startswith("# ") else line.lstrip("#") for line in match.group(1).splitlines()]
    parsed = tomllib.loads("\n".join(toml_lines))
    meta = parsed.get("tool", {}).get("orcaslicer", {}).get("plugin", {})
    self.assertTrue(meta.get("name"))
    self.assertTrue(meta.get("version"))
    self.assertTrue(meta.get("description"))
    self.assertIn("numpy", parsed.get("dependencies", []))
    self.assertIn("manifold3d", parsed.get("dependencies", []))
    self.assertNotIn("from fillet_geometry import", src)


if __name__ == "__main__":
  unittest.main()
