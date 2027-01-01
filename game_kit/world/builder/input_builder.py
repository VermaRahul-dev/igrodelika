from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..world import World


class InputBuilder:
    """Builds and attaches gameplay input controllers (`grid`, `player2d`, `player3d`) to `world.input`."""

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
        raw_input = cfg.get('input')
        if raw_input is None or raw_input is False:
            return

        if isinstance(raw_input, list):
            from game_kit.inputs import CompositeInputController

            controllers = []
            for item in raw_input:
                if isinstance(item, dict):
                    ctrl = cls._build_single(world, item)
                    if ctrl is not None:
                        controllers.append(ctrl)
            if controllers:
                world.input = CompositeInputController(controllers)
            return

        if isinstance(raw_input, str):
            raw_input = {'preset': raw_input}

        if isinstance(raw_input, dict):
            ctrl = cls._build_single(world, raw_input)
            if ctrl is not None:
                world.input = ctrl

    @classmethod
    def _build_single(cls, world: World, spec: dict[str, Any]) -> Any:
        from game_kit.inputs import (
            GridInputController,
            Player2DInputController,
            Player3DInputController,
        )

        kind = str(spec.get('type') or spec.get('controller') or '').strip().lower()
        if not kind:
            if world.environment.mode == '3d':
                kind = 'player3d'
            elif world.active_map is not None or world.environment.mode in ('tile', 'topdown', 'board'):
                kind = 'grid'
            else:
                kind = 'player2d'

        kwargs = dict(spec)
        kwargs.pop('type', None)
        kwargs.pop('controller', None)
        target_ref = kwargs.pop('target', 'player')
        attach_cam = bool(kwargs.pop('attach_camera', False))
        cam_mode = kwargs.pop('camera_mode', None)
        watch_refs = kwargs.pop('watch_targets', None)

        if kind in ('grid', 'tile', 'board', 'rts'):
            ctrl = GridInputController(**kwargs)
        elif kind in ('2d', 'player2d', 'platformer', 'shooter'):
            ctrl = Player2DInputController(**kwargs)
        elif kind in ('3d', 'player3d'):
            ctrl = Player3DInputController(**kwargs)
        else:
            return None

        target_ent = cls._resolve_target(world, target_ref)
        if target_ent is not None:
            if kind in ('3d', 'player3d'):
                ctrl.possess(
                    world,
                    target_ent,
                    mode=str(cam_mode or 'first_person'),
                    preset=ctrl.preset,
                    attach_camera=attach_cam,
                )
            else:
                ctrl.possess(world, target_ent, attach_camera=attach_cam)

        if isinstance(watch_refs, list) and hasattr(ctrl, 'watch_targets'):
            resolved_watch = []
            for ref in watch_refs:
                if ref is None or ref == 'free':
                    resolved_watch.append(None)
                elif isinstance(ref, str):
                    ent = world.entities.get(ref)
                    if ent is not None:
                        resolved_watch.append(ent)
            ctrl.watch_targets = resolved_watch

        return ctrl

    @staticmethod
    def _resolve_target(world: World, target_ref: Any) -> Any:
        if target_ref is None or target_ref is False:
            return None
        if isinstance(target_ref, str):
            ent = world.entities.get(target_ref)
            if ent is not None:
                return ent
            for candidate in getattr(world, 'entities', ()):
                info = getattr(candidate, 'info', None)
                if info is not None and (info.name == target_ref or target_ref in info.tags):
                    return candidate
        return None
