from __future__ import annotations

from kivy.app import App

from backend.kivy.kivy_impl import get_kivy_engine
from game_kit.go.components.door import DoorComponent
from input_kit.state import InputState
from ui_kit.game.g3d.scene3d_view import Scene3dView

class Doors3DApp(App):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.peek_mode: bool = False
        self._shift_was_down: bool = False
        self._shift_used_for_run: bool = False
        self.view: Scene3dView | None = None

    def build(self) -> Scene3dView:
        get_kivy_engine()
        self.view = Scene3dView(
            manifest='doors_test',
            input_handler=self._on_input,
        )
        return self.view

    def _find_nearest_door(self, max_dist: float = 2.8) -> tuple[object, DoorComponent] | None:
        if self.view is None or self.view.world is None:
            return None
        player = self.view.world.entities.get('player')
        if player is None:
            return None
        px, py, pz = player.transform.position
        best: tuple[object, DoorComponent] | None = None
        best_d2 = max_dist * max_dist
        for ent in self.view.world.entities:
            if not ent.destroyed and isinstance(ent.modifiers, DoorComponent):
                door = ent.modifiers
                ax, ay, az = door.anchor_pos
                d2 = (ax - px) ** 2 + (az - pz) ** 2
                if best_d2 >= d2 and door.door_height >= abs(ay - py):
                    best_d2 = d2
                    best = (ent, door)
        return best

    def _on_input(self, dt: float, inp: InputState) -> None:
        if self.view is None or self.view.world is None:
            return

        ctrl = self.view.controller
        shift_held = ctrl.is_action_down(inp, 'sprint')
        moving = any(
            ctrl.is_action_down(inp, act)
            for act in ('move_forward', 'move_backward', 'move_left', 'move_right')
        )

        if shift_held and not self._shift_was_down:
            self._shift_used_for_run = False
        elif shift_held and moving:
            self._shift_used_for_run = True
        elif not shift_held and self._shift_was_down:
            if not self._shift_used_for_run:
                self.peek_mode = not self.peek_mode
                ctrl.rules['allow_use'] = not self.peek_mode
                lbl = 'ПРИОТКРЫТИЕ (55%)' if self.peek_mode else 'ПОЛНОЕ ОТКРЫТИЕ (100%)'
                print(f'[3D Doors] Режим дверей: {lbl}')
            self._shift_used_for_run = False
        self._shift_was_down = shift_held

        if self.peek_mode and ctrl.is_action_just_pressed(inp, 'use'):
            hit = self._find_nearest_door()
            if hit is not None:
                door_obj, door = hit
                door.interact(door_obj, peek=True, peek_ratio=0.55)

if __name__ == '__main__':
    Doors3DApp().run()
