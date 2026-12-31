# Object-to-Physics Categorization Taxonomy

When a user writes a short visual prompt (e.g., *"a bowling ball knocks a glass cup off a wooden table into water"*), they almost never specify masses, collision hulls, fracture limits, or solver types. This guide defines the 10 physical categories and compositional inference rules so you can classify any object automatically.

Run `python scripts/material_lookup.py "<object phrase>"` to pull SI defaults, collision shapes, and PBR/SFX hints from [materials_db.json](./materials_db.json) instead of inventing numbers from scratch.

---

## The 10 Physics Classes

| Class | Typical Objects | Governing Model | Key Parameters to Emit |
|---|---|---|---|
| `rigid_body` | Ball, domino, crate, ramp, table, anvil | Newton–Euler rigid dynamics | `mass_kg`, `collision_shape`, `restitution`, `friction`, `rolling_friction` |
| `brittle_rigid` | Glass cup, wine glass, ceramic plate, ice, brick | Rigid body + impulse fracture threshold | All `rigid_body` fields + `fracture_threshold_impulse_ns`, `shard_count`, `shard_spread` |
| `deformable_elastic` | Rubber, jelly, foam, spring, trampoline | Hookean spring-damper / soft-body / FEM | `youngs_modulus_pa` or `spring_k_n_m`, `damping_ratio` ($\zeta$), volume preservation |
| `cloth_thin_shell` | Curtain, flag, dress, cape, sheet, paper | XPBD / mass-spring sheet + aerodynamic drag | `areal_density_kg_m2`, `bending_stiffness`, `stretch_stiffness`, `air_drag`, `pin_groups` |
| `rope_cable` | Rope, chain, wire, hose, rope bridge | Distance-constrained chain / Verlet segments | `linear_density_kg_m`, `stretch_stiffness`, `bending_stiffness`, `segment_count` |
| `liquid_fluid` | Water, honey, oil, lava, splash, wave | FLIP/PIC particles or Navier–Stokes domain | `density_kg_m3`, `viscosity_pa_s`, `surface_tension_n_m`, `initial_velocity` |
| `gas_smoke_fire` | Smoke, steam, fire, dust plume, explosion | Buoyant advection + vorticity/curl + dissipation | `buoyancy_factor`, `temperature_k`, `dissipation_s`, `turbulence_curl` |
| `granular_debris` | Sand, snow, gravel, powder, shattered crumbs | Discrete particles / Drucker–Prager continuum | `grain_radius_m`, `angle_of_repose_deg`, `friction`, `linear_damping` |
| `articulated_mechanism` | Seesaw, hinge door, pendulum, gear, car, ragdoll | Multi-body + joints + motors + limits | `joint_type`, `joint_axis`, `joint_limits_deg`, `motor_torque_nm` / `damping` |
| `field_scientific` | Planets, charges, waves, rays, pendulums | Explicit ODE / PDE / analytical field law | `governing_law`, `constants` ($G, k_e, n_{\text{ior}}$), `integrator` (RK4/Verlet) |

---

## Compositional Inference Rule (`Material` + `Form`)

When an object isn't listed verbatim in `materials_db.json`, infer its physics by composing **Material** + **Geometry Form**:

1. **Material drives intrinsic properties**:
   - Glass/ceramic/ice/brick/stone $\rightarrow$ `brittle_rigid` unless explicitly indestructible or giant static terrain.
   - Wood/metal/hard plastic $\rightarrow$ `rigid_body` (or `articulated_mechanism` if jointed).
   - Fabric/paper/foil $\rightarrow$ `cloth_thin_shell` (add aerodynamic lift if winged like a paper airplane or leaf).
   - Liquid/syrup/molten metal $\rightarrow$ `liquid_fluid` (viscosity scales 1000× between water and honey/lava).
2. **Geometry Form drives collision hull & role**:
   - **Hollow / Concave objects** (`cup`, `bowl`, `spiral track`, `pipe`, `funnel`, `open box`, `ring`, `arch`, `channel`, `gear`): **NEVER** use `CONVEX_HULL`! Convex hulls shrink-wrap across openings so balls bounce off invisible lids. Set `is_hollow_or_concave: true` and `collision_shape: MESH` (or `COMPOUND` box walls for dynamic hollow containers).
   - **Round movers** (`ball`, `marble`, `wheel`, `planet`): prefer `SPHERE` / analytical sphere collider over dense triangle meshes — rolling is dramatically smoother and faster.
   - **Bricks, dominoes, planks, tables**: prefer `BOX` collider (`COMPOUND` for multi-leg tables).
   - **Composite objects** (e.g., *"a water bottle"*, *"a glass full of ice and water"*): split into parent `rigid_body` / `brittle_rigid` outer container (`MESH` or `COMPOUND`) + child `liquid_fluid` or internal rigid pieces initialized inside the interior bounds with zero initial overlap.
3. **Environmental Role (`dynamic` vs `kinematic` vs `static`)**:
   - Floors, walls, tables, ramps, tracks, shelves $\rightarrow$ `role: static` (`mass_kg: 0`) unless explicitly knocked over or moving.
   - Motor-driven arms, animated characters, rising platforms $\rightarrow$ `role: kinematic` (or `animated -> dynamic` handoff frame).
   - Everything that falls, rolls, tips, swings, shatters, or splashes $\rightarrow$ `role: dynamic`.

---

## Mandatory Realism Guards During Categorization

1. **SI Unit Normalization**: Always convert to metres, kilograms, seconds (1 Blender/Three.js unit = 1 m). A coffee cup is ~`0.10 m` tall, NOT `2.0 m` (a 2 m cup falls in slow motion because gravity is $9.81\ \text{m/s}^2$!).
2. **Mass-Ratio Cap for Solvers**: Rigid-body solvers (Bullet, Rapier, Pymunk) destabilize when interacting dynamic bodies exceed ~`100:1` mass ratio (e.g., a 20 kg bowling ball hitting a 0.005 kg marble = 4000:1). Either raise `substeps_per_frame` to `>= 60` + `solver_iterations >= 20`, or gently clamp extreme dynamic mass ratios while preserving visual heaviness via restitution & damping.
3. **Clearance Margin at Frame 0**: Resting stacks (cups, dominoes, crates) must have exact bounding contact (gap $\le 0.5\text{ mm}$, overlap $= 0$). Zero initial penetration prevents frame-1 explosions.
4. **Stylized / Choreographed Override**:
   - If the prompt calls for **cartoon/squash-and-stretch** physics, switch `rigid_body` bounce objects to `deformable_elastic` (or volume-preserving scale deformation aligned to contact normal) and raise `restitution` cleanly (`0.85–0.95`, never `> 1.0` unless explicitly perpetual motion).
   - If the prompt demands a **guaranteed hit or beat-synced impact** (*"hits the switch at 3.0s"*), mark `choreography_mode: goal_directed` and use `scripts/physics_solver.py` to solve the exact initial velocity or ramp slope instead of guessing.
