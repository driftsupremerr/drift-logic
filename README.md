# Drift Logic

An AI agent skill (`drift-logic`) that eliminates verbose physics prompting for **AI-coded videos and animations**.

Instead of forcing you to spell out gravity, mass ratios, friction, collision hulls, fracture limits, substeps, or differential equations in every prompt, `drift-logic` teaches an AI agent to:

1. **Auto-categorize objects into 10 physics classes** (`rigid_body`, `brittle_rigid`, `deformable_elastic`, `cloth_thin_shell`, `rope_cable`, `liquid_fluid`, `gas_smoke_fire`, `granular_debris`, `articulated_mechanism`, `field_scientific`) with SI dimensions, material properties, collision shapes, and PBR/SFX alignment.
2. **Generate and validate a structured Physics Blueprint (`Physics Spec`)** with causal timelines and failure guards before writing a single line of scene code (usable both standalone for other AI tools and as Stage 1 of full code generation).
3. **Solve exact choreography & verify physics deterministically** using zero-dependency Python tools (`material_lookup.py`, `validate_spec.py`, `physics_solver.py`)—catching hollow `CONVEX_HULL` traps, tunneling, unstable mass ratios, and missing damping.
4. **Emit verified simulation code** across **Blender (`bpy` / Blender Lab MCP)**, **Python (`Manim`, `Pymunk`, `PyBullet`)**, and **Web (`Three.js + Rapier`, `HTML5 Canvas`, `Remotion`)**, complete with impulse-driven camera shake, debris/splash triggers, motion blur, and frame-exact SFX hooks.

---

## Repository Layout

```text
skills/drift-logic/
├── SKILL.md                          # Core two-stage physics reasoning & coding workflow
├── references/
│   ├── materials_db.json             # SI materials & object presets catalog
│   ├── object-taxonomy.md            # 10 physics classes + compositional Material + Form rules
│   ├── blender-physics.md            # Blender bpy & Blender Lab MCP simulation guide
│   ├── python-sim.md                 # Manim, Pymunk, PyBullet & RK4/Verlet integrators
│   ├── web-physics.md                # Three.js + Rapier, HTML5 Canvas, Remotion deterministic baking
│   └── physics-to-cinematics.md      # Camera shake, debris, motion blur, SFX & PBR alignment
├── scripts/
│   ├── material_lookup.py            # Compositional object -> SI physics lookup CLI
│   ├── validate_spec.py              # Zero-dependency YAML/JSON/Markdown Physics Spec validator
│   ├── physics_solver.py             # Ballistic aim solver, ramp/spring/domino math & Verlet baker
│   └── test_drift_logic.py           # Unit test suite (Python 3.12 stdlib)
└── evals/
    └── evals.json                    # Benchmark evaluation prompts
```

---

## Installation

### Using `skills` CLI
```bash
npx skills add driftsupremerr/drift-logic
```

### Manual Installation (Antigravity / Claude Code / Agent Skills)
Copy `skills/drift-logic` into your global or project skills folder:
- **Antigravity (Global)**: `~/.gemini/config/skills/drift-logic`
- **Project-local**: `.agents/skills/drift-logic`

---

## Quick CLI Examples (Zero Dependencies — Python 3.10+ Stdlib)

```bash
# Auto-categorize objects from a prompt
python skills/drift-logic/scripts/material_lookup.py "glass cup" "bowling ball" "silk curtain"

# Solve exact launch velocity so a basketball hits a target at t = 1.2s
python skills/drift-logic/scripts/physics_solver.py ballistic \
  --start 0 0 1 --target 4.5 0 2.0 --time 1.2 --mass 0.625 --drag-k 0.02

# Validate a Physics Spec before coding
python skills/drift-logic/scripts/validate_spec.py path/to/physics_spec.md

# Run the unit test suite
python -m unittest discover -s skills/drift-logic/scripts -p "test_*.py" -v
```
