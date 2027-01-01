from __future__ import annotations

from typing import Any

from input_kit.state import InputState

from .base import BaseInputController

DEFAULT_BINDINGS_2D: dict[str, tuple[str, ...]] = {
    'move_up': ('w', 'up'),
    'move_down': ('s', 'down'),
    'move_left': ('a', 'left'),
    'move_right': ('d', 'right'),
    'jump': ('space', 'k'),
    'fire': ('j', 'z', 'enter'),
    'special': ('l', 'x'),
    'sprint': ('shift', 'lshift', 'rshift'),
    'zoom_in': ('=', '+'),
    'zoom_out': ('-', '_'),
}

CONTROL_PRESETS_2D: dict[str, dict[str, Any]] = {
    'shooter': {
        'mode': 'free_xy',
        'allow_move': True,
        'allow_jump': False,
        'allow_fire': True,
        'auto_flip_x': False,
    },
    'platformer': {
        'mode': 'platformer',
        'allow_move': True,
        'allow_jump': True,
        'allow_fire': True,
        'auto_flip_x': True,
    },
    'beatemup': {
        'mode': 'beatemup',
        'allow_move': True,
        'allow_jump': True,
        'allow_fire': True,
        'auto_flip_x': True,
    },
    'gallery': {
        'mode': 'gallery',
        'allow_move': False,
        'allow_jump': False,
        'allow_fire': True,
        'auto_flip_x': False,
    },
    'spectator': {
        'mode': 'spectator',
        'allow_move': False,
        'allow_jump': False,
        'allow_fire': False,
        'auto_flip_x': False,
    },
    
}


class Player2DInputController(BaseInputController):
    """Translates `InputState` into 2D/2.5D actor movement, shooting/attacks, camera zoom, and entity possession."""

    DEFAULT_BINDINGS = DEFAULT_BINDINGS_2D
    CONTROL_PRESETS = CONTROL_PRESETS_2D
    DEFAULT_PRESET = 'shooter'

    def __init__(
        self,
        *,
        preset: str = 'shooter',
        bindings: dict[str, tuple[str, ...] | list[str] | str] | None = None,
        move_speed: float = 260.0,
        sprint_speed: float = 420.0,
        jump_impulse: float = 440.0,
        fire_cooldown: float = 0.16,
    ) -> None:
        super().__init__(preset=preset, bindings=bindings)
        self.move_speed: float = float(move_speed)
        self.sprint_speed: float = float(sprint_speed)
        self.jump_impulse: float = float(jump_impulse)
        self.fire_cooldown: float = float(fire_cooldown)
        self._fire_timer: float = 0.0
        self.on_fire: Any = None  # callback(world, actor, target_xy)

    def possess(
        self,
        world: Any,
        target: Any,
        *,
        preset: str | None = None,
        attach_camera: bool = True,
    ) -> None:
        if preset is None and self.preset == 'spectator':
            preset = 'shooter'
        super().possess(world, target, preset=preset, attach_camera=attach_camera)

    def reset(self) -> None:
        self._fire_timer = 0.0

    def update(self, dt: float, world: Any, state: InputState, actor: Any = None, **kwargs: Any) -> None:
        if not self.enabled or world is None:
            return
        if actor is not None:
            self.actor = actor

        self._fire_timer = max(0.0, self._fire_timer - dt)
        cam = getattr(world, 'active_camera', None)

        if cam is not None:
            if self.is_action_down(state, 'zoom_in'):
                cam.zoom = min(getattr(cam, 'max_zoom', 3.0), cam.zoom + 1.2 * dt)
            if self.is_action_down(state, 'zoom_out'):
                cam.zoom = max(getattr(cam, 'min_zoom', 0.3), cam.zoom - 1.2 * dt)

        if self.preset == 'spectator':
            if cam is not None:
                spd = self.sprint_speed * dt
                if self.is_action_down(state, 'move_left'):
                    cam.x -= spd
                if self.is_action_down(state, 'move_right'):
                    cam.x += spd
                if self.is_action_down(state, 'move_up'):
                    cam.y += spd
                if self.is_action_down(state, 'move_down'):
                    cam.y -= spd
            return

        if self.actor is None or getattr(self.actor, 'destroyed', False):
            return

        ent = self.actor
        phys = getattr(ent, 'physics', None)
        rb = phys.rigid_body if phys is not None else getattr(ent, 'rigid_body', None)
        speed = self.sprint_speed if self.is_action_down(state, 'sprint') else self.move_speed
        mode = self.rules.get('mode', 'free_xy')

        if self.rules.get('allow_move', True):
            dx = (1.0 if self.is_action_down(state, 'move_right') else 0.0) - (1.0 if self.is_action_down(state, 'move_left') else 0.0)
            dy = (1.0 if self.is_action_down(state, 'move_up') else 0.0) - (1.0 if self.is_action_down(state, 'move_down') else 0.0)

            if self.rules.get('auto_flip_x', False) and dx != 0.0:
                if hasattr(ent, 'flip_x'):
                    ent.flip_x = dx < 0.0
                elif getattr(ent, 'visual2d', None) is not None:
                    ent.visual2d.flip_x = dx < 0.0

            if mode == 'platformer':
                if rb is not None:
                    rb.speed_x = dx * speed
                else:
                    ent.transform.tx += dx * speed * dt
            else:
                if rb is not None:
                    rb.speed_x = dx * speed
                    rb.speed_y = dy * speed
                else:
                    ent.transform.tx += dx * speed * dt
                    ent.transform.ty += dy * speed * dt

        if self.rules.get('allow_jump', False) and self.is_action_just_pressed(state, 'jump'):
            if mode == 'beatemup' and hasattr(ent, 'jump_25d'):
                ent.jump_25d(self.jump_impulse)
            elif rb is not None and ent.props.get('grounded', True):
                rb.speed_y = self.jump_impulse

        lmb_ptr = next((p for p in state.pointers.values() if p.active and p.just_pressed and p.button == 0), None)
        fire_pressed = self.is_action_down(state, 'fire') or (lmb_ptr is not None)
        if self.rules.get('allow_fire', True) and fire_pressed and self._fire_timer <= 0.0:
            self._fire_timer = self.fire_cooldown
            target_xy = None
            if lmb_ptr is not None and cam is not None and hasattr(cam, 'screen_to_world'):
                target_xy = cam.screen_to_world(lmb_ptr.x, lmb_ptr.y)
            if callable(self.on_fire):
                self.on_fire(world, ent, target_xy)
