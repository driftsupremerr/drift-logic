---
name: drift-logic
description: Infer, structure, and simulate complete physics logic for AI-coded videos and animations across Blender (bpy/MCP), Python (Manim, Pymunk, PyBullet), and Web (Three.js/Rapier, Canvas, Remotion). Use whenever generating coded video scenes, simulations, or physics blueprints where objects fall, collide, bounce, fracture, swing, drape, flow, orbit, or interact—even if the user gives only a visual story prompt without specifying physics rules, materials, forces, or equations. Automatically categorizes objects into physics classes with SI properties, builds a structured Physics Spec and causal event timeline, computes goal-directed/choreographed trajectories, prevents solver failures (tunneling, convex-hull traps, exploding stacks), derives camera-shake/debris/SFX/PBR hooks, and verifies simulation sanity before final output.
---

# Drift Logic — Physics Reasoning & Simulation for AI-Coded Videos

Turn brief visual scene prompts into physically grounded, verified video code and blueprints—without requiring the user to explain gravity, friction, collisions, fracture limits, or solver stability in their prompt.

## Core Operating Principle

When an AI writes video code directly from a story prompt (*"a bowling ball rolls down a ramp into a glass cup on a table"*), it fails for predictable reasons: objects float in slow motion due to non-SI scale, balls bounce off invisible convex lids on cups, fast movers tunnel through walls, stacks explode at frame 1, or Manim/Remotion animations fake gravity with `smooth()` easing.

Solve this with a strict **two-stage pipeline** before writing rendering code:
1. **Stage 1 — Physics Blueprint (`Physics Spec`)**: Auto-categorize every object, assign SI properties, map causal events and failure guards, and validate the spec.
2. **Stage 2 — Hybrid Physics-to-Code Execution**: Solve exact choreography math, implement using the target engine's native physics solver or a deterministic integrator, bake/verify trajectories, and wire physics-coupled camera/debris/SFX/PBR hooks.

> **Do not interrupt the user with physics questionnaires** for underspecified prompts. Auto-infer realistic SI defaults immediately. Only switch to goal-directed solving (`physics_solver.py`) when the prompt implies a specific hit or beat, or stylized elasticity when the prompt signals cartoon/exaggerated motion.

---

## Stage 1: Build & Validate the Physics Blueprint

### Step 1.1: Auto-Categorize Every Mentioned Object
Read [Object Taxonomy](references/object-taxonomy.md) when classifying edge-case objects, and query the bundled SI catalog for every prop in the scene:

```bash
python scripts/material_lookup.py "glass cup" "bowling ball" "wooden ramp"
```

Every object maps to one of **10 physics classes**:
`rigid_body`, `brittle_rigid`, `deformable_elastic`, `cloth_thin_shell`, `rope_cable`, `liquid_fluid`, `gas_smoke_fire`, `granular_debris`, `articulated_mechanism`, or `field_scientific`.

Apply the **Compositional Inference Rule**:
- **Material** sets density, restitution, friction, damping, fracture threshold, and PBR alignment.
- **Form** sets `collision_shape` and `role`: hollow/concave items (`cup`, `bowl`, `spiral`, `pipe`, `funnel`, `ring`, `gear`) **must** use `MESH` or `COMPOUND` colliders—never `CONVEX_HULL`.
- **Environment** supports (`floor`, `table`, `ramp`, `ground`) default to `role: static` unless actively tipped or broken.

### Step 1.2: Emit the Structured Markdown + YAML Physics Spec
Construct the spec using this structure (consistent across Blender `Z-up` and Web/Manim `Y-up`):

```yaml
world:
  fps: 60
  substeps_per_frame: 24         # Raise >= 48 for fast impacts or mass ratios > 100:1
  up_axis: Z                     # Z for Blender/PyBullet; Y for Three.js/Manim/Canvas
  gravity_m_s2: [0.0, 0.0, -9.81]
  choreography_mode: realistic   # realistic | goal_directed | stylized
actors:
  - id: floor
    physics_class: rigid_body
    role: static
    collision_shape: BOX
    friction: 0.6
    restitution: 0.3
  - id: glass_cup
    physics_class: brittle_rigid
    role: dynamic
    mass_kg: 0.22
    dimensions_m: {radius: 0.04, height: 0.11, wall_thickness: 0.003}
    collision_shape: MESH
    is_hollow_or_concave: true
    restitution: 0.25
    friction: 0.4
    fracture_threshold_impulse_ns: 1.8
    pbr_alignment: {roughness: 0.05, ior: 1.52, transmission: 0.95, sound_class: glass_clink_shatter}
causal_timeline:
  - t_s: 0.0
    frame: 0
    actors: [bowling_ball]
    action: release_on_ramp
    video_hooks: {camera: follow_spring, sfx: wood_roll_loop}
  - t_s: 1.15
    frame: 69
    actors: [bowling_ball, glass_cup]
    action: impact_shatter_above_threshold
    video_hooks: {camera_shake_omega_rad_s: 65, debris: glass_shards, sfx: glass_clink_shatter}
solver_guards:
  apply_scale: true
  origin_center_of_mass: true
  zero_initial_penetration: true
  ccd_for_fast_movers: true
```

### Step 1.3: Validate the Spec Before Coding
Run the pure-Python validator on the spec file (accepts `.yaml`, `.json`, or `.md` with fenced YAML):

```bash
python scripts/validate_spec.py physics_spec.md
```

Fix every reported `ERROR` (hollow `CONVEX_HULL` traps, CFL tunneling violations, missing `mass_kg`, misaligned `gravity_m_s2` vs `up_axis`, missing timeline references) and address high-mass-ratio or missing-damping `WARNING`s before proceeding.

### Mode Routing: Spec-Only vs. Full Code Pipeline
- **Spec-Only Mode** (user wants a physics prompt, blueprint, or spec for another AI generator/team): return the validated Markdown + YAML Physics Spec plus plain-language causal notes directly as the deliverable.
- **Full Pipeline Mode** (default when asked to code/build a video or scene): save/summarize the validated Physics Spec concisely, then proceed immediately to Stage 2.

---

## Stage 2: Solve, Code, Couple & Verify

### Step 2.1: Compute Goal-Directed & Choreographed Parameters (Never Guess Hits)
When the scene requires a projectile to land in a cup/hoop, a rolling sphere to exit a ramp at a known speed, a spring/camera rig to settle in `N` seconds, or a domino chain to complete reliably, solve exact initial conditions with `scripts/physics_solver.py`:

```bash
# Solve launch velocity from start -> target in 1.2s (with optional quadratic air drag)
python scripts/physics_solver.py ballistic --start 0 0 1 --target 4.5 0 0.8 --time 1.2 --mass 0.625 --drag-k 0.02

# Solve rolling sphere vs sliding block acceleration and exit speed on an incline
python scripts/physics_solver.py ramp --angle-deg 25 --length 2.0 --friction 0.35 --shape sphere_solid

# Compute exact stiffness k and damping c for a camera or spring rig
python scripts/physics_solver.py spring --mass 1.0 --settle-s 0.5 --damping-ratio 0.28

# Validate domino spacing and estimate cascade duration
python scripts/physics_solver.py domino --height 0.05 --thickness 0.008 --spacing 0.024 --count 30
```

To pre-bake deterministic trajectories or sanity-check multi-body collisions, bounces, and mechanical energy conservation in pure Python, run:

```bash
python scripts/physics_solver.py simulate --input scenario.json --output trajectory.json
```

### Step 2.2: Implement Using the Target Engine Reference
Load **only** the reference file(s) needed for the requested software:

| Target Software | Load Reference | Solver & Critical Guardrails |
|---|---|---|
| **Blender (`bpy` / Blender Lab MCP)** | [Blender Physics](references/blender-physics.md) | Metric SI scale, apply scale + `ORIGIN_CENTER_OF_MASS` first, `MESH` for concave hulls, `COLLISION` mod for cloth targets, `ptcache.bake_all(bake=True)`, never call `read_factory_settings()` in MCP. |
| **Manim / Pymunk / PyBullet / Python** | [Python Simulation](references/python-sim.md) | Never fake gravity with `rate_func=smooth`. Use substepped Velocity Verlet / RK4 updaters or load `trajectory.json` keyframes. |
| **Three.js + Rapier / Canvas / Remotion** | [Web Physics](references/web-physics.md) | Use fixed-timestep accumulator in Three.js/Canvas (compose with `threejs-physics` skill for Rapier details); in **Remotion**, pre-bake `states[frame]` once—never mutate stateful physics inside `useCurrentFrame()`. |

### Step 2.3: Couple Physics to Cinematics, Effects & PBR
Read [Physics-to-Cinematics Coupling](references/physics-to-cinematics.md) to translate simulation impulses ($J$) and kinetic energy ($E_k$) into:
- Damped mass-spring **camera shake** and follow-cam lag
- Contact-normal **dust puffs, sparks, splash droplets, and shard scatter**
- **180° shutter motion blur** and contact-shadow lighting readability
- **PBR material consistency** (friction $\leftrightarrow$ roughness, brittle transparency $\leftrightarrow$ IOR)
- Frame-exact **`sfx_cues`** logs synced to collision timestamps

### Step 2.4: Mandatory Verification Before Reporting Done
Never deliver unverified simulation code. Before finishing:
1. Confirm `validate_spec.py` passed with `0` errors.
2. Check energy bounds & CFL anti-tunneling (`sanity_report` from `physics_solver.py`, or engine substeps $\ge$ required CFL minimum).
3. In **Blender / MCP**: bake caches, run a headless `--background --python <script> -- --verify-only` check if Blender CLI is installed locally (when not using MCP), inspect evaluated object translations at key `causal_timeline` frames (`evaluated_depsgraph_get()`) to confirm real impact timing and zero stalls, and visually inspect a viewport/contact-frame render (`read_file`) when rendering previews are available.
4. In **Manim / Python / Web**: syntax-check and dry-run/step the simulation loop for the full shot duration to confirm finite positions, bounded energy, and exact event firing.
5. Batch independent CLI lookups (`material_lookup.py` + `physics_solver.py`) together to keep Stage 1 and Stage 2 fast.
