#!/usr/bin/env python3
"""Pure-stdlib validator for drift-logic Physics Specs (JSON, YAML subset, or Markdown w/ fenced YAML/JSON)."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "references" / "materials_db.json"

VALID_CLASSES = {
    "rigid_body",
    "brittle_rigid",
    "deformable_elastic",
    "cloth_thin_shell",
    "rope_cable",
    "liquid_fluid",
    "gas_smoke_fire",
    "granular_debris",
    "articulated_mechanism",
    "field_scientific",
}

VALID_ROLES = {"dynamic", "kinematic", "static", "field"}


def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    for i, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if i == 0 or line[i - 1].isspace():
                return line[:i]
    return line


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts: list[str] = []
    depth = 0
    in_single = False
    in_double = False
    start = 0
    for i, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == sep and depth == 0:
                parts.append(text[start:i].strip())
                start = i + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_scalar(val: str) -> Any:
    s = val.strip()
    if not s or s in ("null", "Null", "NULL", "~"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        return s[1:-1]
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(p) for p in _split_top_level(inner)]
    if s.startswith("{") and s.endswith("}"):
        inner = s[1:-1].strip()
        if not inner:
            return {}
        out: dict[str, Any] = {}
        for pair in _split_top_level(inner):
            if ":" not in pair:
                raise ValueError(f"Invalid inline mapping entry: {pair!r}")
            k, v = pair.split(":", 1)
            out[str(_parse_scalar(k.strip()))] = _parse_scalar(v.strip())
        return out
    try:
        if re.fullmatch(r"[+-]?\d+", s):
            return int(s)
        if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?", s):
            return float(s)
    except ValueError:
        pass
    return s


def _split_kv(text: str) -> tuple[str, str] | None:
    in_single = False
    in_double = False
    for i, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if i + 1 == len(text) or text[i + 1].isspace():
                return text[:i].strip(), text[i + 1 :].strip()
    return None


def parse_yaml_subset(text: str) -> Any:
    """Parse an indentation-based YAML subset cleanly with zero external dependencies."""
    raw_lines = text.splitlines()
    tokens: list[tuple[int, str]] = []
    for raw in raw_lines:
        cleaned = _strip_yaml_comment(raw).rstrip()
        if not cleaned.strip():
            continue
        if cleaned.strip() in ("---", "..."):
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        tokens.append((indent, cleaned.lstrip(" ")))

    if not tokens:
        return {}

    def parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        if idx >= len(tokens):
            return {}, idx
        first_indent, first_content = tokens[idx]
        if first_content.startswith("- ") or first_content == "-":
            items: list[Any] = []
            list_indent = first_indent
            while idx < len(tokens):
                ind, content = tokens[idx]
                if ind < list_indent or (not content.startswith("- ") and content != "-"):
                    break
                if ind > list_indent:
                    raise ValueError(f"Unexpected indentation in list near {content!r}")
                rest = content[1:].strip() if content == "-" else content[2:].strip()
                idx += 1
                if not rest:
                    child, idx = parse_block(idx, list_indent + 1)
                    items.append(child)
                else:
                    kv = _split_kv(rest)
                    if kv is not None:
                        k, v = kv
                        item_dict: dict[str, Any] = {}
                        key = str(_parse_scalar(k))
                        if v:
                            item_dict[key] = _parse_scalar(v)
                        else:
                            child, idx = parse_block(idx, list_indent + 2)
                            item_dict[key] = child
                        # Collect sibling keys indented deeper than `-`
                        while idx < len(tokens) and tokens[idx][0] > list_indent:
                            sub_ind, sub_content = tokens[idx]
                            sub_kv = _split_kv(sub_content)
                            if sub_kv is None:
                                break
                            sk, sv = sub_kv
                            idx += 1
                            skey = str(_parse_scalar(sk))
                            if sv:
                                item_dict[skey] = _parse_scalar(sv)
                            else:
                                schild, idx = parse_block(idx, sub_ind + 1)
                                item_dict[skey] = schild
                        items.append(item_dict)
                    else:
                        items.append(_parse_scalar(rest))
            return items, idx

        mapping: dict[str, Any] = {}
        map_indent = first_indent
        while idx < len(tokens):
            ind, content = tokens[idx]
            if ind < map_indent:
                break
            if ind > map_indent:
                raise ValueError(f"Unexpected indentation in mapping near {content!r}")
            kv = _split_kv(content)
            if kv is None:
                raise ValueError(f"Expected key: value near {content!r}")
            k, v = kv
            idx += 1
            key = str(_parse_scalar(k))
            if v:
                mapping[key] = _parse_scalar(v)
            else:
                if idx < len(tokens) and (
                    tokens[idx][0] > map_indent
                    or (tokens[idx][0] == map_indent and tokens[idx][1].startswith("- "))
                ):
                    child, idx = parse_block(idx, map_indent + (0 if tokens[idx][1].startswith("- ") else 1))
                    mapping[key] = child
                else:
                    mapping[key] = {}
        return mapping, idx

    parsed, _ = parse_block(0, 0)
    return parsed


def load_spec_from_text(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("{"):
        data = json.loads(stripped)
        if not isinstance(data, dict):
            raise ValueError("Top-level JSON spec must be an object.")
        return data

    # Extract fenced yaml or json block if Markdown
    fenced_blocks = re.findall(r"```(yaml|yml|json)\s*\n(.*?)\n```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced_blocks:
        for lang, body in fenced_blocks:
            if lang.lower() == "json":
                obj = json.loads(body)
            else:
                obj = parse_yaml_subset(body)
            if isinstance(obj, dict) and ("world" in obj or "actors" in obj):
                return obj
        # Fallback to first dict block
        lang, body = fenced_blocks[0]
        obj = json.loads(body) if lang.lower() == "json" else parse_yaml_subset(body)
        if isinstance(obj, dict):
            return obj

    obj = parse_yaml_subset(text)
    if not isinstance(obj, dict):
        raise ValueError("Top-level Physics Spec must be a YAML/JSON mapping.")
    return obj


def _load_hollow_keywords() -> list[str]:
    if DB_PATH.exists():
        with DB_PATH.open("r", encoding="utf-8") as fh:
            return json.load(fh).get("hollow_shape_keywords", [])
    return ["cup", "bowl", "spiral", "funnel", "pipe", "ring", "tunnel", "hollow"]


def _min_dimension(actor: dict[str, Any]) -> float | None:
    if isinstance(actor.get("min_dimension_m"), (int, float)) and actor["min_dimension_m"] > 0:
        return float(actor["min_dimension_m"])
    dims = actor.get("dimensions_m")
    if isinstance(dims, dict):
        vals = [float(v) for v in dims.values() if isinstance(v, (int, float)) and v > 0]
        if vals:
            return min(vals)
    return None


def _actor_speed(actor: dict[str, Any]) -> float:
    if isinstance(actor.get("initial_speed_m_s"), (int, float)):
        return abs(float(actor["initial_speed_m_s"]))
    vel = actor.get("initial_velocity_m_s") or actor.get("velocity_m_s")
    if isinstance(vel, list) and len(vel) >= 2 and all(isinstance(x, (int, float)) for x in vel):
        return math.sqrt(sum(float(x) ** 2 for x in vel))
    return 0.0


def validate_spec(spec: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    hollow_keywords = _load_hollow_keywords()

    for section in ("world", "actors", "causal_timeline", "solver_guards"):
        if section not in spec:
            errors.append(f"Missing required top-level section '{section}'.")

    world = spec.get("world") if isinstance(spec.get("world"), dict) else {}
    fps = world.get("fps", 60)
    substeps = world.get("substeps_per_frame", 10)
    if not isinstance(fps, (int, float)) or fps < 24:
        errors.append(f"world.fps must be >= 24 (got {fps!r}).")
    if not isinstance(substeps, (int, float)) or substeps < 1:
        errors.append(f"world.substeps_per_frame must be >= 1 (got {substeps!r}).")

    up_axis = str(world.get("up_axis", "Z")).upper()
    gravity = world.get("gravity_m_s2")
    zero_g = bool(world.get("zero_g", False))
    gravity_mode = str(world.get("gravity_mode", "uniform")).lower()
    has_gravity = False
    if not zero_g and gravity_mode == "uniform":
        if not isinstance(gravity, list) or len(gravity) != 3 or not all(isinstance(x, (int, float)) for x in gravity):
            errors.append(f"world.gravity_m_s2 must be a 3-element vector [gx, gy, gz] (got {gravity!r}).")
        else:
            mag = math.sqrt(sum(float(x) ** 2 for x in gravity))
            has_gravity = mag > 1e-6
            if up_axis == "Z" and gravity[2] >= 0 and abs(gravity[1]) > abs(gravity[2]):
                warnings.append("world.up_axis is 'Z' (Blender convention), but gravity points along Y.")
            elif up_axis == "Y" and gravity[1] >= 0 and abs(gravity[2]) > abs(gravity[1]):
                warnings.append("world.up_axis is 'Y' (Web/Manim convention), but gravity points along Z.")

    actors = spec.get("actors")
    actor_ids: set[str] = set()
    dynamic_masses: list[tuple[str, float]] = []
    has_static_support = False

    if not isinstance(actors, list) or not actors:
        errors.append("'actors' must be a non-empty list.")
        actors = []

    dt_substep = 1.0 / (float(fps) * float(substeps)) if isinstance(fps, (int, float)) and fps > 0 and isinstance(substeps, (int, float)) and substeps > 0 else 1.0 / 600.0

    for idx, actor in enumerate(actors):
        if not isinstance(actor, dict):
            errors.append(f"actors[{idx}] must be a mapping.")
            continue
        aid = str(actor.get("id", f"actor_{idx}"))
        if "id" not in actor:
            errors.append(f"actors[{idx}] is missing required field 'id'.")
        elif aid in actor_ids:
            errors.append(f"Duplicate actor id '{aid}'.")
        actor_ids.add(aid)

        pclass = actor.get("physics_class")
        if pclass not in VALID_CLASSES:
            errors.append(f"Actor '{aid}' has invalid physics_class '{pclass}'. Valid: {sorted(VALID_CLASSES)}.")

        role = actor.get("role", "dynamic")
        if role not in VALID_ROLES:
            errors.append(f"Actor '{aid}' has invalid role '{role}'. Valid: {sorted(VALID_ROLES)}.")
        if role in ("static", "field"):
            has_static_support = True

        mass = actor.get("mass_kg")
        areal_mass = actor.get("areal_density_kg_m2")
        linear_mass = actor.get("linear_density_kg_m")
        if role == "dynamic" and pclass in ("rigid_body", "brittle_rigid", "articulated_mechanism"):
            if not isinstance(mass, (int, float)) or mass <= 0:
                errors.append(f"Dynamic actor '{aid}' ({pclass}) must have mass_kg > 0 (got {mass!r}).")
            else:
                dynamic_masses.append((aid, float(mass)))
        elif role == "dynamic" and pclass in ("deformable_elastic",):
            if not isinstance(mass, (int, float)) or mass <= 0:
                warnings.append(f"Dynamic deformable actor '{aid}' should specify mass_kg > 0.")
            else:
                dynamic_masses.append((aid, float(mass)))
        elif pclass in ("cloth_thin_shell",) and role == "dynamic" and mass is None and areal_mass is None:
            warnings.append(f"Cloth actor '{aid}' should specify mass_kg or areal_density_kg_m2.")
        elif pclass in ("rope_cable",) and role == "dynamic" and mass is None and linear_mass is None:
            warnings.append(f"Rope actor '{aid}' should specify mass_kg or linear_density_kg_m.")

        restitution = actor.get("restitution")
        if restitution is not None:
            if not isinstance(restitution, (int, float)) or restitution < 0:
                errors.append(f"Actor '{aid}' restitution must be >= 0 (got {restitution!r}).")
            elif restitution > 1.0 and not actor.get("stylized", False):
                errors.append(
                    f"Actor '{aid}' restitution {restitution} > 1.0 injects fake energy! Set <= 1.0 or explicitly mark stylized: true."
                )

        friction = actor.get("friction", actor.get("friction_static"))
        if friction is not None and (not isinstance(friction, (int, float)) or friction < 0):
            errors.append(f"Actor '{aid}' friction must be >= 0 (got {friction!r}).")

        # Hollow / concave convex-hull trap (word-boundary match avoids 'bowling' matching 'bowl' or 'spring' matching 'ring')
        cshape = str(actor.get("collision_shape", "")).upper()
        name_blob = f"{aid} {actor.get('name', '')} {actor.get('shape', '')}".lower().replace("-", " ").replace("_", " ")
        looks_hollow = bool(actor.get("is_hollow_or_concave", False)) or any(
            re.search(rf"\b{re.escape(kw.lower().replace('_', ' '))}(?:e?s)?\b", name_blob) is not None
            for kw in hollow_keywords
        )
        if looks_hollow and cshape == "CONVEX_HULL":
            errors.append(
                f"Hollow/concave actor '{aid}' uses collision_shape 'CONVEX_HULL', which seals openings! Use 'MESH' or 'COMPOUND'."
            )

        # Damping guard for elastic/cloth/rope
        if pclass in ("deformable_elastic", "cloth_thin_shell", "rope_cable"):
            has_damp = any(
                isinstance(actor.get(k), (int, float)) and actor.get(k) > 0
                for k in ("damping_ratio", "linear_damping", "air_drag", "angular_damping")
            )
            if not has_damp:
                warnings.append(f"Actor '{aid}' ({pclass}) lacks positive damping (risk of endless jitter or blow-up).")

        # Brittle fracture threshold guard
        if pclass == "brittle_rigid" and actor.get("fracture_threshold_impulse_ns") is None:
            warnings.append(f"Brittle actor '{aid}' has no 'fracture_threshold_impulse_ns' defined.")

        # Anti-tunneling CFL check
        speed = _actor_speed(actor)
        min_dim = _min_dimension(actor)
        ccd = bool(actor.get("ccd", False))
        if speed > 0 and min_dim is not None and not ccd:
            travel = speed * dt_substep
            if travel > 0.5 * min_dim:
                rec_substeps = math.ceil((speed / (0.5 * min_dim)) / float(fps))
                errors.append(
                    f"Tunneling risk on '{aid}': moves {travel:.4f} m/substep (> 50% of min_dimension {min_dim:.4f} m). "
                    f"Raise world.substeps_per_frame to >= {rec_substeps} or set ccd: true."
                )

    if has_gravity and not has_static_support:
        warnings.append(
            "Gravity is enabled but no static/field support actor (e.g. floor, ground, ramp, orbit) is present."
        )

    if len(dynamic_masses) >= 2:
        min_name, min_m = min(dynamic_masses, key=lambda x: x[1])
        max_name, max_m = max(dynamic_masses, key=lambda x: x[1])
        ratio = max_m / min_m
        if ratio > 100.0 and float(substeps) < 24:
            warnings.append(
                f"High dynamic mass ratio ({max_name}={max_m} kg vs {min_name}={min_m} kg, {ratio:.0f}:1) with substeps_per_frame={substeps}. "
                f"Recommend substeps_per_frame >= 48 and solver_iterations >= 20."
            )

    timeline = spec.get("causal_timeline")
    if not isinstance(timeline, list) or not timeline:
        errors.append("'causal_timeline' must be a non-empty list of timestamped causal events.")
    else:
        prev_t = -1.0
        for idx, ev in enumerate(timeline):
            if not isinstance(ev, dict):
                errors.append(f"causal_timeline[{idx}] must be a mapping.")
                continue
            t_val = ev.get("t_s")
            frame_val = ev.get("frame")
            if t_val is None and frame_val is None:
                errors.append(f"causal_timeline[{idx}] must specify 't_s' or 'frame'.")
            if isinstance(t_val, (int, float)):
                if t_val < 0:
                    errors.append(f"causal_timeline[{idx}].t_s must be >= 0.")
                elif t_val < prev_t:
                    warnings.append(f"causal_timeline[{idx}].t_s ({t_val}) is earlier than previous event ({prev_t}).")
                prev_t = float(t_val)
            for key in ("actors", "actor"):
                ref = ev.get(key)
                if isinstance(ref, str) and ref not in actor_ids:
                    warnings.append(f"causal_timeline[{idx}] references unknown actor '{ref}'.")
                elif isinstance(ref, list):
                    for item in ref:
                        if isinstance(item, str) and item not in actor_ids:
                            warnings.append(f"causal_timeline[{idx}] references unknown actor '{item}'.")

    return {
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "actor_count": len(actor_ids),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a drift-logic Physics Spec (YAML, JSON, or Markdown).")
    parser.add_argument("spec_file", help="Path to .yaml, .json, or .md containing a Physics Spec.")
    parser.add_argument("--json", action="store_true", help="Print validation result as JSON.")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as errors (exit code 1).")
    args = parser.parse_args(argv)

    path = Path(args.spec_file)
    if not path.exists():
        print(f"File not found: {path}", file=sys.stderr)
        return 2

    try:
        spec = load_spec_from_text(path.read_text(encoding="utf-8"))
    except Exception as exc:
        if args.json:
            print(json.dumps({"valid": False, "error_count": 1, "errors": [str(exc)], "warnings": []}, indent=2))
        else:
            print(f"PARSE ERROR: {exc}", file=sys.stderr)
        return 1

    report = validate_spec(spec)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["valid"] else "FAIL"
        print(f"[{status}] actors={report['actor_count']} errors={report['error_count']} warnings={report['warning_count']}")
        for e in report["errors"]:
            print(f"  ERROR: {e}")
        for w in report["warnings"]:
            print(f"  WARNING: {w}")

    if not report["valid"] or (args.strict and report["warning_count"] > 0):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
