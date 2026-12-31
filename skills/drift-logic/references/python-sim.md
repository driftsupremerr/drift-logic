# Python Simulation Guide (`Manim`, `Pymunk`, `PyBullet`, & Pure-Python ODEs)

Use this reference when Stage 2 targets **Manim**, **Pymunk (2D)**, **PyBullet (3D)**, or **deterministic Python numerical integration**.

---

## Core Rule: Never Fake Physics with Easing Functions

In Manim or Matplotlib, **never** animate balls, pendulums, orbits, springs, or waves using `rate_func=smooth` or `there_and_back` — audiences immediately feel the fake acceleration profile (parabolic $y(t)$ under gravity has *constant* downward acceleration, NOT zero acceleration at start and end!).

Instead, either:
1. **Pre-bake trajectories** with `scripts/physics_solver.py simulate` (or a dedicated solver function) into a frame-indexed array / `trajectory.json`, and interpolate by `t` cleanly; OR
2. **Step a real symplectic / RK4 integrator** inside a Manim `ValueTracker` / scene updater using small substeps ($\Delta t \le 1/240\text{ s}$).

---

## 1. Manim (2D/3D Scientific & Explainer Physics)

### Pattern A: Symplectic Euler / RK4 Updater (Real-Time Physics in Manim)
Use **Velocity Verlet** or **RK4** inside `add_updater`, substepping `dt` so variable frame rates never inject fake energy:

```python
from manim import *
import numpy as np

class RealPendulumScene(Scene):
    def construct(self):
        g = 9.81
        L = 2.2
        theta = np.deg2rad(65.0)
        omega = 0.0
        damping = 0.04  # air/pivot drag

        pivot = ORIGIN + UP * 1.5
        rod = Line(pivot, pivot + L * np.array([np.sin(theta), -np.cos(theta), 0]))
        bob = Dot(rod.get_end(), radius=0.14, color=BLUE)

        state = {"theta": theta, "omega": omega}

        def step_rk4(th, om, h):
            def deriv(t_val, w_val):
                return w_val, -(g / L) * np.sin(t_val) - damping * w_val
            k1_t, k1_w = deriv(th, om)
            k2_t, k2_w = deriv(th + 0.5 * h * k1_t, om + 0.5 * h * k1_w)
            k3_t, k3_w = deriv(th + 0.5 * h * k2_t, om + 0.5 * h * k2_w)
            k4_t, k4_w = deriv(th + h * k3_t, om + h * k3_w)
            return (
                th + (h / 6.0) * (k1_t + 2 * k2_t + 2 * k3_t + k4_t),
                om + (h / 6.0) * (k1_w + 2 * k2_w + 2 * k3_w + k4_w),
            )

        def update_pendulum(mob, dt):
            substeps = 8
            h = dt / substeps if dt > 0 else 0
            for _ in range(substeps):
                state["theta"], state["omega"] = step_rk4(state["theta"], state["omega"], h)
            end = pivot + L * np.array([np.sin(state["theta"]), -np.cos(state["theta"]), 0])
            rod.put_start_and_end_on(pivot, end)
            bob.move_to(end)

        group = VGroup(rod, bob)
        group.add_updater(update_pendulum)
        self.add(Dot(pivot, radius=0.06), group)
        self.wait(6)
```

### Pattern B: Live Force / Energy Vector Coupling
Because the simulation stores true $\vec{v}(t)$, $\vec{a}(t)$, and $E_k / E_p$, draw live velocity arrows, normal forces, or an energy bar chart synced directly to the physical state!

---

## 2. Pymunk (2D Rigid Bodies, Dominoes, Contraptions, Pulleys)

Run Pymunk in **SI meters** internally and convert `(x, y) -> (x * ppm, y * ppm)` only at render time (Manim/Cairo/Pygame/Pillow):

```python
import pymunk

space = pymunk.Space()
space.gravity = (0.0, -9.81)  # SI meters/s^2
space.iterations = 20

def add_box(space, pos, size_wh, mass, restitution=0.3, friction=0.55):
    w, h = size_wh
    moment = pymunk.moment_for_box(mass, (w, h)) if mass > 0 else float("inf")
    body_type = pymunk.Body.DYNAMIC if mass > 0 else pymunk.Body.STATIC
    body = pymunk.Body(mass, moment, body_type=body_type)
    body.position = pos
    shape = pymunk.Poly.create_box(body, (w, h))
    shape.elasticity = restitution
    shape.friction = friction
    space.add(body, shape)
    return body, shape

# Fixed-timestep substepping prevents tunneling!
FPS = 60
SUBSTEPS = 10
dt = 1.0 / (FPS * SUBSTEPS)
for frame in range(FPS * 5):
    for _ in range(SUBSTEPS):
        space.step(dt)
    # Record frame state here
```

**Collision Sound/Particle Hook**:
Register `space.on_collision(0, 0, post_solve=...)` to read `arbiter.total_impulse.length` and `arbiter.contact_point_set.points[0].point_a`, emitting exact frame-indexed SFX/spark events when `impulse > threshold`!

---

## 3. PyBullet (Headless 3D Rigid/Articulated Physics Baker)

When you want rock-solid 3D rigid-body/robotics trajectories before importing keyframes into Blender, Three.js, or Matplotlib:

- Connect in headless `p.DIRECT` mode.
- Step at `1 / 240` s (`4` substeps per 60 fps frame).
- Tune `p.changeDynamics(body_id, link_idx, lateralFriction=..., rollingFriction=..., restitution=...)`.
- Export per-frame `[x, y, z]` and quaternion `[qx, qy, qz, qw]` to JSON.

---

## 4. Using the Bundled `scripts/physics_solver.py` Baker

For projectiles, bouncing balls, multi-body collisions with floors/walls, damped springs, and drag without installing external packages:
1. Run `python scripts/physics_solver.py simulate --input scenario.json --output trajectory.json`
2. Inspect the automatic `sanity_report` (checks total mechanical energy bounds, tunneling CFL ratio, and target hits).
3. Load `trajectory.json` directly into Blender (`obj.keyframe_insert`), Manim (`ValueTracker` lookup), or Remotion/Canvas!
