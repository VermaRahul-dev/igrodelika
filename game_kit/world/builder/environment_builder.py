from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .utils import parse_rgba, parse_vec3

if TYPE_CHECKING:
    from ..world import World


class EnvironmentBuilder:
    """Applies common world environment parameters (mode, physics bounds, weather, time)."""

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
        env = world.environment

        if 'type' in cfg:
            env.mode = str(cfg['type']).strip().lower()
        elif 'mode' in cfg:
            env.mode = str(cfg['mode']).strip().lower()

        if 'gravity' in cfg:
            env.gravity = parse_vec3(cfg['gravity'])

        raw_wind = cfg.get('wind') or cfg.get('wind_speed')
        if isinstance(raw_wind, (list, tuple)):
            env.wind = parse_vec3(raw_wind)

        if 'ground_y' in cfg:
            env.ground_y = float(cfg['ground_y']) if cfg['ground_y'] is not None else None

        raw_fb = cfg.get('floor_bounds')
        if isinstance(raw_fb, (list, tuple)) and len(raw_fb) >= 2:
            env.floor_bounds = (float(raw_fb[0]), float(raw_fb[1]))

        if 'lane_tolerance' in cfg:
            lt = cfg['lane_tolerance']
            env.lane_tolerance = float(lt) if lt is not None else None
            if hasattr(world.collision, 'lane_tolerance'):
                world.collision.lane_tolerance = env.lane_tolerance

        raw_amb = cfg.get('ambient_color')
        if isinstance(raw_amb, (list, tuple)) and len(raw_amb) >= 3:
            env.ambient_color = parse_rgba(raw_amb)

        if 'time_of_day' in cfg:
            env.set_time(cfg['time_of_day'])
        if 'time_scale' in cfg:
            env.time_scale = float(cfg['time_scale'])
        if 'cloud_coverage' in cfg or 'weather' in cfg:
            env.set_weather(
                cfg.get('weather', cfg.get('cloud_coverage', 0.35)),
                density=float(cfg['cloud_density']) if 'cloud_density' in cfg else None,
                fog_density=float(cfg['fog_density']) if 'fog_density' in cfg else None,
            )

        if isinstance(cfg.get('models'), dict):
            env.models_catalog = dict(cfg['models'])
        if isinstance(cfg.get('lighting'), dict):
            env.lighting_config = dict(cfg['lighting'])
