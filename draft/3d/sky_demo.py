from __future__ import annotations

from kivy.app import App

from backend.kivy.kivy_impl import get_kivy_engine
from input_kit.state import InputState
from ui_kit.game.g3d.scene3d_view import Scene3dView

class SkyDemoApp(App):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.view: Scene3dView | None = None

    def build(self) -> Scene3dView:
        get_kivy_engine()
        self.view = Scene3dView(
            manifest='sky_demo',
            follow_entity_id='player',
            camera_mode='first_person',
            control_preset='character',
            input_handler=self._on_extra_input,
        )
        if self.view.world is not None:
            player = self.view.world.entities.get('player')
            self.view.controller.watch_targets = [player, None]

        print(
            '\n[SkyDemo Controls]\n'
            '  Tab           : Переключить камеру: Из глаз (Player) <-> Свободный полёт\n'
            '  1 / 2 / 3 / 4 : Утро / День / Вечер / Ночь\n'
            '  T             : Вкл/выкл авто-течение времени суток\n'
            '  5 / 6         : Режим: лёгкие ОБЛАКА / грозовые ТУЧИ\n'
            '  7 / 8 / 9 / 0 : Погода: Ясно / Переменная / Пасмурно / Шторм\n'
            '  [ / ]         : Уменьшить / увеличить покрытие и плотность облаков\n'
            '  - / =         : Замедлить / ускорить ветер (движение облаков)\n'
            '  R             : Развернуть направление ветра\n'
        )
        return self.view

    def _on_extra_input(self, dt: float, state: InputState) -> None:
        if self.view is None or self.view.world is None:
            return
        env = self.view.world.environment

        if state.is_key_just_pressed('1'):
            env.set_time('morning')
        elif state.is_key_just_pressed('2'):
            env.set_time('day')
        elif state.is_key_just_pressed('3'):
            env.set_time('evening')
        elif state.is_key_just_pressed('4'):
            env.set_time('night')

        if state.is_key_just_pressed('t'):
            env.time_scale = 0.8 if env.time_scale == 0.0 else 0.0

        if state.is_key_just_pressed('5'):
            env.set_weather('partly_cloudy')
        elif state.is_key_just_pressed('6'):
            env.set_weather('storm')

        if state.is_key_just_pressed('7'):
            env.set_weather('clear')
        elif state.is_key_just_pressed('8'):
            env.set_weather('partly_cloudy')
        elif state.is_key_just_pressed('9'):
            env.set_weather('overcast')
        elif state.is_key_just_pressed('0'):
            env.set_weather('storm')

        cov_delta = 0.0
        if state.is_key_down('['):
            cov_delta -= 0.45 * dt
        if state.is_key_down(']'):
            cov_delta += 0.45 * dt
        if cov_delta != 0.0:
            new_cov = max(0.0, min(1.0, env.cloud_coverage + cov_delta))
            new_den = max(0.15, min(1.0, 0.25 + new_cov * 0.75))
            env.set_weather(new_cov, density=new_den)

        wx, wy, wz = env.wind
        if state.is_key_just_pressed('-'):
            env.wind = (wx * 0.6, wy, wz * 0.6)
        elif state.is_key_just_pressed('='):
            if 1e-4 > abs(wx) and 1e-4 > abs(wz):
                env.wind = (0.015, wy, 0.008)
            else:
                env.wind = (wx * 1.5, wy, wz * 1.5)
        elif state.is_key_just_pressed('r'):
            env.wind = (-wx, wy, -wz)

if __name__ == '__main__':
    SkyDemoApp().run()
