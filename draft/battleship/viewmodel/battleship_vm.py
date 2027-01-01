from __future__ import annotations

from typing import Any

from kivy.clock import Clock
from kivy.event import EventDispatcher
from kivy.properties import BooleanProperty, DictProperty, StringProperty

from asset_kit.asset_cache import CacheScope
from asset_kit.manager.asset_manager import AssetManager
from game_kit.world.builder.world_builder import WorldBuilder
from model.battleship_core import BattleshipCore
from model.battleship_world import (
    BattleshipBoardWorld,
    BotFleetPlacedEvent,
    BotShotEvent,
)

class BattleshipViewModel(EventDispatcher):
    """ViewModel Морского боя: связывает UI с двумя мирами и событиями AI-бота."""

    player_ships_text = StringProperty('010')
    enemy_ships_text = StringProperty('010')
    face_icon = StringProperty('emoticon-happy-outline')
    status_key = StringProperty('battleship.status.setup')
    status_args = DictProperty({})
    is_setup_phase = BooleanProperty(True)
    can_start_battle = BooleanProperty(True)
    has_holding_ship = BooleanProperty(False)

    mode = StringProperty('dark')
    seed = StringProperty('#0277BD')
    lang = StringProperty('en')

    __events__ = ('on_dialog', 'on_theme_changed')

    def __init__(self, assets: AssetManager, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.assets = assets
        self.lang = assets.lang or 'en'

        bundle = self.assets.load_bundle('battleship', scope=CacheScope.SHARED)
        worlds_dict = bundle.get('worlds', {})
        manifest = next(iter(worlds_dict.values()), bundle)

        self.core = BattleshipCore(size=10)
        self.player_world = BattleshipBoardWorld(self.core, is_enemy=False)
        self.enemy_world = BattleshipBoardWorld(self.core, is_enemy=True)

        self.enemy_world.on(BotFleetPlacedEvent, self._on_bot_fleet_placed)
        self.enemy_world.on(BotShotEvent, self._on_bot_shot)

        default_ts = f'battleship_{self.mode}'
        WorldBuilder.build(
            self.player_world,
            manifest,
            id='player_fleet',
            default_tileset=default_ts,
        )
        WorldBuilder.build(
            self.enemy_world,
            manifest,
            id='enemy_radar',
            default_tileset=default_ts,
        )
        self._bind_world_inputs()
        self._sync_ui()

    def _bind_world_inputs(self) -> None:
        p_ctrl = getattr(self.player_world, 'input', None)
        if p_ctrl is not None:
            p_ctrl.rules['use_pointer'] = False
            p_ctrl.on_restart = lambda _w: self.rotate_ship() if self.is_setup_phase else None

        e_ctrl = getattr(self.enemy_world, 'input', None)
        if e_ctrl is not None:
            e_ctrl.rules['use_pointer'] = False
            e_ctrl.on_cell_select = lambda _w, r, c, btn: (
                self.on_enemy_board_click(r, c) if btn == 0 else None
            )

    def on_dialog(self, kind: str, payload: dict[str, Any]) -> None:
        pass

    def on_theme_changed(self, seed: str, mode: str, bg_color: tuple[float, ...]) -> None:
        pass

    @property
    def current_bg_color(self) -> tuple[float, float, float, float]:
        if self.player_world.maps:
            ts_name = f'battleship_{self.mode}'
            ts_spec = self.player_world.map.tilesets.get(ts_name, {})
            if isinstance(ts_spec, dict) and 'background_color' in ts_spec:
                return tuple(ts_spec['background_color'])  # type: ignore[return-value]
        return (0.04, 0.06, 0.10, 1.0)

    # ------------------------------------------------------------------ #
    #  Команды от View
    # ------------------------------------------------------------------ #

    def on_player_board_hover(self, row: int, col: int) -> None:
        if self.core.phase != 'setup' or self.core.holding_length is None:
            return
        if self.core.hover_cell != (row, col):
            self.core.hover_cell = (row, col)
            self.player_world.sync_from_core()

    def on_player_board_click(self, row: int, col: int, button: str = 'left') -> None:
        if self.core.phase != 'setup':
            return
        if button == 'right':
            if self.core.rotate_holding_ship():
                self.player_world.sync_from_core()
            return

        self.core.handle_setup_click(row, col)
        self.player_world.sync_from_core()
        self._sync_ui()

    def rotate_ship(self) -> None:
        if self.core.rotate_holding_ship():
            self.player_world.sync_from_core()

    def reshuffle_fleet(self) -> None:
        if self.core.reshuffle_player():
            self.player_world.sync_from_core()
            self._sync_ui()

    def start_battle(self) -> None:
        if self.core.start_battle():
            self.player_world.sync_from_core()
            self.enemy_world.sync_from_core()
            self._sync_ui()

    def on_enemy_board_click(self, row: int, col: int) -> None:
        if self.core.phase == 'over' or not self.core.player_turn:
            return

        res = self.core.player_shoot(row, col)
        if res == 'invalid':
            return

        self.enemy_world.sync_from_core()
        if res in ('hit', 'sunk', 'win'):
            self.enemy_world.spawn_boom(row, col, scale=2.2 if res in ('sunk', 'win') else 1.5)

        self._sync_ui(last_player_res=res)

        if res == 'win':
            self._finish_game(won=True)

    def set_language(self, new_lang: str) -> None:
        if new_lang and self.lang != new_lang:
            self.lang = new_lang
            self.assets.lang = new_lang

    def apply_theme(self, seed: str, mode: str) -> None:
        self.seed = seed
        self.mode = mode
        ts_name = f'battleship_{mode}'
        self.player_world.set_tileset(ts_name)
        self.enemy_world.set_tileset(ts_name)
        self.player_world.sync_from_core()
        self.enemy_world.sync_from_core()
        self.dispatch('on_theme_changed', seed, mode, self.current_bg_color)

    def restart_game(self) -> None:
        self.core.reset()
        self.player_world.reset_board()
        self.enemy_world.reset_board()
        self._sync_ui()

    # ------------------------------------------------------------------ #
    #  Реакция на события AI-бота
    # ------------------------------------------------------------------ #

    def _on_bot_fleet_placed(self, _ev: BotFleetPlacedEvent) -> None:
        self._sync_ui()

    def _on_bot_shot(self, ev: BotShotEvent) -> None:
        self.player_world.sync_from_core()
        if ev.result in ('hit', 'sunk', 'lose'):
            self.player_world.spawn_boom(
                ev.row,
                ev.col,
                scale=2.2 if ev.result in ('sunk', 'lose') else 1.5,
            )

        self._sync_ui(last_bot_res=ev.result)

        if ev.result == 'lose':
            self.enemy_world.sync_from_core()
            self._finish_game(won=False)

    def _sync_ui(self, *, last_player_res: str = '', last_bot_res: str = '') -> None:
        self.player_ships_text = f'{self.core.player_board.alive_ships_count:03d}'
        self.enemy_ships_text = f'{self.core.enemy_board.alive_ships_count:03d}'

        self.is_setup_phase = (self.core.phase == 'setup')
        self.can_start_battle = self.core.is_fleet_ready
        self.has_holding_ship = (self.core.holding_length is not None)

        if self.core.phase == 'setup':
            self.face_icon = 'emoticon-happy-outline'
            if self.core.holding_length is not None:
                self.status_key = 'battleship.status.place_ship'
                self.status_args = {'size': self.core.holding_length}
            else:
                self.status_key = 'battleship.status.setup'
                self.status_args = {}
        elif self.core.phase == 'battle':
            if last_player_res == 'sunk':
                self.status_key = 'battleship.status.sunk_again'
            elif last_player_res == 'hit':
                self.status_key = 'battleship.status.hit_again'
            elif last_bot_res in ('hit', 'sunk'):
                self.status_key = 'battleship.status.bot_hit'
            elif self.core.player_turn:
                self.status_key = 'battleship.status.your_turn'
            else:
                self.status_key = 'battleship.status.bot_turn'
            self.status_args = {}
        else:
            self.face_icon = 'emoticon-cool-outline' if self.core.player_won else 'emoticon-dead-outline'
            self.status_key = 'battleship.status.win' if self.core.player_won else 'battleship.status.lose'
            self.status_args = {}

    def _finish_game(self, *, won: bool) -> None:
        Clock.schedule_once(
            lambda _dt: self.dispatch('on_dialog', 'result', {'won': won}),
            0.5,
        )
