from __future__ import annotations

from typing import Any

from kivy.core.window import Window
from kivy.metrics import dp

from di.engine import Engine
from input_kit.state import InputState
from ui_kit import StyledBoxLayout, StyledButton, StyledLabel, Theme, UI
from ui_kit.dialogs.styled_popup import StyledPopup
from ui_kit.dialogs.theme_picker_dialog import ThemePickerDialog
from ui_kit.game.tilemap.tilemap_view import TileMapView
from ui_kit.widgets.styled_dropdown import StyledDropdown
from ui_kit.widgets.styled_timer import StyledSegmentDisplay
from ui_kit.widgets.styled_tool_bar import StyledToolBar
from viewmodel.battleship_vm import BattleshipViewModel

_BTN_NAMES: dict[int, str] = {
    0: 'left',
    1: 'middle',
    2: 'right',
}

class BattleshipScreen(StyledBoxLayout):
    """Экран Морского боя: два поля 10x10 рядом, расстановка кораблей и стрельба через InputState."""

    def __init__(self, vm: BattleshipViewModel, **kwargs: Any) -> None:
        super().__init__(
            orientation='vertical',
            style='',
            size_x='fill',
            size_y='fill',
            padding='10dp',
            spacing='8dp',
            **kwargs,
        )
        self.vm = vm

        self._build_toolbar()
        self._build_hud()
        self._build_setup_bar()
        self._build_boards_area()
        self._bind_viewmodel()
        self._start_loop()

    def _build_toolbar(self) -> None:
        top_bar = StyledToolBar(height=dp(48), tool_action=self._on_toolbar_action)

        top_bar.add_tool(
            'battleship.toolbar.rules',
            icon='help-circle-outline',
            tool_id='rules',
            style='text-button',
        )
        top_bar.add_divider()

        self.lang_dropdown = StyledDropdown(
            trailing_icon='chevron-down',
            style='outlined-button',
            auto_translate=False,
            size_hint=(None, None),
            width=dp(88),
            height=dp(38),
            auto_size=False,
            menu_width_mode='field',
            value=self.vm.lang,
            items=[
                {'text': 'RU', 'value': 'ru'},
                {'text': 'EN', 'value': 'en'},
            ],
            on_select=lambda _dd, val, *_a: self.vm.set_language(val),
        )
        top_bar.add_widget(self.lang_dropdown)

        top_bar.add_tool(
            'battleship.toolbar.theme',
            icon='palette',
            tool_id='pick_color',
            style='outlined-button',
        )
        self.add_widget(top_bar)

    def _start_loop(self) -> None:
        Engine.loop.target_fps = 60.0
        Engine.loop.set_tick_callback(self._on_frame_tick)
        Engine.loop.start()

    def _on_frame_tick(self, dt: float, state: InputState) -> None:
        clamped_dt = min(dt, 0.1)
        self._process_input(clamped_dt, state)
        self.player_map.update(clamped_dt)
        self.enemy_map.update(clamped_dt)

    def _process_input(self, dt: float, state: InputState) -> None:
        p_ctrl = getattr(self.vm.player_world, 'input', None)
        e_ctrl = getattr(self.vm.enemy_world, 'input', None)

        if any(isinstance(w, StyledPopup) for w in Window.children):
            for ctrl in (p_ctrl, e_ctrl):
                if ctrl is not None and ctrl.enabled:
                    ctrl.reset()
                    ctrl.enabled = False
            return

        if p_ctrl is not None:
            p_ctrl.enabled = self.vm.is_setup_phase
            if p_ctrl.enabled:
                p_ctrl.update(dt, self.vm.player_world, state, view=self.player_map)

        if e_ctrl is not None:
            e_ctrl.enabled = not self.vm.is_setup_phase
            if e_ctrl.enabled:
                e_ctrl.update(dt, self.vm.enemy_world, state, view=self.enemy_map)

        if self.vm.is_setup_phase and self.vm.has_holding_ship:
            mx, my = state.mouse_pos
            kivy_my = Window.height - my
            if self.player_map.collide_point(mx, kivy_my):
                row_f, col_f = self.player_map.screen_to_world(mx, kivy_my)
                r, c = int(row_f), int(col_f)
                if 0 <= r < 10 and 0 <= c < 10:
                    self.vm.on_player_board_hover(r, c)

        for ptr in state.pointers.values():
            if not ptr.just_pressed:
                continue
            kivy_y = Window.height - ptr.y
            if self.player_map.collide_point(ptr.x, kivy_y):
                row_f, col_f = self.player_map.screen_to_world(ptr.x, kivy_y)
                r, c = int(row_f), int(col_f)
                if 0 <= r < 10 and 0 <= c < 10:
                    self.vm.on_player_board_click(r, c, button=_BTN_NAMES.get(ptr.button, 'left'))
                break
            if self.enemy_map.collide_point(ptr.x, kivy_y) and ptr.button == 0:
                row_f, col_f = self.enemy_map.screen_to_world(ptr.x, kivy_y)
                r, c = int(row_f), int(col_f)
                if 0 <= r < 10 and 0 <= c < 10:
                    self.vm.on_enemy_board_click(r, c)
                break

    def _build_hud(self) -> None:
        hud = StyledBoxLayout(
            orientation='horizontal',
            align_items='center',
            style='surface-container',
            border_radius='10dp',
            padding=('14dp', '8dp'),
            spacing='12dp',
            size_x='fill',
            size_y='auto',
        )

        # Слева — живые корабли игрока
        self.player_display = StyledSegmentDisplay(
            display_text=self.vm.player_ships_text,
            render_mode='led_red',
            size_x=dp(110),
            size_y=dp(48),
        )
        hud.add_widget(self.player_display)

        hud.add_widget(StyledBoxLayout(size_x='fill', size_y=1))

        # По центру — кнопка новой игры
        self.face_btn = StyledButton(
            text='',
            icon=self.vm.face_icon,
            icon_size='28dp',
            icon_gravity='center',
            style='tonal-button',
            size_x=dp(52),
            size_y=dp(48),
            on_release=lambda *_: self.vm.restart_game(),
        )
        hud.add_widget(self.face_btn)

        hud.add_widget(StyledBoxLayout(size_x='fill', size_y=1))

        # Справа — живые корабли противника
        self.enemy_display = StyledSegmentDisplay(
            display_text=self.vm.enemy_ships_text,
            render_mode='led_red',
            size_x=dp(110),
            size_y=dp(48),
        )
        hud.add_widget(self.enemy_display)
        self.add_widget(hud)

        self.status_lbl = StyledLabel(
            text=self.vm.status_key,
            tr_args=dict(self.vm.status_args),
            style='body-medium',
            halign='center',
            size_x='fill',
            size_y='auto',
        )
        self.add_widget(self.status_lbl)

    def _build_setup_bar(self) -> None:
        self.setup_bar = StyledBoxLayout(
            orientation='horizontal',
            align_items='center',
            style='',
            spacing='8dp',
            size_x='fill',
            size_y='auto',
        )
        self.reshuffle_btn = StyledButton(
            text='battleship.btn.reshuffle',
            icon='shuffle-variant',
            style='outlined-button',
            size_x='fill',
            size_y=dp(40),
            on_release=lambda *_: self.vm.reshuffle_fleet(),
        )
        self.rotate_btn = StyledButton(
            text='battleship.btn.rotate',
            icon='rotate-right',
            style='outlined-button',
            size_x='fill',
            size_y=dp(40),
            on_release=lambda *_: self.vm.rotate_ship(),
        )
        self.battle_btn = StyledButton(
            text='battleship.btn.start',
            icon='sword-cross',
            style='button',
            size_x='fill',
            size_y=dp(40),
            on_release=lambda *_: self.vm.start_battle(),
        )
        self.setup_bar.add_widget(self.reshuffle_btn)
        self.setup_bar.add_widget(self.rotate_btn)
        self.setup_bar.add_widget(self.battle_btn)
        self.add_widget(self.setup_bar)

    def _build_boards_area(self) -> None:
        boards_row = StyledBoxLayout(
            orientation='horizontal',
            style='',
            spacing='12dp',
            size_x='fill',
            size_y='fill',
        )

        # Левое поле — наш флот
        left_col = StyledBoxLayout(orientation='vertical', style='', spacing='4dp', size_x='fill', size_y='fill')
        left_col.add_widget(
            StyledLabel(text='battleship.board.player', style='label-large', halign='center', size_x='fill', size_y='auto')
        )
        self.player_map = TileMapView(
            world=self.vm.player_world,
            cell_size=30.0,
            spacing=0.0,
            show_grid=True,
            background_color=self.vm.current_bg_color,
            selection_mode='none',
            box_select_button='none',
            pan_button='middle',
            camera_follow_selection=False,
            auto_fit=True,
            auto_tick=False,
            viewer_team=None,
            size_x='fill',
            size_y='fill',
        )
        left_col.add_widget(self.player_map)

        # Правое поле — радар противника
        right_col = StyledBoxLayout(orientation='vertical', style='', spacing='4dp', size_x='fill', size_y='fill')
        right_col.add_widget(
            StyledLabel(text='battleship.board.enemy', style='label-large', halign='center', size_x='fill', size_y='auto')
        )
        self.enemy_map = TileMapView(
            world=self.vm.enemy_world,
            cell_size=30.0,
            spacing=0.0,
            show_grid=True,
            background_color=self.vm.current_bg_color,
            selection_mode='none',
            box_select_button='none',
            pan_button='middle',
            camera_follow_selection=False,
            auto_fit=True,
            auto_tick=False,
            viewer_team=None,
            size_x='fill',
            size_y='fill',
        )
        right_col.add_widget(self.enemy_map)

        boards_row.add_widget(left_col)
        boards_row.add_widget(right_col)
        self.add_widget(boards_row)

    def _bind_viewmodel(self) -> None:
        self.vm.bind(
            player_ships_text=lambda _vm, val: setattr(self.player_display, 'display_text', val),
            enemy_ships_text=lambda _vm, val: setattr(self.enemy_display, 'display_text', val),
            face_icon=lambda _vm, val: setattr(self.face_btn, 'icon', val),
            status_key=lambda _vm, val: setattr(self.status_lbl, 'text', val),
            status_args=lambda _vm, val: setattr(self.status_lbl, 'tr_args', dict(val)),
            is_setup_phase=self._sync_setup_controls,
            can_start_battle=self._sync_setup_controls,
            has_holding_ship=self._sync_setup_controls,
            on_dialog=self._on_vm_dialog,
            on_theme_changed=self._on_vm_theme_changed,
        )
        self._sync_setup_controls()

    def _sync_setup_controls(self, *_args: Any) -> None:
        in_setup = self.vm.is_setup_phase
        self.reshuffle_btn.disabled = not in_setup
        self.rotate_btn.disabled = not (in_setup and self.vm.has_holding_ship)
        self.battle_btn.disabled = not (in_setup and self.vm.can_start_battle)

    def _on_toolbar_action(self, tool_id: str) -> None:
        if tool_id == 'pick_color':
            ThemePickerDialog.show(self.vm.seed, self.vm.mode, self.vm.apply_theme)
        elif tool_id == 'rules':
            self._show_rules_popup()

    def _on_vm_theme_changed(
        self,
        _vm: Any,
        seed: str,
        mode: str,
        bg_color: tuple[float, ...],
    ) -> None:
        UI.apply_theme(Theme(seed=seed, mode=mode))
        self.player_map.background_color = bg_color
        self.enemy_map.background_color = bg_color

    def _on_vm_dialog(self, _vm: Any, kind: str, payload: dict[str, Any]) -> None:
        if kind == 'result':
            self._show_result_popup(payload)

    def _show_result_popup(self, data: dict[str, Any]) -> None:
        StyledPopup(
            title='battleship.popup.win.title' if data['won'] else 'battleship.popup.lose.title',
            show_close_button=True,
            size_x=dp(400),
            size_y='auto',
            content_widget=StyledLabel(
                text='battleship.popup.win.body' if data['won'] else 'battleship.popup.lose.body',
                style='body-medium',
                size_x='fill',
                size_y='auto',
            ),
            actions=[
                {'text': 'battleship.popup.btn.close', 'style': 'text-button'},
                {
                    'text': 'battleship.popup.btn.play_again',
                    'style': 'button',
                    'on_release': lambda _p: self.vm.restart_game(),
                },
            ],
        ).open()

    def _show_rules_popup(self) -> None:
        StyledPopup(
            title='battleship.popup.rules.title',
            show_close_button=True,
            size_x=dp(460),
            size_y='auto',
            content_widget=StyledLabel(
                text='battleship.popup.rules.body',
                style='body-medium',
                size_x='fill',
                size_y='auto',
            ),
            actions=[{'text': 'battleship.popup.btn.ok', 'style': 'button'}],
        ).open()
