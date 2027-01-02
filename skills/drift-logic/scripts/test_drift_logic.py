#!/usr/bin/env python3
"""Unit tests for drift-logic helper scripts."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import material_lookup
import physics_solver
import validate_spec


class TestMaterialLookup(unittest.TestCase):
    def test_glass_cup_is_hollow_brittle(self) -> None:
        res = material_lookup.lookup_object("glass cup")
        self.assertEqual(res["physics_class"], "brittle_rigid")
        self.assertTrue(res["is_hollow_or_concave"])
        self.assertEqual(res["collision_shape"], "MESH")
        self.assertIn("fracture_threshold_impulse_ns", res["properties"])

    def test_solid_glass_objects_not_hollow_but_tank_is(self) -> None:
        marble = material_lookup.lookup_object("glass marble")
        self.assertFalse(marble["is_hollow_or_concave"])
        self.assertEqual(marble["collision_shape"], "SPHERE")

        domino = material_lookup.lookup_object("glass domino")
        self.assertFalse(domino["is_hollow_or_concave"])
        self.assertEqual(domino["collision_shape"], "BOX")

        tank = material_lookup.lookup_object("glass tank")
        self.assertTrue(tank["is_hollow_or_concave"])
        self.assertEqual(tank["collision_shape"], "MESH")

    def test_compositional_wooden_cup_overrides_material(self) -> None:
        res = material_lookup.lookup_object("wooden cup")
        self.assertEqual(res["matched_preset"], "cup")
        self.assertEqual(res["matched_material"], "wood_hard")
        self.assertEqual(res["physics_class"], "rigid_body")
        self.assertTrue(res["is_hollow_or_concave"])
        self.assertEqual(res["collision_shape"], "MESH")
        self.assertLess(res["typical_mass_kg"], 0.22)  # wood lighter than glass

    def test_silk_curtain(self) -> None:
        res = material_lookup.lookup_object("silk curtain")
        self.assertEqual(res["physics_class"], "cloth_thin_shell")
        self.assertEqual(res["collision_shape"], "MESH")
        self.assertTrue(res["properties"].get("pin_top_edge"))

    def test_bowling_ball(self) -> None:
        res = material_lookup.lookup_object("bowling ball")
        self.assertEqual(res["physics_class"], "rigid_body")
        self.assertFalse(res["is_hollow_or_concave"])
        self.assertEqual(res["collision_shape"], "SPHERE")
        self.assertAlmostEqual(res["typical_mass_kg"], 7.26, places=2)

    def test_validate_bowling_ball_not_flagged_hollow(self) -> None:
        spec = {
            "world": {"fps": 60, "substeps_per_frame": 16, "up_axis": "Z", "gravity_m_s2": [0, 0, -9.81]},
            "actors": [
                {"id": "floor", "physics_class": "rigid_body", "role": "static", "collision_shape": "BOX"},
                {
                    "id": "bowling_ball",
                    "physics_class": "rigid_body",
                    "role": "dynamic",
                    "mass_kg": 7.26,
                    "collision_shape": "CONVEX_HULL",
                },
            ],
            "causal_timeline": [{"t_s": 0.0, "actors": ["bowling_ball"], "action": "roll"}],
            "solver_guards": {"checked": True},
        }
        report = validate_spec.validate_spec(spec)
        self.assertTrue(report["valid"], report)


class TestValidateSpec(unittest.TestCase):
    def test_valid_markdown_yaml_spec_passes(self) -> None:
        md = """# Physics Spec
```yaml
world:
  fps: 60
  substeps_per_frame: 24
  up_axis: Z
  gravity_m_s2: [0.0, 0.0, -9.81]
actors:
  - id: floor
    physics_class: rigid_body
    role: static
    collision_shape: BOX
    friction: 0.6
  - id: bowling_ball
    physics_class: rigid_body
    role: dynamic
    mass_kg: 7.26
    collision_shape: SPHERE
    restitution: 0.18
    friction: 0.3
  - id: glass_cup
    physics_class: brittle_rigid
    role: dynamic
    mass_kg: 0.22
    collision_shape: MESH
    is_hollow_or_concave: true
    restitution: 0.25
    fracture_threshold_impulse_ns: 1.8
causal_timeline:
  - t_s: 0.0
    actors: [bowling_ball]
    action: released_on_ramp
  - t_s: 1.2
    actors: [bowling_ball, glass_cup]
    action: impact_shatter
solver_guards:
  apply_scale: true
  origin_com: true
```
"""
        spec = validate_spec.load_spec_from_text(md)
        report = validate_spec.validate_spec(spec)
        self.assertTrue(report["valid"], report)
        self.assertEqual(report["error_count"], 0)

    def test_catches_hollow_convex_hull_and_tunneling(self) -> None:
        bad_spec = {
            "world": {"fps": 24, "substeps_per_frame": 1, "up_axis": "Z", "gravity_m_s2": [0, 0, -9.81]},
            "actors": [
                {
                    "id": "glass_cup",
                    "physics_class": "brittle_rigid",
                    "role": "dynamic",
                    "mass_kg": 0.2,
                    "collision_shape": "CONVEX_HULL",
                },
                {
                    "id": "bullet",
                    "physics_class": "rigid_body",
                    "role": "dynamic",
                    "mass_kg": 0.01,
                    "collision_shape": "SPHERE",
                    "initial_speed_m_s": 50.0,
                    "min_dimension_m": 0.02,
                },
            ],
            "causal_timeline": [{"t_s": 0.0, "actors": ["bullet"], "action": "launch"}],
            "solver_guards": {"checked": True},
        }
        report = validate_spec.validate_spec(bad_spec)
        self.assertFalse(report["valid"])
        joined = "\n".join(report["errors"])
        self.assertIn("CONVEX_HULL", joined)
        self.assertIn("Tunneling risk", joined)


class TestPhysicsSolver(unittest.TestCase):
    def test_ballistic_vacuum_and_drag_hit_target(self) -> None:
        res_vac = physics_solver.solve_ballistic([0.0, 0.0, 1.0], [5.0, 0.0, 2.0], duration_s=1.2)
        self.assertLess(res_vac["residual_miss_m"], 1e-4)

        res_drag = physics_solver.solve_ballistic(
            [0.0, 0.0, 0.5], [4.0, 1.0, 1.5], duration_s=1.0, mass_kg=0.6, quad_drag_k=0.05
        )
        self.assertLess(res_drag["residual_miss_m"], 1e-3)
        self.assertGreater(res_drag["launch_speed_m_s"], 0.0)

    def test_ramp_solid_sphere_rolling(self) -> None:
        res = physics_solver.solve_ramp(angle_deg=30.0, length_m=2.0, friction_mu=0.4, shape="sphere_solid")
        self.assertTrue(res["moves"])
        self.assertEqual(res["regime"], "pure_rolling")
        # a = g*sin(30) / 1.4 = 9.81 * 0.5 / 1.4 = 3.50357
        self.assertAlmostEqual(res["acceleration_m_s2"], 9.81 * 0.5 / 1.4, places=3)

    def test_spring_critical_damping(self) -> None:
        res = physics_solver.solve_spring(mass_kg=2.0, freq_hz=1.0, damping_ratio=1.0)
        self.assertEqual(res["regime"], "critically_damped")
        expected_k = 2.0 * (2.0 * math.pi) ** 2
        self.assertAlmostEqual(res["stiffness_k_n_m"], expected_k, places=2)
        self.assertAlmostEqual(res["damping_c_n_s_m"], 2.0 * math.sqrt(2.0 * expected_k), places=2)

    def test_domino_feasibility(self) -> None:
        ok = physics_solver.solve_domino_chain(height_m=0.05, thickness_m=0.008, spacing_m=0.025, count=20)
        self.assertTrue(ok["feasible"])
        bad = physics_solver.solve_domino_chain(height_m=0.05, thickness_m=0.008, spacing_m=0.06, count=10)
        self.assertFalse(bad["feasible"])

    def test_simulate_bouncing_ball_energy_sanity(self) -> None:
        scenario = {
            "fps": 60,
            "substeps_per_frame": 16,
            "duration_s": 1.5,
            "up_axis": "Z",
            "floor_level_m": 0.0,
            "floor_restitution": 0.8,
            "bodies": [
                {
                    "id": "basketball",
                    "mass_kg": 0.625,
                    "radius_m": 0.121,
                    "restitution": 0.78,
                    "pos_m": [0.0, 0.0, 1.5],
                    "vel_m_s": [1.0, 0.0, 0.0],
                }
            ],
        }
        out = physics_solver.simulate_scenario(scenario)
        self.assertTrue(out["sanity_report"]["passed"], out["sanity_report"])
        self.assertGreater(len(out["events"]), 0)
        self.assertEqual(len(out["frames"]), 91)


if __name__ == "__main__":
    unittest.main()
