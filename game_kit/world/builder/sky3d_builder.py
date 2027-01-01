from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..world import World


class Sky3DBuilder:
    """Builds 3D sky dome and 24-hour SkyCycle."""

    SKY_KEYS: tuple[str, ...] = (
        'sky_radius',
        'time_of_day',
        'weather',
        'cloud_coverage',
        'cloud_density',
        'moon_phase',
    )

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
        if world.environment.mode != '3d':
            return
        if not any(k in cfg for k in cls.SKY_KEYS):
            return

        from asset_kit.manager.asset_manager import AssetManager
        from game_kit.world.components.sky_cycle import TIME_PRESETS, SkyCycle
        from graphic_kit.g3d.factories import ModelFactory

        mgr = AssetManager.default()
        raw_tod = cfg.get('time_of_day', 'day')
        init_hours = (
            TIME_PRESETS.get(raw_tod.strip().lower(), 13.0)
            if isinstance(raw_tod, str)
            else float(raw_tod)
        )
        raw_wind = cfg.get('wind_speed') or cfg.get('wind') or (0.012, 0.006)
        wind_2d = (float(raw_wind[0]), float(raw_wind[-1]))

        cycle = SkyCycle(
            init_hours,
            time_scale=float(cfg.get('time_scale', 0.0)),
            transition_speed=float(cfg.get('transition_speed', 4.0)),
            moon_phase=float(cfg.get('moon_phase', 0.35)),
            moon_offset_deg=float(cfg.get('moon_offset_deg', 155.0)),
            moon_inclination_deg=float(cfg.get('moon_inclination_deg', 14.0)),
            moon_color=cfg.get('moon_color', 'blue'),
            moon_horizon_tint=bool(cfg.get('moon_horizon_tint', True)),
            stars_intensity=float(cfg.get('stars_intensity', 1.0)),
            cloud_coverage=float(cfg.get('cloud_coverage', 0.30)),
            cloud_density=float(cfg.get('cloud_density', 0.55)),
            wind_speed=wind_2d,
        )
        if 'weather' in cfg:
            cycle.set_weather(cfg['weather'], smooth=False)

        sky_shader_asset = mgr.load_shader(str(cfg.get('sky_shader', 'sky3d')))
        sky_model, _ = ModelFactory.build_geometry(
            {
                'type': 'sky_dome',
                'radius': float(cfg.get('sky_radius', 85.0)),
                'below_horizon': float(cfg.get('below_horizon', 0.35)),
            },
            shader=sky_shader_asset,
            color=cycle.zenith_color,
        )
        world.environment.attach_sky(
            cycle,
            sky_model,
            follow_camera=bool(cfg.get('sky_follow_camera', True)),
        )
