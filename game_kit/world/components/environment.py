from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from game_kit.go.tracked_props import TrackedProps
from game_kit.world.components.sky_cycle import SkyCycle

_TIME_PRESETS: dict[str, float] = {
    'midnight': 0.0,
    'night': 0.05,
    'dawn': 0.23,
    'morning': 0.32,
    'day': 0.50,
    'noon': 0.50,
    'afternoon': 0.65,
    'evening': 0.77,
    'dusk': 0.80,
}

_WEATHER_PRESETS: dict[str, tuple[float, float]] = {
    'clear': (0.10, 0.25),
    'partly_cloudy': (0.40, 0.55),
    'cloudy': (0.65, 0.72),
    'overcast': (0.85, 0.85),
    'storm': (1.00, 1.00),
}

@dataclass(slots=True)
class PointLight2D:
    """2D point light descriptor for lit 2D shaders (torches, explosions, muzzle flashes)."""

    light_id: str
    x: float
    y: float
    radius: float = 200.0
    color: tuple[float, float, float, float] = (1.0, 0.85, 0.55, 1.0)
    intensity: float = 1.0
    enabled: bool = True

@dataclass(slots=True)
class WorldEnvironment:
    """Unified 2D/3D world environment, atmosphere, weather, lighting, and static geometry."""

    mode: str = '3d'
    gravity: tuple[float, float, float] = (0.0, 0.0, 0.0)
    wind: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ground_y: float | None = 0.0
    floor_bounds: tuple[float, float] | None = None
    lane_tolerance: float | None = None

    time_of_day: float = 0.50
    day_length_sec: float = 600.0
    time_scale: float = 0.0
    cloud_mode: str = 'clouds'
    cloud_coverage: float = 0.35
    cloud_density: float = 0.55
    fog_density: float = 0.0
    ambient_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    elapsed_time: float = 0.0

    # --- 3D Sky Dome & 24h Cycle ---
    sky_cycle: SkyCycle | None = None
    sky_model: Any = None
    sky_follow_camera: bool = True
    sky_uniforms: dict[str, Any] = field(default_factory=dict)

    # --- Visual & Spatial Attachments ---
    lights: list[Any] = field(default_factory=list)
    parallax_layers: list[Any] = field(default_factory=list)
    static_models: list[
        tuple[Any, tuple[float, float, float], float, float, tuple[float, float, float]]
    ] = field(default_factory=list)
    models_catalog: dict[str, Any] = field(default_factory=dict)
    lighting_config: dict[str, Any] = field(default_factory=dict)

    props: TrackedProps = field(default_factory=TrackedProps)

    @property
    def visibility_factor(self) -> float:
        daylight = max(0.0, math.sin(self.time_of_day * math.pi))
        night_penalty = 0.35 * (1.0 - daylight)
        fog_penalty = 0.50 * max(0.0, min(1.0, self.fog_density))
        storm_penalty = 0.25 * max(0.0, self.cloud_coverage - 0.5) * 2.0
        return max(0.15, min(1.0, 1.0 - night_penalty - fog_penalty - storm_penalty))

    def attach_sky(self, cycle: SkyCycle, model: Any = None, *, follow_camera: bool = True) -> None:
        self.sky_cycle = cycle
        self.sky_model = model
        self.sky_follow_camera = bool(follow_camera)
        self.time_scale = cycle.time_scale
        self.wind = (cycle.wind_speed[0], self.wind[1], cycle.wind_speed[1])
        self._sync_sky_uniforms()

    def _sync_sky_uniforms(self) -> None:
        c = self.sky_cycle
        if c is None:
            return
        self.elapsed_time = c.elapsed_time
        self.cloud_coverage = c.cloud_coverage
        self.cloud_density = c.cloud_density
        self.time_of_day = (c.time_of_day / 24.0) % 1.0
        if self.sky_model is not None and getattr(self.sky_model, 'primary_part', None) is not None:
            self.sky_model.primary_part.color = c.zenith_color

        self.sky_uniforms['color'] = c.zenith_color
        self.sky_uniforms['u_horizon_color'] = c.horizon_color
        self.sky_uniforms['u_sun_dir'] = c.sun_dir
        self.sky_uniforms['u_sun_color'] = c.sun_color
        self.sky_uniforms['u_moon_dir'] = c.moon_dir
        self.sky_uniforms['u_moon_color'] = c.moon_color
        self.sky_uniforms['u_moon_phase'] = c.moon_phase
        self.sky_uniforms['u_stars_intensity'] = c.stars_intensity
        self.sky_uniforms['u_time'] = c.elapsed_time
        self.sky_uniforms['u_cloud_coverage'] = c.cloud_coverage
        self.sky_uniforms['u_cloud_density'] = c.cloud_density
        self.sky_uniforms['u_wind_speed'] = c.wind_speed
        self.sky_uniforms['u_cloud_color'] = c.cloud_color
        self.sky_uniforms['u_cloud_offset'] = c.cloud_offset

    def set_time(self, value: float | str, *, smooth: bool = True) -> None:
        if self.sky_cycle is not None:
            self.sky_cycle.set_time(value, smooth=smooth)
            self._sync_sky_uniforms()
            return
        if isinstance(value, str):
            self.time_of_day = _TIME_PRESETS.get(value.strip().lower(), 0.5)
        else:
            self.time_of_day = float(value) % 1.0

    def set_cloud_mode(self, mode: str, *, smooth: bool = True) -> None:
        self.cloud_mode = str(mode).strip().lower()
        if self.sky_cycle is not None:
            self.sky_cycle.set_cloud_mode(self.cloud_mode, smooth=smooth)
            self._sync_sky_uniforms()

    def set_weather(
        self,
        weather: str | float,
        *,
        density: float | None = None,
        fog_density: float | None = None,
        smooth: bool = True,
    ) -> None:
        if self.sky_cycle is not None:
            self.sky_cycle.set_weather(weather, density, smooth=smooth)
            self._sync_sky_uniforms()
        elif isinstance(weather, str):
            cov, den = _WEATHER_PRESETS.get(weather.strip().lower(), (0.4, 0.55))
            self.cloud_coverage = cov
            self.cloud_density = float(density) if density is not None else den
        else:
            self.cloud_coverage = max(0.0, min(1.0, float(weather)))
            if density is not None:
                self.cloud_density = max(0.0, min(1.0, float(density)))
        if fog_density is not None:
            self.fog_density = max(0.0, min(1.0, float(fog_density)))

    def set_wind(self, wx: float, wy: float = 0.0, wz: float | None = None) -> None:
        if wz is None:
            wz = wy
            wy = 0.0
        self.wind = (float(wx), float(wy), float(wz))
        if self.sky_cycle is not None:
            self.sky_cycle.set_wind(float(wx), float(wz))
            self._sync_sky_uniforms()

    def clear(self) -> None:
        self.lights.clear()
        self.parallax_layers.clear()
        self.static_models.clear()
        self.models_catalog.clear()
        self.lighting_config.clear()
        self.props.clear()
        self.sky_cycle = None
        self.sky_model = None
        self.sky_uniforms.clear()
        self.elapsed_time = 0.0

    def update(self, dt: float) -> None:
        if 0.0 >= dt:
            return
        self.elapsed_time += dt
        if self.sky_cycle is not None:
            self.sky_cycle.time_scale = self.time_scale
            self.sky_cycle.update(dt)
            self._sync_sky_uniforms()
            return
        if self.time_scale != 0.0 and self.day_length_sec > 0.0:
            self.time_of_day = (self.time_of_day + (dt * self.time_scale) / self.day_length_sec) % 1.0

    def apply_forces(self, entities: Any, dt: float) -> None:
        gx, gy, gz = self.gravity
        wx, wy, wz = self.wind
        if gx == 0.0 and gy == 0.0 and gz == 0.0 and wx == 0.0 and wy == 0.0 and wz == 0.0:
            return

        use_2d_gravity = self.mode == 'platformer'
        use_3d_gravity = self.mode == '3d'

        for ent in entities:
            if ent.destroyed or ent.physics is None or ent.physics.rigid_body is None:
                continue
            if ent.props.get('ignore_gravity', False):
                continue

            rb = ent.physics.rigid_body
            g_scale = float(ent.props.get('gravity_scale', 1.0))

            if ent.physics.is_3d:
                if use_3d_gravity and gy != 0.0:
                    rb.add_force(gx * rb.mass * g_scale, gy * rb.mass * g_scale, gz * rb.mass * g_scale)
                if wx != 0.0 or wy != 0.0 or wz != 0.0:
                    rb.add_force(wx, wy, wz)
            else:
                if use_2d_gravity:
                    rb.speed_x += gx * g_scale * dt
                    rb.speed_y += gy * g_scale * dt
                if wx != 0.0 or wy != 0.0:
                    inv_m = (1.0 / rb.mass) if rb.mass > 0.0 else 0.0
                    rb.speed_x += wx * inv_m * dt
                    rb.speed_y += wy * inv_m * dt

__all__ = [
    'PointLight2D',
    'WorldEnvironment',
]
