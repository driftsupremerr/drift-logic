#!/usr/bin/env python3
"""Auto-categorize object phrases into SI physics defaults, collision shapes, and PBR/SFX hints."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "references" / "materials_db.json"

MATERIAL_ALIASES: dict[str, str] = {
    "glass": "glass",
    "crystal": "glass",
    "wooden": "wood_hard",
    "wood": "wood_hard",
    "oak": "wood_hard",
    "maple": "wood_hard",
    "pine": "wood_hard",
    "balsa": "wood_balsa",
    "cork": "wood_balsa",
    "ceramic": "ceramic",
    "porcelain": "ceramic",
    "clay": "ceramic",
    "terracotta": "ceramic",
    "ice": "ice",
    "frozen": "ice",
    "steel": "steel",
    "iron": "steel",
    "metal": "steel",
    "chrome": "steel",
    "titanium": "steel",
    "copper": "copper",
    "brass": "copper",
    "bronze": "copper",
    "gold": "copper",
    "aluminum": "aluminum",
    "aluminium": "aluminum",
    "tin": "aluminum",
    "stone": "stone",
    "rock": "stone",
    "granite": "stone",
    "concrete": "stone",
    "cement": "stone",
    "brick": "brick",
    "plastic": "plastic_hard",
    "acrylic": "plastic_hard",
    "pvc": "plastic_hard",
    "cardboard": "cardboard",
    "carton": "cardboard",
    "rubber": "rubber",
    "silicone": "rubber",
    "elastic": "rubber",
    "jelly": "jelly",
    "jello": "jelly",
    "gelatin": "jelly",
    "slime": "jelly",
    "foam": "foam",
    "sponge": "foam",
    "silk": "silk",
    "satin": "silk",
    "chiffon": "silk",
    "cotton": "cotton",
    "linen": "cotton",
    "fabric": "cotton",
    "cloth": "cotton",
    "wool": "cotton",
    "denim": "denim",
    "canvas": "denim",
    "leather": "denim",
    "paper": "paper",
    "origami": "paper",
    "foil": "paper",
    "rope": "rope",
    "cord": "rope",
    "twine": "rope",
    "string": "rope",
    "chain": "rope",
    "cable": "rope",
    "wire": "rope",
    "water": "water",
    "rain": "water",
    "milk": "water",
    "juice": "water",
    "honey": "honey",
    "syrup": "honey",
    "molasses": "honey",
    "lava": "honey",
    "magma": "honey",
    "oil": "oil",
    "paint": "oil",
    "smoke": "smoke",
    "steam": "smoke",
    "fog": "smoke",
    "mist": "smoke",
    "dust": "smoke",
    "fire": "fire",
    "flame": "fire",
    "explosion": "fire",
    "sand": "sand",
    "gravel": "sand",
    "dirt": "sand",
    "soil": "sand",
    "salt": "sand",
    "sugar": "sand",
    "snow": "snow",
    "powder": "snow",
}


def load_db(db_path: Path = DB_PATH) -> dict[str, Any]:
    with db_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _matches_hollow_keyword(text: str, hollow_keywords: list[str]) -> bool:
    norm = text.lower().replace("-", " ").replace("_", " ")
    for hw in hollow_keywords:
        hw_norm = hw.lower().replace("_", " ")
        if re.search(rf"\b{re.escape(hw_norm)}(?:e?s)?\b", norm):
            return True
    return False


def _find_best_key(query_lower: str, keys: list[str]) -> str | None:
    """Return longest matching preset/alias key present on word boundaries."""
    norm = query_lower.replace("-", " ").replace("_", " ")
    matches: list[str] = []
    for k in keys:
        k_norm = k.lower().replace("_", " ")
        if re.search(rf"\b{re.escape(k_norm)}(?:e?s)?\b", norm):
            matches.append(k)
    if not matches:
        return None
    return max(matches, key=len)


def lookup_object(query: str, db: dict[str, Any] | None = None) -> dict[str, Any]:
    """Categorize an arbitrary object phrase into SI physics defaults."""
    if db is None:
        db = load_db()

    q = query.strip().lower()
    if not q:
        raise ValueError("Query must be a non-empty object or material description.")

    materials: dict[str, Any] = db["materials"]
    presets: dict[str, Any] = db["object_presets"]
    hollow_keywords: list[str] = db["hollow_shape_keywords"]

    matched_preset_key = _find_best_key(q, list(presets.keys()))
    matched_alias_key = _find_best_key(q, list(MATERIAL_ALIASES.keys()))
    matched_material_key = (
        MATERIAL_ALIASES[matched_alias_key]
        if matched_alias_key
        else (presets[matched_preset_key]["material"] if matched_preset_key else None)
    )

    is_hollow = _matches_hollow_keyword(q, hollow_keywords)
    if matched_preset_key and presets[matched_preset_key].get("is_hollow_or_concave"):
        is_hollow = True

    if matched_material_key and matched_material_key in materials:
        mat = dict(materials[matched_material_key])
    else:
        matched_material_key = "wood_hard"
        mat = dict(materials["wood_hard"])

    result: dict[str, Any] = {
        "query": query,
        "matched_preset": matched_preset_key,
        "matched_material": matched_material_key,
        "physics_class": mat["physics_class"],
        "role": "dynamic",
        "is_hollow_or_concave": is_hollow,
        "collision_shape": "MESH" if is_hollow else "CONVEX_HULL",
        "properties": {k: v for k, v in mat.items() if k not in ("physics_class", "pbr")},
        "pbr_alignment": mat.get("pbr", {}),
        "notes": [],
    }

    if matched_preset_key:
        preset = presets[matched_preset_key]
        # Preserve preset structural form & dimensions, but honor explicit material override if different
        material_overridden = (
            matched_alias_key is not None
            and MATERIAL_ALIASES[matched_alias_key] != preset.get("material")
        )
        if not material_overridden:
            result["physics_class"] = preset.get("physics_class", result["physics_class"])
        else:
            # e.g. "wooden cup" shouldn't shatter like glass unless brittle material selected
            if mat["physics_class"] != "brittle_rigid" and preset.get("physics_class") == "brittle_rigid":
                result["physics_class"] = mat["physics_class"]
            else:
                result["physics_class"] = preset.get("physics_class", mat["physics_class"])

        if "role" in preset:
            result["role"] = preset["role"]
        if "collision_shape" in preset:
            result["collision_shape"] = preset["collision_shape"]
        if "dimensions_m" in preset:
            result["dimensions_m"] = preset["dimensions_m"]
        if "typical_mass_kg" in preset:
            if material_overridden and preset.get("material") in materials:
                base_rho = materials[preset["material"]].get("density_kg_m3")
                new_rho = mat.get("density_kg_m3")
                if base_rho and new_rho and preset["typical_mass_kg"] > 0:
                    scaled_mass = preset["typical_mass_kg"] * (new_rho / base_rho)
                    result["typical_mass_kg"] = round(scaled_mass, 4)
                    result["notes"].append(
                        f"Mass scaled from '{preset['material']}' ({base_rho} kg/m^3) to '{matched_material_key}' ({new_rho} kg/m^3)."
                    )
                else:
                    result["typical_mass_kg"] = preset["typical_mass_kg"]
            else:
                result["typical_mass_kg"] = preset["typical_mass_kg"]

        for extra_key in (
            "restitution",
            "friction_static",
            "rolling_friction",
            "air_drag_cd",
            "fracture_threshold_impulse_ns",
            "joint_type",
            "joint_limits_deg",
            "spring_k_n_m",
            "damping_ratio",
            "governing_law",
            "pin_top_edge",
            "pin_left_edge",
            "aerodynamic_lift_drag",
        ):
            if extra_key in preset and not (material_overridden and extra_key in ("restitution", "friction_static", "rolling_friction")):
                result["properties"][extra_key] = preset[extra_key]

    if is_hollow:
        result["collision_shape"] = "MESH"
        result["notes"].append(
            "Hollow/concave form detected: use MESH (or compound wall colliders), NEVER CONVEX_HULL."
        )

    if result["physics_class"] == "brittle_rigid" and "fracture_threshold_impulse_ns" in result["properties"]:
        result["notes"].append(
            f"Brittle body: trigger fracture swap/breakable constraints above ~{result['properties']['fracture_threshold_impulse_ns']} N*s impulse."
        )

    if result["physics_class"] == "cloth_thin_shell":
        result["collision_shape"] = "MESH"
        result["notes"].append("Cloth/thin-shell: add COLLISION modifier on rigid objects this cloth touches.")

    if matched_preset_key is None and matched_alias_key is None:
        result["notes"].append(
            "No exact preset or material keyword matched; fell back to 'wood_hard' rigid_body defaults. Adjust density/mass to match object."
        )

    return result


def format_markdown(res: dict[str, Any]) -> str:
    lines = [
        f"### Physics Lookup: `{res['query']}`",
        f"- **Physics Class**: `{res['physics_class']}` (`role: {res['role']}`)",
        f"- **Material Profile**: `{res['matched_material']}` (preset: `{res['matched_preset'] or 'none'}`)",
        f"- **Collision Shape**: `{res['collision_shape']}` (`is_hollow_or_concave: {str(res['is_hollow_or_concave']).lower()}`)",
    ]
    if "typical_mass_kg" in res:
        lines.append(f"- **Typical Mass**: `{res['typical_mass_kg']} kg`")
    if "dimensions_m" in res:
        lines.append(f"- **Dimensions (m)**: `{json.dumps(res['dimensions_m'])}`")
    lines.append(f"- **Properties**: `{json.dumps(res['properties'])}`")
    lines.append(f"- **PBR & SFX Alignment**: `{json.dumps(res['pbr_alignment'])}`")
    for note in res["notes"]:
        lines.append(f"- **Guard**: {note}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auto-categorize objects into SI physics parameters.")
    parser.add_argument("queries", nargs="*", help="Object or material descriptions (e.g. 'glass cup' 'bowling ball').")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of Markdown.")
    parser.add_argument("--list", action="store_true", help="List available materials and object presets.")
    args = parser.parse_args(argv)

    db = load_db()
    if args.list:
        payload = {
            "materials": sorted(db["materials"].keys()),
            "object_presets": sorted(db["object_presets"].keys()),
        }
        print(json.dumps(payload, indent=2))
        return 0

    if not args.queries:
        parser.error("Provide at least one object query or pass --list.")

    results = [lookup_object(q, db) for q in args.queries]
    if args.json:
        print(json.dumps(results if len(results) > 1 else results[0], indent=2))
    else:
        print("\n\n".join(format_markdown(r) for r in results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
