from __future__ import annotations

from typing import Any

from kivy.clock import Clock
from kivy.event import EventDispatcher
from kivy.properties import BooleanProperty, DictProperty, StringProperty

from app_games.tetris.model.tetris_world import (
    HardDropCommand,
    MoveTetrisCommand,
    RestartTetrisCommand,
    RotateTetrisCommand,
    SoftDropCommand,
    TetrisGameOverEvent,
    TetrisStateChangedEvent,
    TetrisWorld,
)
from asset_kit.asset_cache import CacheScope
from asset_kit.manager.asset_manager import AssetManager
from game_kit.world.builder.world_builder import WorldBuilder


class TetrisViewModel(EventDispatcher):
    """ViewModel Тетриса: связывает TetrisWorld со свойствами интерфейса."""

    score_text = StringProperty('000000')
    lines_text = StringProperty('000000')
    display_blinking = BooleanProperty(False)
    face_icon = StringProperty('emoticon-happy-outline')
    status_key = StringProperty('tetris.status.playing')
    status_args = DictProperty({'level': 1})

    mode = StringProperty('dark')
    seed = StringProperty('#5E35B1')
    lang = StringProperty('en')

    __events__ = ('on_dialog', 'on_theme_changed')

    def __init__(self, assets: AssetManager, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.assets = assets
        self.lang = assets.lang or 'en'

        bundle = self.assets.load_bundle('tetris', scope=CacheScope.SHARED)
        worlds_dict = bundle.get('worlds', {})
        manifest = next(iter(worlds_dict.values()), bundle)

        self.world = TetrisWorld()
        WorldBuilder.build(
            self.world,
            manifest,
            default_tileset=f'tetris_{self.mode}',
        )
        self._bind_world_input()

        self._tilesets: dict[str, dict[str, Any]] = {
            'light': self.assets.load_tileset('tetris_light', scope=CacheScope.SHARED),
            'dark':  self.assets.load_tileset('tetris_dark', scope=CacheScope.SHARED),
        }

        self.world.on(TetrisStateChangedEvent, self._on_state_changed)
        self.world.on(TetrisGameOverEvent, self._on_game_over)

        self._sync_initial_state()

    def _bind_world_input(self) -> None:
        ctrl = getattr(self.world, 'input', None)
        if ctrl is None:
            return
        ctrl.on_step = self._on_input_step
        ctrl.on_action = lambda _w, _a: self.hard_drop()
        ctrl.on_restart = lambda _w: self.restart_game()

    def _on_input_step(self, _world: Any, _actor: Any, dr: int, dc: int) -> None:
        if dc < 0:
            self.move_left()
        elif dc > 0:
            self.move_right()
        elif dr > 0:
            self.soft_drop()
        elif dr < 0:
            self.rotate()

    def on_dialog(self, kind: str, payload: dict[str, Any]) -> None:
        pass

    def on_theme_changed(self, seed: str, mode: str, bg_color: tuple[float, ...]) -> None:
        pass

    @property
    def current_bg_color(self) -> tuple[float, float, float, float]:
        raw = self._tilesets[self.mode].get('background_color', (0.04, 0.05, 0.08, 1.0))
        return tuple(raw)  # type: ignore[return-value]

    # ------------------------------------------------------------------ #
    #  Команды от View
    # ------------------------------------------------------------------ #

    def move_left(self) -> None:
        self.world.send_command(MoveTetrisCommand(dc=-1))

    def move_right(self) -> None:
        self.world.send_command(MoveTetrisCommand(dc=1))

    def rotate(self) -> None:
        self.world.send_command(RotateTetrisCommand())

    def soft_drop(self) -> None:
        self.world.send_command(SoftDropCommand())

    def hard_drop(self) -> None:
        self.world.send_command(HardDropCommand())

    def set_language(self, new_lang: str) -> None:
        if new_lang and self.lang != new_lang:
            self.lang = new_lang
            self.assets.lang = new_lang

    def apply_theme(self, seed: str, mode: str) -> None:
        self.seed = seed
        self.mode = mode
        self.world.set_tileset(f'tetris_{mode}')
        self.dispatch('on_theme_changed', seed, mode, self.current_bg_color)

    def restart_game(self) -> None:
        self.display_blinking = False
        self.face_icon = 'emoticon-happy-outline'
        self.world.send_command(RestartTetrisCommand())

    # ------------------------------------------------------------------ #
    #  Реакция на события TetrisWorld
    # ------------------------------------------------------------------ #

    def _sync_initial_state(self) -> None:
        core = self.world.core
        self.score_text = f'{min(999999, core.score):06d}'
        self.lines_text = f'{min(999999, core.lines):06d}'
        self.display_blinking = False
        self.face_icon = 'emoticon-happy-outline'
        self.status_key = 'tetris.status.playing'
        self.status_args = {'level': core.level}

    def _on_state_changed(self, ev: TetrisStateChangedEvent) -> None:
        self.score_text = f'{min(999999, ev.score):06d}'
        self.lines_text = f'{min(999999, ev.lines):06d}'

        if ev.step_event == 'reset':
            self.display_blinking = False
            self.face_icon = 'emoticon-happy-outline'

        if ev.step_event != 'over':
            self.status_key = 'tetris.status.playing'
            self.status_args = {'level': ev.level}

    def _on_game_over(self, ev: TetrisGameOverEvent) -> None:
        self.display_blinking = True
        self.face_icon = 'emoticon-dead-outline'
        self.status_key = 'tetris.status.over'
        self.status_args = {'score': ev.score}
        Clock.schedule_once(
            lambda _dt: self.dispatch(
                'on_dialog',
                'result',
                {'score': ev.score, 'lines': ev.lines},
            ),
            0.45,
        )
