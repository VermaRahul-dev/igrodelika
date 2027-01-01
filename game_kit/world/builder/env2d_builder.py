from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..components.environment import PointLight2D
from .utils import parse_rgba

if TYPE_CHECKING:
    from ..world import World


class Env2DBuilder:
    """Builds 2D parallax layers, static AABB colliders, and 2D point lights."""

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
        if world.environment.mode == '3d':
            return

        cls._build_parallax(world, cfg)
        cls._build_colliders(world, cfg)
        cls._build_lights(world, cfg)

    @classmethod
    def _build_parallax(cls, world: World, cfg: dict[str, Any]) -> None:
        from graphic_kit.g2d.renderers.scene2d_renderer import ParallaxLayer2D

        for idx, layer_spec in enumerate(cfg.get('parallax') or ()):
            if not isinstance(layer_spec, dict):
                continue
            world.environment.parallax_layers.append(
                ParallaxLayer2D(
                    layer_id=str(layer_spec.get('id') or f'layer_{idx}'),
                    visual=layer_spec.get('visual') or layer_spec.get('texture') or layer_spec.get('color'),
                    z_layer=int(layer_spec.get('z_layer', -10)),
                    parallax_x=float(layer_spec.get('parallax_x', layer_spec.get('parallax', 1.0))),
                    parallax_y=float(layer_spec.get('parallax_y', layer_spec.get('parallax', 1.0))),
                    scroll_speed_x=float(layer_spec.get('scroll_speed_x', 0.0)),
                    scroll_speed_y=float(layer_spec.get('scroll_speed_y', 0.0)),
                    width=float(layer_spec['width']) if 'width' in layer_spec else None,
                    height=float(layer_spec['height']) if 'height' in layer_spec else None,
                    y=float(layer_spec.get('y', layer_spec.get('offset_y', 0.0))),
                    repeat_x=bool(layer_spec.get('repeat_x', True)),
                    repeat_y=bool(layer_spec.get('repeat_y', False)),
                    tint=parse_rgba(layer_spec.get('tint')),
                    shader=layer_spec.get('shader'),
                    visible=bool(layer_spec.get('visible', True)),
                )
            )

    @classmethod
    def _build_colliders(cls, world: World, cfg: dict[str, Any]) -> None:
        add_static = getattr(world.collision, 'add_static_collider', None)
        if not callable(add_static):
            return

        for box_spec in cfg.get('colliders') or cfg.get('walls') or ():
            if isinstance(box_spec, (list, tuple)) and len(box_spec) >= 4:
                add_static(float(box_spec[0]), float(box_spec[1]), float(box_spec[2]), float(box_spec[3]))
            elif isinstance(box_spec, dict):
                x, y = float(box_spec.get('x', 0.0)), float(box_spec.get('y', 0.0))
                w, h = float(box_spec.get('width', 32.0)), float(box_spec.get('height', 32.0))
                add_static(x, y, x + w, y + h)

    @classmethod
    def _build_lights(cls, world: World, cfg: dict[str, Any]) -> None:
        for idx, l_spec in enumerate(cfg.get('lights') or ()):
            if isinstance(l_spec, dict) and 'x' in l_spec and 'y' in l_spec:
                world.environment.lights.append(
                    PointLight2D(
                        light_id=str(l_spec.get('id') or f'light2d_{idx}'),
                        x=float(l_spec['x']),
                        y=float(l_spec['y']),
                        radius=float(l_spec.get('radius', 200.0)),
                        color=parse_rgba(l_spec.get('color', (1.0, 0.85, 0.55, 1.0))),
                        intensity=float(l_spec.get('intensity', 1.0)),
                    )
                )
