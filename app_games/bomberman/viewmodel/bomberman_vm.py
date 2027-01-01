from __future__ import annotations

from typing import Any

from kivy.clock import Clock
from kivy.event import EventDispatcher
from kivy.properties import BooleanProperty, DictProperty, NumericProperty, StringProperty

from app_games.bomberman.model.bomberman_world import (
    BombermanGameOverEvent,
    BombermanStateChangedEvent,
    BombermanWorld,
    MoveBomberCommand,
    PlaceBombCommand,
    RestartBombermanCommand,
)
from asset_kit.asset_cache import CacheScope
from asset_kit.manager.asset_manager import AssetManager
from game_kit.world.builder.world_builder import WorldBuilder


class BombermanViewModel(EventDispatcher):
    """ViewModel Бомбермена: связывает BombermanWorld со свойствами интерфейса."""

    score_text = StringProperty('000000')
    enemies_text = StringProperty('004')
    display_blinking = BooleanProperty(False)
    face_icon = StringProperty('emoticon-happy-outline')
    status_key = StringProperty('bomberman.status.playing')
    status_args = DictProperty({'level': 1, 'bombs': 1, 'range': 2})

    mode = StringProperty('dark')
    seed = StringProperty('#E65100')
    lang = StringProperty('en')
    level_num = NumericProperty(1)
    bombs_num = NumericProperty(1)
    range_num = NumericProperty(2)

    __events__ = ('on_dialog', 'on_theme_changed')

    def __init__(self, assets: AssetManager, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.assets = assets
        self.lang = assets.lang or 'en'

        bundle = self.assets.load_bundle('bomberman', scope=CacheScope.SHARED)
        worlds_dict = bundle.get('worlds', {})
        world_manifest = next(iter(worlds_dict.values()), bundle)

        self._tilesets: dict[str, dict[str, Any]] = {
            'light': self.assets.load_tileset('bomberman_light', scope=CacheScope.SHARED),
            'dark':  self.assets.load_tileset('bomberman_dark', scope=CacheScope.SHARED),
        }

        self.world = BombermanWorld()
        WorldBuilder.build(
            self.world,
            world_manifest,
            default_tileset=f'bomberman_{self.mode}',
        )
        self._bind_world_input()

        self.world.on(BombermanStateChangedEvent, self._on_state_changed)
        self.world.on(BombermanGameOverEvent, self._on_game_over)

        self._sync_initial_state()

    def _bind_world_input(self) -> None:
        ctrl = getattr(self.world, 'input', None)
        if ctrl is None:
            return
        ctrl.on_step = lambda _w, _a, dr, dc: self.move(dr, dc)
        ctrl.on_action = lambda _w, _a: self.place_bomb()
        ctrl.on_restart = lambda _w: self.restart_game()

    def on_dialog(self, kind: str, payload: dict[str, Any]) -> None:
        pass

    def on_theme_changed(self, seed: str, mode: str, bg_color: tuple[float, ...]) -> None:
        pass

    @property
    def current_bg_color(self) -> tuple[float, float, float, float]:
        raw = self._tilesets[self.mode].get('background_color', (0.05, 0.06, 0.08, 1.0))
        return tuple(raw)  # type: ignore[return-value]

    def move(self, dr: int, dc: int) -> None:
        self.world.send_command(MoveBomberCommand(dr=dr, dc=dc))

    def place_bomb(self) -> None:
        self.world.send_command(PlaceBombCommand())

    def set_language(self, new_lang: str) -> None:
        if new_lang and self.lang != new_lang:
            self.lang = new_lang
            self.assets.lang = new_lang

    def apply_theme(self, seed: str, mode: str) -> None:
        self.seed = seed
        self.mode = mode
        self.world.set_tileset(f'bomberman_{mode}')
        self.dispatch('on_theme_changed', seed, mode, self.current_bg_color)

    def restart_game(self) -> None:
        self.display_blinking = False
        self.face_icon = 'emoticon-happy-outline'
        self.world.send_command(RestartBombermanCommand())

    def _sync_initial_state(self) -> None:
        core = self.world.core
        self.score_text = f'{min(999999, core.score):06d}'
        self.enemies_text = f'{len(core.enemies):03d}'
        self.display_blinking = False
        self.face_icon = 'emoticon-happy-outline'
        self.status_key = 'bomberman.status.playing'
        self.status_args = {'level': core.level, 'bombs': core.max_bombs, 'range': core.blast_range}
        self.level_num = core.level
        self.bombs_num = core.max_bombs
        self.range_num = core.blast_range

    def _on_state_changed(self, ev: BombermanStateChangedEvent) -> None:
        self.score_text = f'{min(999999, ev.score):06d}'
        self.enemies_text = f'{max(0, ev.enemies_left):03d}'
        self.level_num = ev.level
        self.bombs_num = ev.max_bombs
        self.range_num = ev.blast_range

        if ev.step_event == 'reset':
            self.display_blinking = False
            self.face_icon = 'emoticon-happy-outline'

        if ev.enemies_left == 0:
            self.status_key = 'bomberman.status.door_open'
            self.status_args = {'level': ev.level}
        else:
            self.status_key = 'bomberman.status.playing'
            self.status_args = {'level': ev.level, 'bombs': ev.max_bombs, 'range': ev.blast_range}

    def _on_game_over(self, ev: BombermanGameOverEvent) -> None:
        self.display_blinking = True
        self.face_icon = 'emoticon-cool-outline' if ev.won else 'emoticon-dead-outline'
        self.status_key = 'bomberman.status.win' if ev.won else 'bomberman.status.over'
        self.status_args = {'score': ev.score, 'level': ev.level}
        Clock.schedule_once(
            lambda _dt: self.dispatch(
                'on_dialog',
                'result',
                {'won': ev.won, 'score': ev.score, 'level': ev.level},
            ),
            0.5,
        )
