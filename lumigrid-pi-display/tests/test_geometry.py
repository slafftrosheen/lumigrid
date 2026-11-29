"""Visible size and physical panel placement across real driver topologies."""

import unittest

from pydantic import ValidationError

from lumigrid_matrix.config import PanelConfig, panel_geometry
from lumigrid_matrix.geometry import canonicalize_mapper, panel_layout


class GeometryTests(unittest.TestCase):
    def test_one_panel_two_side_by_side_two_stacked_and_reference_wall(self):
        cases = [
            ({"chain_length": 1, "parallel": 1}, (64, 64), 1),
            ({"chain_length": 2, "parallel": 1}, (128, 64), 2),
            ({"chain_length": 2, "parallel": 1, "pixel_mapper": "V-mapper"}, (64, 128), 2),
            ({}, (448, 128), 14),
            ({"cols": 32, "rows": 16, "chain_length": 8, "parallel": 3,
              "pixel_mapper": "U-mapper"}, (128, 96), 24),
        ]
        for values, size, count in cases:
            with self.subTest(values=values):
                config = PanelConfig(**values)
                layout = panel_layout(config)
                self.assertEqual(panel_geometry(config), size)
                self.assertEqual((layout["width"], layout["height"]), size)
                self.assertEqual(layout["physical_panel_count"], count)
                self.assertEqual(len(layout["panels"]), count)
                self.assertFalse(layout["approximate"])
                self.assertEqual(sum(p["width"] * p["height"] for p in layout["panels"]), size[0] * size[1])

    def test_panel_indices_start_at_the_pi_and_u_fold_preserves_each_chain(self):
        config = PanelConfig(cols=64, rows=32, chain_length=2, parallel=2)
        self.assertEqual([(p["chain"], p["index"], p["x"], p["y"])
                          for p in panel_layout(config)["panels"]],
                         [(0, 0, 64, 0), (0, 1, 0, 0), (1, 0, 64, 32), (1, 1, 0, 32)])
        config.pixel_mapper = "U-mapper"
        self.assertEqual([(p["chain"], p["index"], p["x"], p["y"], p["rotation"])
                          for p in panel_layout(config)["panels"]],
                         [(0, 0, 0, 0, 0), (0, 1, 0, 32, 180),
                          (1, 0, 0, 64, 0), (1, 1, 0, 96, 180)])

    def test_vertical_mapper_and_serpentine_flip_use_original_chain_order(self):
        config = PanelConfig(cols=64, rows=32, chain_length=3, parallel=2, pixel_mapper="V-mapper:Z")
        self.assertEqual(panel_geometry(config), (128, 96))
        self.assertEqual([(p["x"], p["y"], p["rotation"]) for p in panel_layout(config)["panels"]],
                         [(0, 64, 0), (0, 32, 180), (0, 0, 0),
                          (64, 64, 0), (64, 32, 180), (64, 0, 0)])

    def test_stack_to_row_combined_flags_follow_native_xor_flipping(self):
        config = PanelConfig(cols=64, rows=32, chain_length=1, parallel=3,
                             pixel_mapper="StackToRow:Z,F")
        self.assertEqual(config.pixel_mapper, "StackToRow:ZF")
        self.assertEqual(panel_geometry(config), (192, 32))
        self.assertEqual([(p["x"], p["y"], p["rotation"]) for p in panel_layout(config)["panels"]],
                         [(0, 0, 0), (64, 0, 0), (128, 0, 180)])

    def test_rotated_rectangular_panels_and_mirror_have_exact_bounds(self):
        config = PanelConfig(cols=64, rows=32, chain_length=2, parallel=1,
                             pixel_mapper=" rotate:-450 ; mirror:v ")
        self.assertEqual(config.pixel_mapper, "Rotate:270;Mirror:V")
        self.assertEqual(panel_geometry(config), (32, 128))
        layout = panel_layout(config)
        self.assertFalse(layout["approximate"])
        self.assertEqual([(p["x"], p["y"], p["width"], p["height"], p["rotation"], p["mirrored"])
                          for p in layout["panels"]],
                         [(0, 0, 32, 64, 90, True), (0, 64, 32, 64, 90, True)])

    def test_mapper_normalization_is_idempotent_and_rejects_silent_native_fallbacks(self):
        expression = "rotate:-720;Mirror;v-MAPPER:z;stacktorow:f, z;u-mapper:"
        canonical = "Rotate:0;Mirror:H;V-mapper:Z;StackToRow:ZF;U-mapper"
        self.assertEqual(canonicalize_mapper(expression), canonical)
        self.assertEqual(canonicalize_mapper(canonical), canonical)
        for expression in ("P-mapper", "Rotate:45", "Mirror:Horizontal", "V-mapper:typo",
                           "U-mapper:Z", "StackToRow:X", ";Rotate:90", "Rotate:90;",
                           ";".join(["Mirror"] * 17), "x" * 8193):
            with self.subTest(expression=expression[:80]), self.assertRaises(ValueError):
                canonicalize_mapper(expression)

    def test_remap_rotated_rectangles_follow_nearest_pi_entry_order(self):
        config = PanelConfig(cols=64, rows=32, chain_length=2, parallel=1,
                             pixel_mapper="remap:32,128|0,0E|0,64W")
        self.assertEqual(config.pixel_mapper, "Remap:32,128|0,0e|0,64w")
        layout = panel_layout(config)
        self.assertEqual(panel_geometry(config), (32, 128))
        self.assertFalse(layout["approximate"])
        self.assertEqual([(p["index"], p["x"], p["y"], p["width"], p["height"], p["rotation"])
                          for p in layout["panels"]],
                         [(0, 0, 0, 32, 64, 90), (1, 0, 64, 32, 64, 270)])

    def test_remap_discarded_panels_and_unused_canvas_are_explicit(self):
        config = PanelConfig(cols=32, rows=16, chain_length=2, parallel=1,
                             pixel_mapper="Remap:80,16|0,0n|0,0x")
        layout = panel_layout(config)
        self.assertFalse(layout["panels"][0]["discarded"])
        self.assertTrue(layout["panels"][1]["discarded"])
        self.assertEqual(layout["panels"][1]["width"], 0)
        self.assertTrue(any("discards 1" in warning for warning in layout["warnings"]))
        self.assertTrue(any("unused space" in warning for warning in layout["warnings"]))

    def test_remap_rejects_clipping_overlap_incomplete_or_repeated_native_state(self):
        expressions = (
            "Remap:64,64|0,0n", "Remap:64,64|-1,0n|0,32n",
            "Remap:64,64|0,0n|32,32n", "Remap:64,64|0,0n|0,0n",
            "Remap:64,64|0,0x|0,0x", "Remap:64,64|0,0q|0,32n",
            "Remap:64,64|0,0n|0,32n;Remap:64,64|0,0n|0,32n",
        )
        for expression in expressions:
            with self.subTest(expression=expression), self.assertRaises(ValidationError):
                PanelConfig(cols=64, rows=32, chain_length=2, parallel=1, pixel_mapper=expression)

    def test_composed_mapping_reports_split_panel_bounds_as_approximate(self):
        config = PanelConfig(cols=64, rows=32, chain_length=2, parallel=1,
                             pixel_mapper="Rotate:90;Remap:32,128|0,0n|16,0n")
        layout = panel_layout(config)
        self.assertEqual((layout["width"], layout["height"]), (32, 128))
        self.assertTrue(layout["approximate"])
        self.assertTrue(all(p["approximate"] for p in layout["panels"]))
        self.assertIn("bounding rectangles", layout["warnings"][0])

    def test_geometry_uses_current_canvas_but_original_chain_and_parallel(self):
        config = PanelConfig(cols=64, rows=32, chain_length=4, parallel=2,
                             pixel_mapper="U-mapper;Rotate:90;V-mapper")
        self.assertEqual(panel_geometry(config), (64, 256))
        # 20-row physical panels are valid, but rotating changes the width
        # used by U-mapper; that transformed width would silently lose pixels.
        with self.assertRaisesRegex(ValidationError, "divisible by 64"):
            PanelConfig(cols=64, rows=20, chain_length=2, parallel=1,
                        pixel_mapper="Rotate:90;U-mapper")
        with self.assertRaisesRegex(ValidationError, "divide evenly"):
            PanelConfig(cols=64, rows=32, chain_length=3, parallel=1,
                        pixel_mapper="Rotate:90;V-mapper")

    def test_portrait_larger_columns_and_chain_bounds_preserve_pixel_budget(self):
        self.assertEqual(panel_geometry(PanelConfig(chain_length=10, parallel=1, pixel_mapper="V-mapper")), (64, 640))
        self.assertEqual(panel_geometry(PanelConfig(cols=257, rows=20, chain_length=1, parallel=1)), (257, 20))
        self.assertEqual(panel_geometry(PanelConfig(cols=16, rows=8, chain_length=255, parallel=1)), (4080, 8))
        for values in ({"cols": 4096, "chain_length": 2, "parallel": 1, "pixel_mapper": "U-mapper"},
                       {"cols": 64, "rows": 64, "chain_length": 32, "parallel": 3},
                       {"chain_length": 2, "parallel": 1, "pixel_mapper": "Remap:4096,4096|0,0n|64,0n"}):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                PanelConfig(**values)

    def test_pinned_multiplex_19_reports_its_actual_doubled_height(self):
        config = PanelConfig(cols=32, rows=16, chain_length=2, parallel=1, multiplexing=19)
        self.assertEqual(panel_geometry(config), (64, 32))
        layout = panel_layout(config)
        self.assertTrue(layout["approximate"])
        self.assertEqual(layout["panel_height"], 16)
        self.assertIn("double", layout["warnings"][0])


if __name__ == "__main__":
    unittest.main()
