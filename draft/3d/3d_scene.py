from __future__ import annotations

from kivy.app import App

from backend.kivy.kivy_impl import get_kivy_engine
from input_kit.state import InputState
from ui_kit.game.g3d.scene3d_view import Scene3dView


class Demo3DApp(App):
    def build(self) -> Scene3dView:
        get_kivy_engine()
        return Scene3dView(
            manifest='scene_3d',
            input_handler=self._on_extra_input,
        )

    @staticmethod
    def _on_extra_input(dt: float, state: InputState) -> None:
        # Дополнительные горячие клавиши демки (например, смена клипов NPC по 1..0)
        pass


if __name__ == '__main__':
    Demo3DApp().run()
