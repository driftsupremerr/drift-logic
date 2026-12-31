#!/usr/bin/env python3
"""Deterministic pure-stdlib physics solver, choreography calculator, and trajectory baker."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SHAPE_INERTIA_FACTORS: dict[str, float] = {
    "block": 0.0,
    "sphere_solid": 0.4,
    "sphere_hollow": 2.0 / 3.0,
    "cylinder_solid": 0.5,
    "cylinder_hollow": 1.0,
}


def _vec_add(a: list[float], b: list[float]) -> list[float]:
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def _vec_sub(a: list[float], b: list[float]) -> list[float]:
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _vec_scale(a: list[float], s: float) -> list[float]:
    return [a[0] * s, a[1] * s, a[2] * s]


def _vec_norm(a: list[float]) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _vec_dot(a: list[float], b: list[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _integrate_projectile_rk4(
    start: list[float],
    v0: list[float],
    duration_s: float,
    gravity: list[float],
    quad_drag_over_m: float = 0.0,
    dt: float = 0.001,
) -> tuple[list[float], list[float], list[float], float]:
    """Return (final_pos, final_vel, apex_pos, apex_t)."""
    steps = max(1, math.ceil(duration_s / dt))
    h = duration_s / steps
    p = list(start)
    v = list(v0)

    # Track highest point along opposite-gravity axis
    g_mag = _vec_norm(gravity)
    up_dir = _vec_scale(gravity, -1.0 / g_mag) if g_mag > 1e-9 else [0.0, 0.0, 1.0]
    best_h = _vec_dot(p, up_dir)
    apex_pos = list(p)
    apex_t = 0.0

    def deriv(vel: list[float]) -> list[float]:
        spd = _vec_norm(vel)
        drag = _vec_scale(vel, -quad_drag_over_m * spd) if quad_drag_over_m > 0 else [0.0, 0.0, 0.0]
        return _vec_add(gravity, drag)

    for i in range(steps):
        k1_p, k1_v = v, deriv(v)
        v2 = _vec_add(v, _vec_scale(k1_v, 0.5 * h))
        k2_p, k2_v = v2, deriv(v2)
        v3 = _vec_add(v, _vec_scale(k2_v, 0.5 * h))
        k3_p, k3_v = v3, deriv(v3)
        v4 = _vec_add(v, _vec_scale(k3_v, h))
        k4_p, k4_v = v4, deriv(v4)

        p = [p[j] + (h / 6.0) * (k1_p[j] + 2.0 * k2_p[j] + 2.0 * k3_p[j] + k4_p[j]) for j in range(3)]
        v = [v[j] + (h / 6.0) * (k1_v[j] + 2.0 * k2_v[j] + 2.0 * k3_v[j] + k4_v[j]) for j in range(3)]
        cur_h = _vec_dot(p, up_dir)
        if cur_h > best_h:
            best_h = cur_h
            apex_pos = list(p)
            apex_t = (i + 1) * h

    return p, v, apex_pos, apex_t


def solve_ballistic(
    start: list[float],
    target: list[float],
    duration_s: float,
    gravity: list[float] | None = None,
    mass_kg: float = 1.0,
    quad_drag_k: float = 0.0,
) -> dict[str, Any]:
    """Solve exact initial launch velocity from start -> target in duration_s."""
    if duration_s <= 0:
        raise ValueError("duration_s must be > 0.")
    if mass_kg <= 0:
        raise ValueError("mass_kg must be > 0.")
    g = list(gravity) if gravity is not None else [0.0, 0.0, -9.81]
    drag_over_m = quad_drag_k / mass_kg

    # Exact vacuum initial guess
    v0 = [(target[i] - start[i] - 0.5 * g[i] * duration_s * duration_s) / duration_s for i in range(3)]

    if drag_over_m > 0:
        for _ in range(30):
            p_end, _, _, _ = _integrate_projectile_rk4(start, v0, duration_s, g, drag_over_m)
            err = _vec_sub(target, p_end)
            if _vec_norm(err) < 1e-6:
                break
            # Damped residual correction using finite-difference Jacobian diagonal approx
            v0 = [v0[i] + (err[i] / duration_s) * 0.9 for i in range(3)]

    p_end, v_end, apex_pos, apex_t = _integrate_projectile_rk4(start, v0, duration_s, g, drag_over_m)
    speed0 = _vec_norm(v0)
    speed_hit = _vec_norm(v_end)
    miss_m = _vec_norm(_vec_sub(target, p_end))

    return {
        "start_m": start,
        "target_m": target,
        "duration_s": duration_s,
        "gravity_m_s2": g,
        "mass_kg": mass_kg,
        "quad_drag_k": quad_drag_k,
        "initial_velocity_m_s": [round(x, 6) for x in v0],
        "launch_speed_m_s": round(speed0, 6),
        "apex_position_m": [round(x, 6) for x in apex_pos],
        "apex_time_s": round(apex_t, 6),
        "impact_velocity_m_s": [round(x, 6) for x in v_end],
        "impact_speed_m_s": round(speed_hit, 6),
        "impact_kinetic_energy_j": round(0.5 * mass_kg * speed_hit * speed_hit, 6),
        "residual_miss_m": round(miss_m, 8),
    }


def solve_ramp(
    angle_deg: float,
    length_m: float,
    friction_mu: float = 0.0,
    gravity_mag: float = 9.81,
    shape: str = "sphere_solid",
) -> dict[str, Any]:
    """Compute rolling/sliding acceleration, exit speed, and travel time down an incline."""
    if not (0.0 < angle_deg < 90.0):
        raise ValueError("angle_deg must be in (0, 90).")
    if length_m <= 0:
        raise ValueError("length_m must be > 0.")
    if shape not in SHAPE_INERTIA_FACTORS:
        raise ValueError(f"shape must be one of {sorted(SHAPE_INERTIA_FACTORS)}")

    theta = math.radians(angle_deg)
    c_inertia = SHAPE_INERTIA_FACTORS[shape]

    if shape == "block":
        net_sin = math.sin(theta) - friction_mu * math.cos(theta)
        if net_sin <= 0:
            return {
                "moves": False,
                "regime": "static_stick",
                "reason": f"tan({angle_deg:.2f} deg) = {math.tan(theta):.3f} <= mu_s ({friction_mu:.3f}); block stays stuck.",
            }
        accel = gravity_mag * net_sin
        regime = "sliding_block"
    else:
        # Pure rolling condition: tan(theta) <= mu_s * (1 + c_inertia) / c_inertia (when mu_s > 0)
        # If friction is 0, a round object slides frictionlessly at g*sin(theta).
        if friction_mu <= 1e-9:
            accel = gravity_mag * math.sin(theta)
            regime = "frictionless_slide"
        else:
            max_pure_roll_tan = friction_mu * (1.0 + c_inertia) / c_inertia
            if math.tan(theta) <= max_pure_roll_tan:
                accel = gravity_mag * math.sin(theta) / (1.0 + c_inertia)
                regime = "pure_rolling"
            else:
                accel = gravity_mag * (math.sin(theta) - friction_mu * math.cos(theta))
                regime = "rolling_with_slip"
                if accel <= 0:
                    return {"moves": False, "regime": "stalled"}

    travel_time_s = math.sqrt(2.0 * length_m / accel)
    exit_speed_m_s = accel * travel_time_s
    return {
        "moves": True,
        "regime": regime,
        "angle_deg": angle_deg,
        "length_m": length_m,
        "shape": shape,
        "inertia_factor": c_inertia,
        "acceleration_m_s2": round(accel, 6),
        "travel_time_s": round(travel_time_s, 6),
        "exit_speed_m_s": round(exit_speed_m_s, 6),
    }


def solve_spring(
    mass_kg: float,
    freq_hz: float | None = None,
    settle_s: float | None = None,
    damping_ratio: float = 0.25,
) -> dict[str, Any]:
    """Compute spring stiffness k and damping coefficient c from frequency or target 2% settle time."""
    if mass_kg <= 0:
        raise ValueError("mass_kg must be > 0.")
    if damping_ratio < 0:
        raise ValueError("damping_ratio must be >= 0.")
    if freq_hz is None and settle_s is None:
        raise ValueError("Provide either freq_hz or settle_s.")

    if freq_hz is not None:
        omega_n = 2.0 * math.pi * freq_hz
    else:
        zeta_eff = max(damping_ratio, 0.05)
        omega_n = 4.0 / (zeta_eff * float(settle_s))

    k = mass_kg * omega_n * omega_n
    c = 2.0 * damping_ratio * math.sqrt(mass_kg * k)

    if damping_ratio < 1.0 - 1e-6:
        regime = "underdamped"
        omega_d = omega_n * math.sqrt(1.0 - damping_ratio * damping_ratio)
        est_settle = 4.0 / (damping_ratio * omega_n) if damping_ratio > 0 else float("inf")
    elif abs(damping_ratio - 1.0) <= 1e-6:
        regime = "critically_damped"
        omega_d = 0.0
        est_settle = 4.0 / omega_n
    else:
        regime = "overdamped"
        omega_d = 0.0
        est_settle = 4.0 / ((damping_ratio - math.sqrt(damping_ratio * damping_ratio - 1.0)) * omega_n)

    return {
        "mass_kg": mass_kg,
        "natural_freq_hz": round(omega_n / (2.0 * math.pi), 4),
        "omega_n_rad_s": round(omega_n, 4),
        "damped_omega_rad_s": round(omega_d, 4),
        "damping_ratio": damping_ratio,
        "regime": regime,
        "stiffness_k_n_m": round(k, 4),
        "damping_c_n_s_m": round(c, 4),
        "approx_settle_2pct_s": round(est_settle, 4) if math.isfinite(est_settle) else None,
    }


def solve_domino_chain(
    height_m: float,
    thickness_m: float,
    spacing_m: float,
    count: int,
    gravity_mag: float = 9.81,
) -> dict[str, Any]:
    """Validate domino spacing geometry and estimate topple wave propagation timing."""
    if min(height_m, thickness_m, spacing_m) <= 0 or count < 2:
        raise ValueError("Dimensions must be positive and count >= 2.")
    feasible = thickness_m < spacing_m < (0.85 * height_m)
    warnings: list[str] = []
    if spacing_m <= thickness_m:
        warnings.append("spacing_m <= thickness_m: dominoes overlap at rest!")
    elif spacing_m >= height_m:
        warnings.append("spacing_m >= height_m: domino cannot reach the next domino!")
    elif spacing_m >= 0.85 * height_m:
        warnings.append("spacing_m is very wide (>85% of height); chain risks stalling mid-fall.")

    # Empirical Stronge/Van Leeuwen wave speed approximation v ~ 1.45 * sqrt(g * H) * (spacing/H)^0.25
    wave_speed = 1.45 * math.sqrt(gravity_mag * height_m) * min(1.2, max(0.4, (spacing_m / height_m) ** 0.25))
    total_length = (count - 1) * spacing_m
    total_duration_s = total_length / wave_speed

    return {
        "feasible": feasible,
        "count": count,
        "total_chain_length_m": round(total_length, 4),
        "recommended_spacing_range_m": [round(thickness_m * 1.5, 4), round(height_m * 0.65, 4)],
        "estimated_wave_speed_m_s": round(wave_speed, 4),
        "estimated_duration_s": round(total_duration_s, 4),
        "warnings": warnings,
    }


def simulate_scenario(scenario: dict[str, Any]) -> dict[str, Any]:
    """Run deterministic sub-stepped Velocity Verlet simulation and emit keyframes + sanity report."""
    fps = int(scenario.get("fps", 60))
    substeps = int(scenario.get("substeps_per_frame", 12))
    duration_s = float(scenario.get("duration_s", 3.0))
    up_axis = str(scenario.get("up_axis", "Z")).upper()
    up_idx = 2 if up_axis == "Z" else 1
    gravity = [float(x) for x in scenario.get("gravity_m_s2", [0.0, 0.0, -9.81] if up_axis == "Z" else [0.0, -9.81, 0.0])]
    floor_level = scenario.get("floor_level_m", 0.0)
    floor_restitution = float(scenario.get("floor_restitution", 0.6))
    floor_friction = float(scenario.get("floor_friction", 0.35))

    bodies_in = scenario.get("bodies", [])
    if not bodies_in:
        raise ValueError("Scenario must contain a non-empty 'bodies' list.")

    bodies: list[dict[str, Any]] = []
    id_to_idx: dict[str, int] = {}
    for i, b in enumerate(bodies_in):
        bid = str(b["id"])
        id_to_idx[bid] = i
        bodies.append({
            "id": bid,
            "mass": float(b.get("mass_kg", 1.0)),
            "radius": float(b.get("radius_m", 0.1)),
            "restitution": float(b.get("restitution", 0.6)),
            "drag_k": float(b.get("quad_drag_k", 0.0)),
            "linear_damping": float(b.get("linear_damping", 0.0)),
            "static": bool(b.get("static", False)),
            "pos": [float(x) for x in b.get("pos_m", [0.0, 0.0, 1.0])],
            "vel": [float(x) for x in b.get("vel_m_s", [0.0, 0.0, 0.0])],
            "sound_class": b.get("sound_class", "impact_generic"),
        })

    springs = scenario.get("springs", [])
    total_frames = max(1, math.ceil(duration_s * fps))
    dt = (1.0 / fps) / substeps

    frames: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    max_speed_seen = 0.0
    max_energy_seen = 0.0
    initial_energy = None
    last_contact_step: dict[tuple[str, str], int] = {}

    def compute_forces() -> list[list[float]]:
        forces = []
        for b in bodies:
            if b["static"]:
                forces.append([0.0, 0.0, 0.0])
                continue
            m = b["mass"]
            spd = _vec_norm(b["vel"])
            f = [
                m * gravity[k] - b["drag_k"] * spd * b["vel"][k] - b["linear_damping"] * m * b["vel"][k]
                for k in range(3)
            ]
            forces.append(f)

        for sp in springs:
            idx_a = id_to_idx[sp["a"]]
            pa = bodies[idx_a]["pos"]
            va = bodies[idx_a]["vel"]
            if "b" in sp and sp["b"] in id_to_idx:
                idx_b = id_to_idx[sp["b"]]
                pb = bodies[idx_b]["pos"]
                vb = bodies[idx_b]["vel"]
            else:
                idx_b = None
                pb = [float(x) for x in sp["anchor_m"]]
                vb = [0.0, 0.0, 0.0]

            delta = _vec_sub(pb, pa)
            dist = _vec_norm(delta)
            if dist > 1e-9:
                dir_ab = _vec_scale(delta, 1.0 / dist)
                rest = float(sp.get("rest_length_m", 0.0))
                k_val = float(sp["k_n_m"])
                c_val = float(sp.get("c_n_s_m", 0.0))
                rel_v = _vec_dot(_vec_sub(vb, va), dir_ab)
                mag = k_val * (dist - rest) + c_val * rel_v
                f_ab = _vec_scale(dir_ab, mag)
                if not bodies[idx_a]["static"]:
                    forces[idx_a] = _vec_add(forces[idx_a], f_ab)
                if idx_b is not None and not bodies[idx_b]["static"]:
                    forces[idx_b] = _vec_sub(forces[idx_b], f_ab)
        return forces

    def record_frame(frame_idx: int, t_s: float) -> None:
        nonlocal max_energy_seen, initial_energy
        total_ke = 0.0
        total_pe = 0.0
        body_states: dict[str, Any] = {}
        for b in bodies:
            spd = _vec_norm(b["vel"])
            ke = 0.0 if b["static"] else 0.5 * b["mass"] * spd * spd
            pe = 0.0 if b["static"] else -b["mass"] * _vec_dot(gravity, b["pos"])
            total_ke += ke
            total_pe += pe
            body_states[b["id"]] = {
                "pos_m": [round(x, 5) for x in b["pos"]],
                "vel_m_s": [round(x, 5) for x in b["vel"]],
                "speed_m_s": round(spd, 5),
            }
        tot_e = total_ke + total_pe
        if initial_energy is None:
            initial_energy = tot_e
        if tot_e > max_energy_seen:
            max_energy_seen = tot_e
        frames.append({
            "frame": frame_idx,
            "t_s": round(t_s, 5),
            "bodies": body_states,
            "total_ke_j": round(total_ke, 4),
            "total_pe_j": round(total_pe, 4),
            "total_energy_j": round(tot_e, 4),
        })

    record_frame(0, 0.0)
    forces = compute_forces()
    global_step = 0

    for frame_idx in range(1, total_frames + 1):
        for _ in range(substeps):
            global_step += 1
            t_cur = global_step * dt

            # Velocity Verlet half-step
            for i, b in enumerate(bodies):
                if b["static"]:
                    continue
                inv_m = 1.0 / b["mass"]
                for k in range(3):
                    b["vel"][k] += 0.5 * dt * forces[i][k] * inv_m
                    b["pos"][k] += dt * b["vel"][k]

            forces = compute_forces()
            for i, b in enumerate(bodies):
                if b["static"]:
                    continue
                inv_m = 1.0 / b["mass"]
                for k in range(3):
                    b["vel"][k] += 0.5 * dt * forces[i][k] * inv_m
                spd = _vec_norm(b["vel"])
                if spd > max_speed_seen:
                    max_speed_seen = spd

            # Sphere-sphere collisions
            n = len(bodies)
            for i in range(n):
                for j in range(i + 1, n):
                    a, b = bodies[i], bodies[j]
                    if a["static"] and b["static"]:
                        continue
                    diff = _vec_sub(b["pos"], a["pos"])
                    dist = _vec_norm(diff)
                    min_dist = a["radius"] + b["radius"]
                    if dist < min_dist and dist > 1e-9:
                        normal = _vec_scale(diff, 1.0 / dist)
                        overlap = min_dist - dist
                        inv_ma = 0.0 if a["static"] else 1.0 / a["mass"]
                        inv_mb = 0.0 if b["static"] else 1.0 / b["mass"]
                        inv_sum = inv_ma + inv_mb
                        if inv_sum <= 0:
                            continue
                        # Positional correction
                        a["pos"] = _vec_sub(a["pos"], _vec_scale(normal, overlap * (inv_ma / inv_sum)))
                        b["pos"] = _vec_add(b["pos"], _vec_scale(normal, overlap * (inv_mb / inv_sum)))

                        rel_v = _vec_sub(b["vel"], a["vel"])
                        vn = _vec_dot(rel_v, normal)
                        if vn < 0:
                            e = min(a["restitution"], b["restitution"])
                            j_imp = -(1.0 + e) * vn / inv_sum
                            imp_vec = _vec_scale(normal, j_imp)
                            if not a["static"]:
                                a["vel"] = _vec_sub(a["vel"], _vec_scale(imp_vec, inv_ma))
                            if not b["static"]:
                                b["vel"] = _vec_add(b["vel"], _vec_scale(imp_vec, inv_mb))

                            pair_key = (a["id"], b["id"])
                            if j_imp > 0.05 and global_step - last_contact_step.get(pair_key, -999) > max(2, substeps // 2):
                                last_contact_step[pair_key] = global_step
                                events.append({
                                    "frame": frame_idx,
                                    "t_s": round(t_cur, 4),
                                    "event": "body_collision",
                                    "actors": [a["id"], b["id"]],
                                    "impulse_ns": round(j_imp, 4),
                                    "sound_class": a["sound_class"],
                                })

            # Floor collision
            if floor_level is not None:
                for b in bodies:
                    if b["static"]:
                        continue
                    min_center = float(floor_level) + b["radius"]
                    if b["pos"][up_idx] < min_center:
                        b["pos"][up_idx] = min_center
                        vn = b["vel"][up_idx]
                        if vn < 0:
                            e = min(b["restitution"], floor_restitution)
                            # Suppress micro-bounce jitter below 0.05 m/s
                            new_vn = -e * vn if abs(vn) > 0.05 else 0.0
                            j_imp = b["mass"] * (new_vn - vn)
                            b["vel"][up_idx] = new_vn
                            # Apply tangential Coulomb friction impulse
                            tang = [b["vel"][k] if k != up_idx else 0.0 for k in range(3)]
                            tang_spd = _vec_norm(tang)
                            if tang_spd > 1e-6:
                                max_dv = floor_friction * j_imp / b["mass"]
                                factor = max(0.0, 1.0 - max_dv / tang_spd)
                                for k in range(3):
                                    if k != up_idx:
                                        b["vel"][k] *= factor
                            pair_key = (b["id"], "__floor__")
                            if j_imp > 0.05 and global_step - last_contact_step.get(pair_key, -999) > max(2, substeps // 2):
                                last_contact_step[pair_key] = global_step
                                events.append({
                                    "frame": frame_idx,
                                    "t_s": round(t_cur, 4),
                                    "event": "floor_impact",
                                    "actors": [b["id"], "floor"],
                                    "impulse_ns": round(j_imp, 4),
                                    "sound_class": b["sound_class"],
                                })

        record_frame(frame_idx, frame_idx / fps)

    # Energy sanity check (with small floating-point tolerance)
    energy_drift = 0.0
    if initial_energy is not None and abs(initial_energy) > 1e-6:
        energy_drift = (max_energy_seen - initial_energy) / max(1.0, abs(initial_energy))
    elif initial_energy is not None:
        energy_drift = max_energy_seen - initial_energy

    min_radius = min(b["radius"] for b in bodies)
    cfl_ratio = (max_speed_seen * dt) / min_radius if min_radius > 0 else 0.0

    sanity_warnings: list[str] = []
    if energy_drift > 0.03 and not springs:
        sanity_warnings.append(f"Energy drifted upward by {energy_drift * 100:.2f}% — raise substeps_per_frame.")
    if cfl_ratio > 0.5:
        sanity_warnings.append(f"CFL ratio {cfl_ratio:.2f} > 0.5 (fast tunneling risk) — raise substeps_per_frame.")

    return {
        "fps": fps,
        "substeps_per_frame": substeps,
        "duration_s": duration_s,
        "up_axis": up_axis,
        "events": events,
        "sanity_report": {
            "passed": len(sanity_warnings) == 0,
            "initial_energy_j": round(initial_energy or 0.0, 4),
            "max_energy_j": round(max_energy_seen, 4),
            "max_speed_m_s": round(max_speed_seen, 4),
            "cfl_ratio": round(cfl_ratio, 4),
            "warnings": sanity_warnings,
        },
        "frames": frames,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic physics solver & trajectory baker.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bal = sub.add_parser("ballistic", help="Solve exact initial velocity from start to target at time T.")
    p_bal.add_argument("--start", nargs=3, type=float, required=True)
    p_bal.add_argument("--target", nargs=3, type=float, required=True)
    p_bal.add_argument("--time", type=float, required=True)
    p_bal.add_argument("--gravity", nargs=3, type=float, default=[0.0, 0.0, -9.81])
    p_bal.add_argument("--mass", type=float, default=1.0)
    p_bal.add_argument("--drag-k", type=float, default=0.0)

    p_ramp = sub.add_parser("ramp", help="Solve incline rolling/sliding kinematics.")
    p_ramp.add_argument("--angle-deg", type=float, required=True)
    p_ramp.add_argument("--length", type=float, required=True)
    p_ramp.add_argument("--friction", type=float, default=0.0)
    p_ramp.add_argument("--gravity", type=float, default=9.81)
    p_ramp.add_argument("--shape", choices=sorted(SHAPE_INERTIA_FACTORS), default="sphere_solid")

    p_spr = sub.add_parser("spring", help="Compute spring stiffness k and damping c.")
    p_spr.add_argument("--mass", type=float, required=True)
    p_spr.add_argument("--freq-hz", type=float)
    p_spr.add_argument("--settle-s", type=float)
    p_spr.add_argument("--damping-ratio", type=float, default=0.25)

    p_dom = sub.add_parser("domino", help="Check domino spacing & cascade timing.")
    p_dom.add_argument("--height", type=float, required=True)
    p_dom.add_argument("--thickness", type=float, required=True)
    p_dom.add_argument("--spacing", type=float, required=True)
    p_dom.add_argument("--count", type=int, required=True)
    p_dom.add_argument("--gravity", type=float, default=9.81)

    p_sim = sub.add_parser("simulate", help="Simulate & bake a JSON scenario into frame-indexed keyframes.")
    p_sim.add_argument("--input", required=True, help="Input scenario JSON path.")
    p_sim.add_argument("--output", help="Optional output trajectory JSON path.")

    args = parser.parse_args(argv)
    if args.cmd == "ballistic":
        out = solve_ballistic(args.start, args.target, args.time, args.gravity, args.mass, args.drag_k)
        print(json.dumps(out, indent=2))
    elif args.cmd == "ramp":
        out = solve_ramp(args.angle_deg, args.length, args.friction, args.gravity, args.shape)
        print(json.dumps(out, indent=2))
    elif args.cmd == "spring":
        out = solve_spring(args.mass, args.freq_hz, args.settle_s, args.damping_ratio)
        print(json.dumps(out, indent=2))
    elif args.cmd == "domino":
        out = solve_domino_chain(args.height, args.thickness, args.spacing, args.count, args.gravity)
        print(json.dumps(out, indent=2))
    elif args.cmd == "simulate":
        with Path(args.input).open("r", encoding="utf-8") as fh:
            scenario = json.load(fh)
        out = simulate_scenario(scenario)
        if args.output:
            Path(args.output).write_text(json.dumps(out, indent=2), encoding="utf-8")
            print(json.dumps({"output": args.output, "events": len(out["events"]), "sanity_report": out["sanity_report"]}, indent=2))
        else:
            print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
