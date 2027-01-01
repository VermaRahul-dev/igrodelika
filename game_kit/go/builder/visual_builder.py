from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..components.appearance2d import Appearance2D
from ..components.appearance3d import Appearance3D
from ..components.visual_slots import VisualSlots
from .utils import parse_tint, parse_vec3

if TYPE_CHECKING:
    from ..game_object import GameObject


class VisualBuilder:
    """Builds Appearance2D and Appearance3D components and applies post-attach visual fitting."""

    @classmethod
    def build_2d(cls, cfg: dict[str, Any]) -> Appearance2D | None:
        raw_visuals = cfg.get('visuals') or cfg.get('assets')
        if raw_visuals is None and 'current_visual' not in cfg and 'width' not in cfg and 'size' not in cfg:
            return None

        raw_state = cfg.get('initial_state') or cfg.get('state')
        if raw_state:
            initial_state = str(raw_state).strip().lower()
        elif isinstance(raw_visuals, dict) and raw_visuals:
            initial_state = 'default' if 'default' in raw_visuals else str(next(iter(raw_visuals.keys()))).strip().lower()
        else:
            initial_state = 'default'

        if isinstance(raw_visuals, str):
            visuals: dict[str, Any] = {'default': raw_visuals}
            if initial_state != 'default':
                visuals[initial_state] = raw_visuals
        elif isinstance(raw_visuals, (list, tuple)):
            visuals = {'default': tuple(raw_visuals)}
            if initial_state != 'default':
                visuals[initial_state] = tuple(raw_visuals)
        elif isinstance(raw_visuals, dict):
            visuals = dict(raw_visuals)
        else:
            visuals = {}

        raw_size = cfg.get('size')
        if isinstance(raw_size, (list, tuple)) and len(raw_size) >= 2:
            w, h = float(raw_size[0]), float(raw_size[1])
        else:
            w = float(cfg.get('width', 32.0))
            h = float(cfg.get('height', 32.0))

        raw_slots = cfg.get('slots')
        slots = VisualSlots(raw_slots) if isinstance(raw_slots, dict) and raw_slots else None

        return Appearance2D(
            visuals=visuals,
            overlay_layers=cfg.get('overlay_layers'),
            slots=slots,
            width=w,
            height=h,
            anchor=str(cfg.get('anchor', 'bottom_center')),
            has_shadow=bool(cfg.get('has_shadow', False)),
            current_visual=cfg.get('current_visual'),
            flip_x=bool(cfg.get('flip_x', False)),
            flip_y=bool(cfg.get('flip_y', False)),
            state=initial_state,
            tint_color=parse_tint(cfg),
            visible=bool(cfg.get('visible', True)),
            playing=bool(cfg.get('playing', True)),
        )

    @classmethod
    def build_3d(cls, cfg: dict[str, Any]) -> Appearance3D:
        model_obj = cfg.get('model')
        if isinstance(model_obj, str) and model_obj.strip():
            from asset_kit.manager.asset_manager import AssetManager

            mgr = AssetManager.default()
            name = model_obj.strip()
            try:
                model_obj = mgr.load_model_bundle(name)
            except FileNotFoundError:
                model_obj = mgr.load_model(name)

        model_offset = parse_vec3(cfg.get('model_offset'))
        initial_state = str(cfg.get('initial_state') or cfg.get('state') or 'idle').lower()

        return Appearance3D(
            model=model_obj,
            gpu_skinning=bool(cfg.get('gpu_skinning', True)),
            model_offset=model_offset,
            anim_speed=float(cfg.get('anim_speed', 1.0)),
            loop_anim=bool(cfg['loop_anim']) if 'loop_anim' in cfg else None,
            cast_shadow=bool(cfg.get('cast_shadow', True)),
            receive_shadow=bool(cfg.get('receive_shadow', True)),
            state=initial_state,
            tint_color=parse_tint(cfg),
            visible=bool(cfg.get('visible', True)),
            playing=bool(cfg.get('playing', True)),
        )

    @staticmethod
    def apply_post_build(obj: GameObject, cfg: dict[str, Any]) -> None:
        fit_h = cfg.get('fit_height')
        if fit_h is not None and obj.visual3d is not None:
            obj.visual3d.fit_height(float(fit_h), obj.transform)
            if obj.transform_start is not None:
                obj.transform_start.set_scale(*obj.transform.scale)
