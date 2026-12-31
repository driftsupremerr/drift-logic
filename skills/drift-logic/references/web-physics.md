# Web Physics Implementation Guide (`Three.js + Rapier`, `HTML5 Canvas`, `Remotion`)

Use this reference when Stage 2 targets **Web / TypeScript / JavaScript** coded videos and real-time 3D/2D animations.

> **Companion Skill**: For deep Three.js scene setup and Rapier API surface details, load the `threejs-physics` skill alongside this guide.

---

## 1. Three.js + Rapier (`@dimforge/rapier3d-compat`)

### Coordinate & Unit Discipline
- Use **Y-up, SI meters** (`gravity = { x: 0, y: -9.81, z: 0 }`).
- Build Three.js geometry at its **final SI dimensions**; never rely on non-uniform `mesh.scale` with `RapierPhysics` addon.

### Production Fixed-Timestep Accumulator (Never Depend on Refresh Rate!)
If you call `world.step()` once per `requestAnimationFrame`, a 120 Hz monitor runs physics at **2× speed** compared to a 60 Hz video export! Always use an accumulator with clamped frame delta (`max 0.1s` to survive tab switches) and interpolate visual transforms:

```javascript
const FIXED_DT = 1 / 60;
const SUBSTEPS = 2; // effective physics dt = 1/120 s
let accumulator = 0;

function tickPhysics(frameDeltaSec) {
  accumulator = Math.min(accumulator + frameDeltaSec, 0.1);
  while (accumulator >= FIXED_DT) {
    for (let s = 0; s < SUBSTEPS; s++) {
      world.timestep = FIXED_DT / SUBSTEPS;
      world.step(eventQueue);
    }
    accumulator -= FIXED_DT;
  }
  const alpha = accumulator / FIXED_DT;
  // Sync meshes (interpolate previous pose -> current pose with alpha for silky rendering)
}
```

### Critical Rapier Guards
1. **Fast Projectiles (Prevent Tunneling)**:
   Enable Continuous Collision Detection on fast/small rigid bodies:
   ```javascript
   const bodyDesc = RAPIER.RigidBodyDesc.dynamic().setCcdEnabled(true);
   ```
2. **Hollow / Concave Containers (`cup`, `bowl`, `spiral`)**:
   - If static: use `RAPIER.ColliderDesc.trimesh(vertices, indices)`.
   - If dynamic hollow container: build a **compound collider** (multiple cuboids/convex pieces attached to one `RigidBody`) — dynamic `trimesh` colliders in Rapier lack interior volume robustness!
3. **Collision Impulse Hooks (Camera Shake / Debris / SFX)**:
   Attach `.setActiveEvents(RAPIER.ActiveEvents.COLLISION_EVENTS)` and `.setContactForceEventThreshold(minImpulse)` on colliders, pass an `RAPIER.EventQueue(true)` to `world.step(eventQueue)`, and drain `eventQueue.drainCollisionEvents` + `drainContactForceEvents` to trigger sparks, dust, and WebAudio hits!

---

## 2. Remotion (`frame -> deterministic visual`)

### CRITICAL RULE: Remotion Renders Frames Out-of-Order & in Parallel!
Remotion spawns concurrent Chromium tabs rendering frames `[0, 120, 45, 210...]` simultaneously. Any simulation that mutates `x += vx * dt` inside `useCurrentFrame()` **will break completely** (positions will jump randomly or stay frozen)!

**Two Approved Remotion Physics Patterns**:
1. **Pre-Bake Whole Timeline Once (`useMemo` or Offline JSON)**:
   - Run the deterministic fixed-timestep solver (`for (let f = 0; f < durationInFrames; f++)`) once inside `useMemo(() => bakePhysicsTimeline(...), [])` OR import `trajectory.json` produced by `scripts/physics_solver.py simulate`.
   - Each render simply indexes `const state = states[frame];` — 100% deterministic, instant scrubbing, zero worker drift!
2. **Closed-Form Analytical Physics** (only for non-colliding ballistic arcs or damped oscillators):
   - Evaluate $y(t) = y_0 + v_{y0} t + \frac{1}{2} g t^2$ or $x(t) = A e^{-\zeta \omega_n t}\cos(\omega_d t)$ directly from `t = frame / fps`.

---

## 3. HTML5 Canvas 2D (Pure JS Deterministic Physics)

- Keep simulation coordinates in **SI meters** (`pixelsPerMeter = 120`), flip Y only at draw time (`canvasY = groundY_px - y_m * pixelsPerMeter`), and use **Velocity Verlet** with `substeps >= 8` per 60 fps tick.
- When rendering to video (MediaRecorder / Playwright / headless frame export), **step by fixed `1 / fps`** per captured frame rather than `performance.now()` wall-clock deltas so video export never stutters if a frame takes longer to paint!
