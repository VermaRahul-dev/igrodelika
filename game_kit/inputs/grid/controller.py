from __future__ import annotations

from typing import Any

from input_kit.state import InputState

from ..base import BaseInputController
from ..gestures import PointerHelper, SwipeDetector
from .bindings import CONTROL_PRESETS_GRID, DEFAULT_BINDINGS_GRID, DIR_MAP
from .rts import RtsSelectionHelper

class GridInputController(BaseInputController):
    """Unified controller for tile-based, board, puzzle, arcade, and Warcraft-style RTS games."""

    DEFAULT_BINDINGS = DEFAULT_BINDINGS_GRID
    CONTROL_PRESETS = CONTROL_PRESETS_GRID
    DEFAULT_PRESET = 'turn_step'

    def __init__(
        self,
        *,
        preset: str = 'turn_step',
        bindings: dict[str, tuple[str, ...] | list[str] | str] | None = None,
        repeat_delay: float = 0.22,
        repeat_interval: float = 0.11,
        buffer_ttl: float = 0.20,
        swipe_threshold_px: float = 28.0,
        stick_threshold_px: float = 16.0,
        camera_scroll_speed: float = 420.0,
        player_team_id: int = 0,
    ) -> None:
        super().__init__(preset=preset, bindings=bindings)
        self.repeat_delay: float = float(repeat_delay)
        self.repeat_interval: float = float(repeat_interval)
        self.buffer_ttl: float = float(buffer_ttl)
        self.stick_threshold_px: float = float(stick_threshold_px)
        self.camera_scroll_speed: float = float(camera_scroll_speed)

        self.swipe = SwipeDetector(threshold_px=swipe_threshold_px)
        self.rts = RtsSelectionHelper(player_team_id=player_team_id)

        self._dir_stack: list[str] = []
        self._hold_timer: float = 0.0
        self._repeating: bool = False

        self.buffered_dir: tuple[int, int] | None = None
        self._buffer_timer: float = 0.0

        self._stick_ptr_id: int | None = None
        self._stick_start: tuple[float, float] | None = None
        self.current_hold_dir: str | None = None

        self.cursor_cell: tuple[int, int] = (0, 0)

        self.on_step: Any = None
        self.on_move_dir: Any = None
        self.on_action: Any = None
        self.on_secondary: Any = None
        self.on_undo: Any = None
        self.on_restart: Any = None
        self.on_pause: Any = None
        self.on_cell_select: Any = None
        self.on_rts_command: Any = None

    @property
    def selected_entities(self) -> list[Any]:
        return self.rts.selected_entities

    @property
    def selection_box(self) -> tuple[float, float, float, float] | None:
        return self.rts.selection_box

    def reset(self) -> None:
        self._dir_stack.clear()
        self._hold_timer = 0.0
        self._repeating = False
        self.buffered_dir = None
        self._buffer_timer = 0.0
        self._stick_ptr_id = None
        self._stick_start = None
        self.current_hold_dir = None
        self.swipe.reset()
        self.rts.reset()

    def update(self, dt: float, world: Any, state: InputState, actor: Any = None, **kwargs: Any) -> None:
        if not self.enabled or world is None:
            return
        if actor is not None:
            self.actor = actor
        view = kwargs.get('view')

        if self.is_action_just_pressed(state, 'pause') and callable(self.on_pause):
            self.on_pause(world)
        if self.is_action_just_pressed(state, 'restart') and callable(self.on_restart):
            self.on_restart(world)
        if self.is_action_just_pressed(state, 'undo') and callable(self.on_undo):
            self.on_undo(world)

        mode = self.rules.get('mode', 'turn_step')
        if mode == 'turn_step':
            self._update_turn_step(dt, world, state)
        elif mode == 'arcade_flow':
            self._update_arcade_flow(dt, world, state)
        elif mode == 'arcade_hold':
            self._update_arcade_hold(world, state, view=view)
        elif mode == 'board_swipe':
            self._update_board_swipe(world, state)
        elif mode == 'board_cursor':
            self._update_board_cursor(world, state, view=view)
        elif mode == 'rts':
            self._update_rts(dt, world, state, view=view)
    def _update_turn_step(self, dt: float, world: Any, state: InputState) -> None:
        for d_name in ('up', 'down', 'left', 'right'):
            if self.is_action_just_pressed(state, d_name):
                if d_name in self._dir_stack:
                    self._dir_stack.remove(d_name)
                self._dir_stack.append(d_name)
                self._hold_timer = 0.0
                self._repeating = False
                self._emit_step(world, DIR_MAP[d_name])
            elif not self.is_action_down(state, d_name) and d_name in self._dir_stack:
                self._dir_stack.remove(d_name)

        if self._dir_stack:
            self._hold_timer += dt
            threshold = self.repeat_interval if self._repeating else self.repeat_delay
            if not (self._hold_timer < threshold):
                self._hold_timer = 0.0
                self._repeating = True
                self._emit_step(world, DIR_MAP[self._dir_stack[-1]])
        else:
            self._hold_timer = 0.0
            self._repeating = False

        if self.rules.get('use_swipe', True):
            swipe_dir = self.swipe.update(state)
            if swipe_dir is not None:
                self._emit_step(world, swipe_dir)

        if self.is_action_just_pressed(state, 'action') and callable(self.on_action):
            self.on_action(world, self.actor)

    def _update_arcade_flow(self, dt: float, world: Any, state: InputState) -> None:
        if self._buffer_timer > 0.0:
            self._buffer_timer = max(0.0, self._buffer_timer - dt)
            if not (self._buffer_timer > 0.0):
                self.buffered_dir = None

        chosen: tuple[int, int] | None = None
        for d_name, vec in DIR_MAP.items():
            if self.is_action_just_pressed(state, d_name):
                chosen = vec
                break

        if chosen is None and self.rules.get('use_swipe', True):
            chosen = self.swipe.update(state)

        if chosen is None:
            for d_name, vec in DIR_MAP.items():
                if self.is_action_down(state, d_name):
                    chosen = vec
                    break

        if chosen is not None:
            self.buffered_dir = chosen
            self._buffer_timer = self.buffer_ttl

        if self.buffered_dir is not None:
            consumed = self._emit_step(world, self.buffered_dir)
            if consumed is True:
                self.buffered_dir = None
                self._buffer_timer = 0.0

        if self.is_action_just_pressed(state, 'action') and callable(self.on_action):
            self.on_action(world, self.actor)
        if self.is_action_just_pressed(state, 'secondary') and callable(self.on_secondary):
            self.on_secondary(world, self.actor)

    def _update_arcade_hold(self, world: Any, state: InputState, *, view: Any = None) -> None:
        from kivy.core.window import Window

        stack_changed = False
        for d_name in ('up', 'down', 'left', 'right'):
            if self.is_action_just_pressed(state, d_name):
                if d_name in self._dir_stack:
                    self._dir_stack.remove(d_name)
                self._dir_stack.append(d_name)
                stack_changed = True
            elif not self.is_action_down(state, d_name) and d_name in self._dir_stack:
                self._dir_stack.remove(d_name)
                stack_changed = True

        if stack_changed:
            self._set_hold_dir(world, self._dir_stack[-1] if self._dir_stack else None)

        if self.is_action_just_pressed(state, 'action') and callable(self.on_action):
            self.on_action(world, self.actor)
        if self.is_action_just_pressed(state, 'secondary') and callable(self.on_secondary):
            self.on_secondary(world, self.actor)

        if self._stick_ptr_id is None:
            for ptr in state.pointers.values():
                if ptr.active and ptr.just_pressed and ptr.button == 0:
                    if view is not None and hasattr(view, 'collide_point'):
                        kivy_y = Window.height - ptr.y
                        if not view.collide_point(ptr.x, kivy_y):
                            continue
                    self._stick_ptr_id = ptr.id
                    self._stick_start = (float(ptr.x), float(ptr.y))
                    break
        else:
            ptr = state.pointers.get(self._stick_ptr_id)
            if ptr is None or not ptr.active or ptr.just_released:
                if ptr is not None and self._stick_start is not None:
                    dx = float(ptr.x) - self._stick_start[0]
                    dy = float(ptr.y) - self._stick_start[1]
                    if max(abs(dx), abs(dy)) < self.stick_threshold_px and callable(self.on_action):
                        self.on_action(world, self.actor)
                self._stick_ptr_id = None
                self._stick_start = None
                if not self._dir_stack:
                    self._set_hold_dir(world, None)
            elif self._stick_start is not None:
                dx = float(ptr.x) - self._stick_start[0]
                dy = float(ptr.y) - self._stick_start[1]
                if max(abs(dx), abs(dy)) >= self.stick_threshold_px:
                    if abs(dx) > abs(dy):
                        stick_dir = 'right' if dx >= 0.0 else 'left'
                    else:
                        stick_dir = 'up' if dy < 0.0 else 'down'
                    self._set_hold_dir(world, stick_dir)

    def _set_hold_dir(self, world: Any, dir_name: str | None) -> None:
        if dir_name == self.current_hold_dir:
            return
        self.current_hold_dir = dir_name
        if callable(self.on_move_dir):
            self.on_move_dir(world, self.actor, dir_name)

    def _update_board_swipe(self, world: Any, state: InputState) -> None:
        move_dir: tuple[int, int] | None = None
        for d_name, vec in DIR_MAP.items():
            if self.is_action_just_pressed(state, d_name):
                move_dir = vec
                break
        if move_dir is None:
            move_dir = self.swipe.update(state)
        if move_dir is not None:
            self._emit_step(world, move_dir)

    def _update_board_cursor(self, world: Any, state: InputState, *, view: Any = None) -> None:
        tmap = getattr(world, 'active_map', None)
        rows = getattr(tmap, 'rows', 8)
        cols = getattr(tmap, 'cols', 8)
        r, c = self.cursor_cell

        for d_name, (dr, dc) in DIR_MAP.items():
            if self.is_action_just_pressed(state, d_name):
                r = max(0, min(rows - 1, r + dr))
                c = max(0, min(cols - 1, c + dc))
                self.cursor_cell = (r, c)

        if self.is_action_just_pressed(state, 'action') and callable(self.on_cell_select):
            self.on_cell_select(world, r, c, 0)
        if self.is_action_just_pressed(state, 'secondary') and callable(self.on_cell_select):
            self.on_cell_select(world, r, c, 2)

        ptr = PointerHelper.get_just_pressed(state)
        if ptr is not None:
            cell = PointerHelper.screen_to_cell(world, ptr.x, ptr.y, view=view)
            if cell is not None:
                self.cursor_cell = cell
                if callable(self.on_cell_select):
                    self.on_cell_select(world, cell[0], cell[1], ptr.button)

    def _update_rts(self, dt: float, world: Any, state: InputState, *, view: Any = None) -> None:
        self.rts.prune_destroyed()

        cam = getattr(world, 'active_camera', None)
        if cam is not None:
            spd = self.camera_scroll_speed * dt
            if self.is_action_down(state, 'left'):
                cam.x -= spd
            if self.is_action_down(state, 'right'):
                cam.x += spd
            if self.is_action_down(state, 'up'):
                cam.y += spd
            if self.is_action_down(state, 'down'):
                cam.y -= spd

        self.rts.handle_control_groups(world, state, ctrl_down=self.is_action_down(state, 'ctrl'))

        if self.is_action_just_pressed(state, 'stop'):
            self.rts.issue_stop(world, on_rts_command=self.on_rts_command)

        self.rts.update_selection(
            world,
            state,
            view=view,
            additive=self.is_action_down(state, 'shift'),
        )
        self.rts.handle_right_click(
            world,
            state,
            view=view,
            on_rts_command=self.on_rts_command,
        )

    def _emit_step(self, world: Any, direction: tuple[int, int]) -> bool | None:
        dr, dc = direction
        if callable(self.on_step):
            return self.on_step(world, self.actor, dr, dc)
        ent = self.actor
        grid = getattr(ent, 'grid', None) if ent is not None else None
        if grid is not None and hasattr(grid, 'try_step'):
            return bool(grid.try_step(dr, dc))
        return None
