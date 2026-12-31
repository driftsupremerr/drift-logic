# Blender (`bpy` & Blender Lab MCP) Physics Implementation Guide

Use this reference when Stage 2 targets **Blender Python (`bpy`)** or the **`blender_blender` MCP server**.

> **MCP Safety Rule**: When running via `blender_blender` MCP (`execute_blender_code`), **never** call `bpy.ops.wm.read_factory_settings()` (it unloads the MCP server add-on!). Clear/reset objects explicitly by iterating `bpy.data.objects` or working in a clean collection.

---

## Mandatory Pre-Simulation Checklist (Fixes 90% of AI Blender Bugs)

1. **Metric SI Units**:
   ```python
   scene = bpy.context.scene
   scene.unit_settings.system = 'METRIC'
   scene.unit_settings.scale_length = 1.0
   scene.gravity = (0.0, 0.0, -9.81)  # Z-up in Blender!
   ```
2. **Apply Scale BEFORE Adding Rigid Bodies**:
   Non-uniform or unapplied object scales distort collision hulls and break inertia tensors.
   ```python
   bpy.context.view_layer.objects.active = obj
   obj.select_set(True)
   bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
   ```
3. **Set Origin to Center of Mass (`ORIGIN_CENTER_OF_MASS`)**:
   By default primitives like extruded cups or compound shapes may have an origin at the base or world `(0,0,0)` — Bullet rotates rigid bodies around their origin!
   ```python
   bpy.ops.object.origin_set(type='ORIGIN_CENTER_OF_MASS', center='MEDIAN')
   ```
4. **Match Collision Shape to Geometry**:
   - Spheres/marbles/balls $\rightarrow$ `'SPHERE'`
   - Dominoes/crates/ramps/floors $\rightarrow$ `'BOX'`
   - Cylinders/cans/pins $\rightarrow$ `'CYLINDER'` or `'CONVEX_HULL'`
   - **Hollow / Concave objects (`cup`, `bowl`, `spiral`, `funnel`, `ring`, `tunnel`)** $\rightarrow$ `'MESH'` (with `mesh_source = 'FINAL'` if modifiers exist). **Never** `'CONVEX_HULL'`, which seals openings!
   - **Individual broken shards** $\rightarrow$ `'CONVEX_HULL'` (never use dynamic `'MESH'` GImpact on thin fractured shards, which can tunnel through box floors).
   - Enable tight collision margin on small props (`< 0.1 m`) so dominoes/cups don't float visibly:
     ```python
     rb.use_margin = True
     rb.collision_margin = 0.001  # 1 mm instead of default 4 cm!
     ```
5. **Configure Rigid Body World Substeps**:
   ```python
   if scene.rigidbody_world is None:
       bpy.ops.rigidbody.world_add()
   rbw = scene.rigidbody_world
   rbw.steps_per_second = scene.render.fps * substeps_per_frame  # Note: Blender 4+/5+ uses substeps_per_frame
   # Safe across Blender 3.x & 4.x:
   if hasattr(rbw, "substeps_per_frame"):
       rbw.substeps_per_frame = max(10, substeps_per_frame)
   rbw.solver_iterations = max(10, solver_iterations)
   rbw.point_cache.frame_start = frame_start
   rbw.point_cache.frame_end = frame_end
   ```

---

## Key Simulation Recipes

### A. Smooth Ramp-to-Table Transitions & Rolling Spheres
Never butt an angled `BOX` ramp abruptly against a flat `BOX` table at a sharp kink—heavy spheres bounce upward at the corner and lose horizontal momentum!
- Build a **C1 quadratic transition curve** at the foot of the ramp (feathered flush to `table_top_z` using a `bmesh` `MESH` passive collider with `margin = 0.0005`).
- Keep `linear_damping <= 0.005` and `angular_damping <= 0.01` on freely rolling spheres/balls so they maintain momentum across flat tables rather than stalling prematurely.

### B. Animated-to-Dynamic Handoff (Throwing / Launching / Dropping on Beat)
To launch a projectile at exact velocity $\vec{v}_0$ (solved by `scripts/physics_solver.py ballistic`) or drop a prop at frame $F_0$:
- Keyframe `rb.kinematic = True` and object `location` at frame $F_0 - 2$ and $F_0 - 1$ (moving at $\vec{v}_0 \cdot \Delta t$ across that 1-frame step).
- Keyframe `rb.kinematic = False` at frame $F_0$.
- Bullet inherits the exact linear and angular velocity at release frame $F_0$!

### C. Brittle Fracture (Glass Cup / Ceramic Plate Shatter)
Never run raw Boolean shattering live inside a render loop. Use **Pre-Fractured Swap or Breakable Constraints**:
1. **Constraint-Glued Shards (Best for physical collapse)**:
   - Pre-fracture the mesh into Voronoi shards (`cell_fracture` or Python `bmesh` planes), offsetting vertices inward by `0.5 mm` (`> 2 * margin`) so shards never intersect at rest.
   - Add each shard as `'ACTIVE'` rigid body (mass split proportionally to shard volume, `kinematic = True` until `impact_frame - 1` so contents settle peacefully).
   - Connect neighboring shards with `'FIXED'` `rigidbody.constraint_add(type='FIXED')` and keyframe/break them cleanly at `impact_frame` (`+0..2` frames front-to-back).
2. **Impact-Frame Swap (Cleanest optical refraction)**:
   - Simulate the intact hollow cup (`'MESH'`) up to impact frame $F_{\text{hit}}$.
   - **Anti-Premature-Trigger Rule**: Never detect $F_{\text{hit}}$ solely from `(cup_pos - rest_loc).length > 2mm`—resting gravity settle or internal contents (ice cubes) easily jiggle a cup by 2 mm at frame 2! Always check **collider proximity** (`(ball_pos - cup_pos).xy.length <= r_ball + r_cup + 0.012`)!
   - At $F_{\text{hit}}$: keyframe intact cup `hide_viewport = hide_render = True`, disable its rigid body (`enabled = False`), reveal shard collection (`hide_render = False`), and switch shards from `kinematic = True` to `kinematic = False`.

### D. Articulated Joints (Seesaw, Door Hinge, Pendulum)
1. Create an `EMPTY` at the exact pivot point, oriented so local **Z-axis** (for `'HINGE'`) points along the rotation axis.
2. Add rigid body constraint (`type='HINGE'` or `'GENERIC'`):
   ```python
   c = empty.rigid_body_constraint
   c.type = 'HINGE'
   c.object1 = fulcrum_static_obj
   c.object2 = seesaw_plank_obj
   c.use_limit_ang_z = True
   c.limit_ang_z_lower = math.radians(-30.0)
   c.limit_ang_z_upper = math.radians(30.0)
   ```

### E. Cloth & Soft Body (Curtains, Flags, Cushions)
- Ensure mesh is subdivided cleanly (quad topology, $\approx 2\text{--}5\text{ cm}$ edge length for hero drapes).
- Pin edge vertices via a Vertex Group (`pin_group`) and assign `cloth.settings.vertex_group_mass = "Pin"`.
- Enable self-collision (`cloth.collision_settings.use_self_collision = True`) and add `'COLLISION'` modifier to every rigid/static object the cloth touches!
- Note: Blender Cloth collides with objects that have a **Collision modifier**, NOT just Rigid Body alone! Always add both `'COLLISION'` and rigid body if a rigid prop interacts with cloth.

### F. Mantaflow Fluids & Smoke/Fire
- Set Domain box tightly around the action volume (`resolution_max = 64` for scout, `128–256` for final) to avoid wasting voxels.
- For liquids pouring into a cup/bowl: set the container's `Fluid` modifier to `EFFECTOR` (`effector_type = 'COLLISION'`, `surface_distance >= 0.005`, `use_is_planar = False`), and ensure container wall thickness is at least **2× voxel size** (`domain_size / resolution_max`) so fluid doesn't leak through thin walls!

### G. Blender 5.x Safe Material & Video Output Idioms
- Avoid `Material.use_nodes` deprecation warnings in Blender 5.3+: `if getattr(mat, "node_tree", None) is None: mat.use_nodes = True`.
- For MP4/FFmpeg output in Blender 5.x+: set `if hasattr(img, "media_type"): img.media_type = "VIDEO"` before setting `img.file_format = "FFMPEG"`.

---

## Mandatory Bake & Verification Loop

Before rendering OR reporting success:
1. **Bake Simulation Cache**:
   ```python
   bpy.ops.ptcache.bake_all(bake=True)
   ```
2. **Run Headless Blender Verification When Available**:
   If Blender CLI (`blender`) is installed locally (check PATH or standard install folder) and you are not already inside `blender_blender` MCP, execute a headless bake-only run (`blender --background --python scene.py -- --verify-only`) to confirm the real Bullet solver hits the intended impact frame (`contact_frame > 10`), doesn't stall before the target, and ends with expected floor/target counts!
3. **Verify Trajectory & Contacts via Evaluated Depsgraph**:
   Jump to key frames from the Stage 1 `causal_timeline` (`frame_set(f)`), read `obj.evaluated_get(depsgraph).matrix_world.translation`, and verify:
   - Stacks haven't exploded at frame 5.
   - Moving projectiles stayed above floor `z` and reached target bounds near the expected frame.
4. **Visual Contact Check**:
   When `blender_blender` MCP is active (or headless Cycles `--verify-only` preview), render/capture a preview at an impact frame (`render_viewport_to_path` / `render_thumbnail_to_path`) and inspect it with `read_file` to confirm zero clipping, floating, or missed collisions!
