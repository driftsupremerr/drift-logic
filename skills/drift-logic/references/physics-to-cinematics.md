# Physics-to-Cinematics Coupling Guide

Physical accuracy alone is not enough for compelling coded videos. Viewers feel mass, speed, scale, and material identity through **coupled secondary effects**: camera response, debris, motion blur, sound cues, and physically consistent shaders/lighting.

---

## 1. Impulse-Driven Camera Shake & Follow Lag

Do not shake cameras with uniform random noise (`Math.random()`). Real camera mounts respond like a **damped mass-spring** excited by ground/air shockwaves at the impact frame $F_{\text{hit}}$:

- **Shockwave Amplitude** (at camera distance $d$ in meters from collision):
  $$A = \min\!\left(A_{\max},\; k_{\text{cam}} \frac{\sqrt{E_{\text{impact}}}}{1 + d^2}\right)$$
  where impact kinetic energy $E_{\text{impact}} = \frac{1}{2} \frac{m_1 m_2}{m_1 + m_2} v_{\text{rel},n}^2$.
- **Damped Spring Offset** for $t = (f - F_{\text{hit}}) / \text{fps} \ge 0$:
  $$\Delta p(t) = A \, e^{-\zeta \omega_n t} \left[\sin(\omega_d t)\,\hat{n} + 0.35\sin(1.37\,\omega_d t)\,\hat{u}\right], \qquad \omega_d = \omega_n\sqrt{1-\zeta^2}$$
  Recommended rig tuning:
  - Heavy drop / crash: $\omega_n \approx 35\text{ rad/s}$ ($\sim 5.5\text{ Hz}$), $\zeta \approx 0.25$ (punchy settle in `0.4–0.6 s`)
  - Sharp glass snap: $\omega_n \approx 75\text{ rad/s}$ ($\sim 12\text{ Hz}$), $\zeta \approx 0.35$ (tight high-frequency jolt)
- **Follow-Cam Spring**: Track hero actor $\vec{p}_{\text{target}}(t)$ with a critically damped or slightly underdamped spring ($\zeta \approx 0.85\text{--}1.0$, $\omega_n \approx 4\text{--}8\text{ rad/s}$) so sudden impacts visibly accelerate the subject across the frame before the camera catches up.

---

## 2. Secondary Debris, Dust, Sparks & Splash Coupling

Whenever a collision impulse $J$ exceeds the surface's secondary-emission threshold:
1. **Dust Puff (stone, brick, wood, concrete)**:
   - Spawn along the contact tangent disk ($\perp \hat{n}$) with radial outward velocity $0.15\text{--}0.40\,v_{\text{impact}}$, high air drag (`linear_damping >= 2.0`), and gentle upward thermal/eddy drift.
2. **Sparks (steel, stone-on-steel, high-speed scrape)**:
   - Emit in a cone around the **reflection vector** $\vec{r} = \vec{v} - 2(\vec{v}\cdot\hat{n})\hat{n}$, speed $0.5\text{--}1.1\,v_{\text{impact}}$, short lifetime (`0.25–0.6 s`), blackbody glow (`2800 K -> 1400 K`).
3. **Liquid Splash Crown (water/oil)**:
   - Droplet count & crown rim velocity scale with Weber number ($\propto \rho v^2 L / \sigma$); spawn radially upward at $35^\circ\text{--}60^\circ$ from the entry perimeter.
4. **Micro-Shards (`brittle_rigid`)**:
   - Inherit `0.4–0.85` of parent center-of-mass velocity plus tangential breakup velocity proportional to `impulse / shard_mass`, clamped so tiny shards don't rocket off at Mach 5.

---

## 3. Motion Blur, Shutter Angle & Readability

- **180° Shutter Rule** ($\text{exposure} = \frac{1}{2\,\text{fps}}$): Always enable motion blur on fast rigid bodies, spinning wheels/gears, and shattered shards; without blur, fast bounces strobe.
- **Temporal Super-Sampling for Hero Collisions**: If a projectile moves $> 1.5\times$ its own diameter per frame at 24/30 fps, prefer **60 fps** simulation or enable multi-step motion blur (`motion_blur_steps >= 4` in Cycles / directional blur in 2D) so impact moments read clearly.
- **Silhouette & Rim Lighting for Motion Clarity**: Place a crisp rim/back light (`30°–45°` behind subject) when fast dark/metallic objects move against dark backgrounds, and keep subtle ground contact shadows (`shadow catcher` or crisp key light) — viewers judge height above the floor almost entirely from the shadow gap!

---

## 4. Physics-to-PBR Material Correspondence

Keep visual shaders physically honest with your simulation parameters so the brain trusts the motion:

| Physics Property | Visual / Shader Correspondence |
|---|---|
| High Friction ($\mu \ge 0.65$) | Higher surface roughness (`0.65–0.92`), micro-bump/grain (rubber, brick, raw wood, sand) |
| Low Friction ($\mu \le 0.10$) | Low roughness (`0.02–0.12`), clearcoat/wet specular layer (ice, polished glass, oiled steel) |
| High Restitution ($e \ge 0.70$) | Crisp elastic sheen/rubber or polished hard elastic (rubber ball, steel bearing, marble) |
| Brittle Transparent (`glass`, `ice`) | Exact physical IOR (`1.52` glass, `1.31` ice), thin-walled refraction/transmission (`roughness <= 0.08`) |
| High Viscosity Liquid (`honey`, `lava`) | Thick specular highlights, subsurface scattering / absorption, blackbody emission if molten |

---

## 5. Frame-Exact Contact & SFX Trigger Log

Emit an explicit `sfx_cues` table alongside the simulation (also auto-emitted by `scripts/physics_solver.py simulate`) so audio synthesis or video editing lands on the exact frame:

```yaml
sfx_cues:
  - frame: 48
    t_s: 0.800
    event: impact
    actors: [bowling_ball, glass_cup_01]
    impulse_ns: 6.42
    intensity_0_1: 0.88
    sound_class: glass_clink_shatter
```
