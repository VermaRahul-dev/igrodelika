from __future__ import annotations

import math
from typing import Any

from input_kit.state import InputState

from ..base import BaseInputController
from .bindings import CONTROL_PRESETS_3D, DEFAULT_BINDINGS_3D
from .interaction import Interaction3DHelper
from .look import Camera3DLookHelper


class Player3DInputController(BaseInputController):
    """Translates `InputState` into 3D character movement, camera look, object grab, and door interaction."""

    DEFAULT_BINDINGS = DEFAULT_BINDINGS_3D
    CONTROL_PRESETS = CONTROL_PRESETS_3D
    DEFAULT_PRESET = 'character'

    def __init__(
        self,
        *,
        preset: str = 'character',
        bindings: dict[str, tuple[str, ...] | list[str] | str] | None = None,
        walk_speed: float = 3.2,
        sprint_speed: float = 6.2,
        crouch_speed: float = 1.6,
        aim_speed: float = 1.8,
        fly_speed: float = 6.0,
        mouse_sensitivity: float = 0.25,
        fp_mouse_sensitivity: float = 0.05,
        mouse_look_fp: bool = True,
        invert_y: bool = False,
        invert_x: bool = False,
        grab_distance: float = 2.6,
        hold_distance: float = 1.7,
        throw_impulse: float = 9.5,
        default_fov: float = 65.0,
        aim_fov: float = 42.0,
    ) -> None:
        self.look = Camera3DLookHelper(
            mouse_sensitivity=mouse_sensitivity,
            fp_mouse_sensitivity=fp_mouse_sensitivity,
            mouse_look_fp=mouse_look_fp,
            invert_y=invert_y,
            invert_x=invert_x,
            default_fov=default_fov,
            aim_fov=aim_fov,
        )
        self.interaction = Interaction3DHelper(
            grab_distance=grab_distance,
            hold_distance=hold_distance,
            throw_impulse=throw_impulse,
        )
        super().__init__(preset=preset, bindings=bindings)

        self.walk_speed: float = float(walk_speed)
        self.sprint_speed: float = float(sprint_speed)
        self.crouch_speed: float = float(crouch_speed)
        self.aim_speed: float = float(aim_speed)
        self.fly_speed: float = float(fly_speed)

        self.combat_mode: bool = False
        self.aim_mode: bool = False
        self.is_crouching: bool = False
        self.is_sprinting: bool = False
        self.active_slot: int = 0
        self.watch_targets: list[Any] = []

    @property
    def held_entity(self):
        return self.interaction.held_entity

    def set_preset(self, preset_name: str) -> None:
        super().set_preset(preset_name)
        if not self.rules.get('allow_use', True) and self.interaction.held_entity is not None:
            self.interaction.release(throw=False)

    def feed_mouse_delta(self, dx: float, dy: float) -> None:
        self.look.feed_mouse_delta(dx, dy)

    def reset(self) -> None:
        self.look.clear()

    def try_grab_or_use(self, world: Any, actor: Any, cam: Any) -> bool:
        return self.interaction.try_grab_or_use(world, actor, cam)

    def release_held_entity(self, *, throw: bool = False, cam: Any = None) -> None:
        self.interaction.release(throw=throw, cam=cam)

    def possess(
        self,
        world: Any,
        target: Any,
        *,
        mode: str = 'first_person',
        preset: str = 'character',
        attach_camera: bool = True,
    ) -> None:
        if target is None or target.destroyed:
            return
        self.set_preset(preset)
        self.actor = target
        if attach_camera:
            self.look.watch(world, target, mode=mode)

    def unpossess(self, world: Any, *, fallback_preset: str = 'spectator'):
        prev = self.actor
        self.actor = None
        self.set_preset(fallback_preset)
        self.look.watch(world, None)
        return prev

    def update(
        self,
        dt: float,
        world: Any,
        state: InputState,
        actor: Any = None,
        *,
        in_focus: bool = True,
    ) -> None:
        if not self.enabled or world is None:
            self.look.clear()
            return
        if actor is not None:
            self.actor = actor

        cam = getattr(world, 'active_camera', None)
        if cam is None:
            self.look.clear()
            return

        if not in_focus:
            self.look.clear()
            self.interaction.update_held(dt, cam)
            return

        self.look.update_look(state, cam, self.actor, preset=self.preset)

        rmb_down = any(p.active and p.button == 2 for p in state.pointers.values())
        lmb_just = any(p.just_pressed and p.button == 0 for p in state.pointers.values())

        if self.interaction.held_entity is not None and lmb_just:
            self.interaction.release(throw=True, cam=cam)

        if self.rules.get('allow_combat', False):
            self.aim_mode = rmb_down
            if rmb_down:
                self.combat_mode = True
        else:
            self.aim_mode = False

        if self.rules.get('allow_zoom', True):
            self.look.update_zoom(
                dt,
                cam,
                zoom_in=self.is_action_down(state, 'zoom_in'),
                zoom_out=self.is_action_down(state, 'zoom_out'),
                aim_mode=self.aim_mode,
            )

        self._handle_camera_shortcuts(world, cam, state)
        self._handle_slots(state)

        if self.rules.get('allow_fly', False) or (getattr(cam, 'mode', 'free') == 'free' and getattr(cam, 'target', None) is None):
            self._update_fly(dt, cam, state)
            self.interaction.update_held(dt, cam)
            return

        ent = self.actor
        if not self.rules.get('allow_move', False) or ent is None or ent.destroyed:
            self.interaction.update_held(dt, cam)
            return

        if self.rules.get('allow_use', False) and self.is_action_just_pressed(state, 'use'):
            self.interaction.try_grab_or_use(world, ent, cam)

        self._update_character_move(dt, cam, state, ent)
        self.interaction.update_held(dt, cam)

    def _handle_camera_shortcuts(self, world: Any, cam: Any, state: InputState) -> None:
        ent = self.actor
        if self.is_action_just_pressed(state, 'toggle_view'):
            if getattr(cam, 'target', None) is None and ent is not None:
                self.look.watch(world, ent, mode='first_person')
            elif getattr(cam, 'target', None) is not None:
                next_mode = 'first_person' if getattr(cam, 'mode', 'third_person') == 'third_person' else 'third_person'
                cam.set_mode(next_mode)

        if self.is_action_just_pressed(state, 'exit_camera') and self.preset == 'camera_view' and ent is not None:
            self.look.watch(world, ent)
            self.set_preset('character')

        if self.is_action_just_pressed(state, 'next_camera') and self.watch_targets:
            cur = getattr(cam, 'target', None)
            idx = 0
            for i, t in enumerate(self.watch_targets):
                if t is cur:
                    idx = (i + 1) % len(self.watch_targets)
                    break
            nxt = self.watch_targets[idx]
            self.look.watch(world, nxt)
            if nxt is None:
                self.set_preset('spectator')
            elif nxt is ent:
                self.set_preset('character')
            else:
                self.set_preset('camera_view')

    def _handle_slots(self, state: InputState) -> None:
        if not self.rules.get('allow_slots', False):
            return
        for idx in range(10):
            if self.is_action_just_pressed(state, f'slot_{(idx + 1) % 10}'):
                self.active_slot = idx
                if self.actor is not None:
                    self.actor.props['active_slot'] = idx
                    vis2d = getattr(self.actor, 'visual2d', None)
                    slots = vis2d.slots if vis2d is not None else None
                    if slots is not None and hasattr(slots, 'select'):
                        slots.select(idx)
                break

    def _update_fly(self, dt: float, cam: Any, state: InputState) -> None:
        mult = 2.2 if self.is_action_down(state, 'sprint') else (0.35 if self.is_action_down(state, 'crouch') else 1.0)
        step = self.fly_speed * mult * dt
        fx, fz = cam.forward_xz
        rx, rz = cam.right_xz
        if self.is_action_down(state, 'move_forward'):
            cam.x += fx * step
            cam.z += fz * step
        if self.is_action_down(state, 'move_backward'):
            cam.x -= fx * step
            cam.z -= fz * step
        if self.is_action_down(state, 'move_left'):
            cam.x -= rx * step
            cam.z -= rz * step
        if self.is_action_down(state, 'move_right'):
            cam.x += rx * step
            cam.z += rz * step
        if self.is_action_down(state, 'fly_up'):
            cam.y += step
        if self.is_action_down(state, 'fly_down'):
            cam.y -= step

    def _update_character_move(self, dt: float, cam: Any, state: InputState, ent: Any) -> None:
        if self.is_action_just_pressed(state, 'crouch'):
            self.is_crouching = not self.is_crouching
            if self.is_crouching:
                self.is_sprinting = False

        sprint_held = self.is_action_down(state, 'sprint')
        self.is_sprinting = sprint_held and not self.is_crouching and not self.aim_mode

        fx, fz = cam.forward_xz
        rx, rz = cam.right_xz
        mx, mz = 0.0, 0.0
        if self.is_action_down(state, 'move_forward'):
            mx += fx
            mz += fz
        if self.is_action_down(state, 'move_backward'):
            mx -= fx
            mz -= fz
        if self.is_action_down(state, 'move_right'):
            mx += rx
            mz += rz
        if self.is_action_down(state, 'move_left'):
            mx -= rx
            mz -= rz

        moving = (mx != 0.0 or mz != 0.0)
        if self.is_crouching:
            speed = self.crouch_speed
        elif self.aim_mode:
            speed = self.aim_speed
        elif self.is_sprinting:
            speed = self.sprint_speed
        else:
            speed = self.walk_speed

        phys = getattr(ent, 'physics', None)
        rb = phys.rigid_body if phys is not None else None
        grounded = bool(ent.props.get('grounded', True))
        in_air = rb is not None and not grounded and abs(rb.speed_y) > 0.35

        if rb is not None:
            if moving:
                eff_speed = speed * (0.45 if in_air else 1.0)
                rb.set_velocity_along_axis(mx, 0.0, mz, eff_speed)
            elif not in_air:
                rb.speed_x = 0.0
                rb.speed_z = 0.0

        vis3d = getattr(ent, 'visual3d', None)
        if self.is_action_just_pressed(state, 'jump') and rb is not None and not in_air:
            length = math.hypot(mx, mz) or 1.0
            nx = (mx / length) if moving else 0.0
            nz = (mz / length) if moving else 0.0
            if moving and self.is_sprinting:
                rb.add_impulse(nx * rb.mass * 2.2, rb.mass * 7.2, nz * rb.mass * 2.2)
            elif moving:
                rb.add_impulse(nx * rb.mass * 1.1, rb.mass * 7.8, nz * rb.mass * 1.1)
            else:
                rb.add_impulse(0.0, rb.mass * 8.4, 0.0)
            if vis3d is not None:
                vis3d.play_clip('jump')

        anim = vis3d.animator if vis3d is not None else None
        if anim is None or anim.current_clip != 'jump' or anim.finished:
            if self.is_crouching:
                desired_state = 'crouch'
            elif moving:
                desired_state = 'run' if self.is_sprinting else 'walk'
            else:
                desired_state = 'aim' if self.aim_mode else 'idle'
            cur_state = vis3d.state if vis3d is not None else 'idle'
            if cur_state != desired_state:
                ent.set_state(desired_state)
