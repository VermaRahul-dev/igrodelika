from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from kivy.app import App

from backend.kivy.kivy_impl import get_kivy_engine
from game_kit.world.components.collision_resolver import CollisionEvent
from game_kit.world.protocols import WorldEvent
from input_kit.state import InputState
from ui_kit.game.g2d.scene2d_view import Scene2dView

@dataclass(frozen=True, kw_only=True)
class PlayerDiedEvent(WorldEvent):
    """Событие гибели игрока с запуском заглушки анимации смерти."""

    player: Any
    killer_kind: str

class Platformer2DemoApp(App):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.view: Scene2dView | None = None
        self.spawn_pos: tuple[float, float] = (0.0, 0.0)
        self.player_death_timer: float = 0.0
        self.grabbed_by_barnacle: Any = None
        self._tongues: dict[str, Any] = {}

    def build(self) -> Scene2dView:
        get_kivy_engine()
        self.view = Scene2dView(
            manifest='platformer2',
            follow_entity_id='player',
            control_preset='platformer',
            input_handler=self._on_tick,
        )
        self.view.controller.move_speed = 285.0
        self.view.controller.sprint_speed = 420.0
        self.view.controller.jump_impulse = 565.0

        world = self.view.world
        world.on_collision(self._on_collision)
        world.on(PlayerDiedEvent, self._handle_player_died)

        # Создаём дочерние сущности-языки для каждого паука-барнакла
        for ent in list(world.entities):
            if ent.kind == 'barnacle':
                tongue = world.spawn_entity('barnacle_tongue', position=[ent.x, ent.y])
                if tongue is not None:
                    tongue.props['owner_id'] = ent.entity_id
                    tongue.props['length'] = 20.0
                    tongue.props['dir'] = -1.0  # -1 = опускается вниз, +1 = втягивается вверх
                    self._tongues[ent.entity_id] = tongue

        print(
            '\n[Platformer 2 — Dangerous Dave & Half-Life Mechanics]\n'
            '  A / D (← / →) : Бег влево / вправо\n'
            '  Space         : Прыжок (прыгни на СЛАЙМА сверху, чтобы раздавить!)\n'
            '  F1            : Показать / скрыть коллайдеры и триггеры\n'
            '  R             : Возродиться на старте\n'
        )
        return self.view

    def _trigger_player_death(self, player: Any, killer_kind: str) -> None:
        if self.view is None or player is None or player.destroyed:
            return
        if self.player_death_timer != 0.0:
            return
        self.view.world.emit_event(PlayerDiedEvent(player=player, killer_kind=killer_kind))

    def _handle_player_died(self, ev: PlayerDiedEvent) -> None:
        player = ev.player
        if player is None or player.destroyed or self.player_death_timer != 0.0:
            return

        # Переключаем состояние на 'death' (белый квадрат-заглушка анимации смерти)
        player.state = 'death'
        player.tint_color = (1.0, 1.0, 1.0, 1.0)
        self.player_death_timer = float(player.props.get('death_duration', 0.75))
        self.grabbed_by_barnacle = None

        if player.rigid_body is not None:
            player.rigid_body.speed_x = 0.0
            player.rigid_body.speed_y = 0.0
        self.title = f'Platformer 2 — YOU DIED ({ev.killer_kind})!'

    def _respawn_player(self, player: Any) -> None:
        self.player_death_timer = 0.0
        self.grabbed_by_barnacle = None
        player.state = 'idle'
        player.tint_color = (1.0, 0.88, 0.28, 1.0)
        player.x, player.y = self.spawn_pos
        if player.rigid_body is not None:
            player.rigid_body.speed_x = 0.0
            player.rigid_body.speed_y = 0.0
        self.title = 'Platformer 2 — Dangerous Dave & Half-Life Demo'

    def _on_collision(self, ev: CollisionEvent) -> None:
        if self.view is None or self.player_death_timer != 0.0:
            return
        a, b = ev.entity_a, ev.entity_b
        if a is None or b is None or a.destroyed or b.destroyed:
            return

        kinds = {a.kind, b.kind}
        if 'hero' not in kinds:
            return

        hero = a if a.kind == 'hero' else b
        other = b if a.kind == 'hero' else a

        if other.kind == 'goal_portal':
            self.title = 'Platformer 2 — LEVEL COMPLETE!'
            return

        if other.kind in ('crusher', 'enemy_bullet', 'barnacle'):
            if other.kind == 'enemy_bullet':
                other.destroy()
            self._trigger_player_death(hero, other.kind)
            return

        if other.kind == 'slime':
            if other.state == 'death':
                return
            vy = hero.rigid_body.speed_y if hero.rigid_body is not None else 0.0
            if vy <= 0.0 and hero.y >= other.y + other.height * 0.45:
                other.state = 'death'
                other.tint_color = (1.0, 1.0, 1.0, 1.0)
                other.props['death_timer'] = float(other.props.get('death_duration', 0.45))
                if hero.rigid_body is not None:
                    hero.rigid_body.speed_y = 390.0
            else:
                self._trigger_player_death(hero, 'slime')
            return

        if other.kind == 'barnacle_tongue' and self.grabbed_by_barnacle is None:
            owner_id = other.props.get('owner_id')
            owner = self.view.world.entities.get(owner_id) if owner_id else None
            if owner is not None and not owner.destroyed:
                self.grabbed_by_barnacle = owner
                other.props['dir'] = 1.0

    def _on_tick(self, dt: float, state: InputState) -> None:
        if self.view is None:
            return
        world = self.view.world

        if state.is_key_just_pressed('f1'):
            world.debug_colliders = not world.debug_colliders

        player = world.entities.get('player')
        if player is not None and not player.destroyed:
            if state.is_key_just_pressed('r'):
                self._respawn_player(player)

            # 1. Проигрывание таймера анимации смерти игрока (заглушка белый квадрат)
            if self.player_death_timer != 0.0:
                if player.rigid_body is not None:
                    player.rigid_body.speed_x = 0.0
                    player.rigid_body.speed_y = 0.0
                self.player_death_timer -= dt
                if self.player_death_timer <= 0.0:
                    self._respawn_player(player)

            # 2. Если игрок схвачен языком паука-барнакла — тащим его вверх к потолку
            elif self.grabbed_by_barnacle is not None:
                barn = self.grabbed_by_barnacle
                pull_spd = float(barn.props.get('pull_speed', 180.0))
                player.x = barn.x
                player.y += pull_spd * dt
                if player.rigid_body is not None:
                    player.rigid_body.speed_x = 0.0
                    player.rigid_body.speed_y = 0.0
                if state.is_key_just_pressed('space'):
                    self.grabbed_by_barnacle = None
                    if player.rigid_body is not None:
                        player.rigid_body.speed_y = 420.0
                elif player.y + player.height >= barn.y + 8.0:
                    barn.state = 'eat'
                    self._trigger_player_death(player, 'barnacle')

        # 3. Обновление всех врагов и ловушек уровня
        for ent in list(world.entities):
            if ent.destroyed:
                continue

            # --- ПРЕСС ---
            if ent.kind == 'crusher':
                delay = float(ent.props.get('phase_delay', 0.0))
                if delay > 0.0:
                    ent.props['phase_delay'] = delay - dt
                    continue
                wait = float(ent.props.get('wait_timer', 0.0))
                if wait > 0.0:
                    ent.props['wait_timer'] = wait - dt
                    if ent.props['wait_timer'] <= 0.0:
                        ent.state = 'idle'
                    continue

                top_y = float(ent.props.get('top_y', 270.0))
                bot_y = float(ent.props.get('bottom_y', 0.0))
                going_up = bool(ent.props.get('going_up', False))
                if not going_up:
                    ent.y -= float(ent.props.get('speed_down', 460.0)) * dt
                    if ent.y <= bot_y:
                        ent.y = bot_y
                        ent.state = 'slam'
                        ent.props['going_up'] = True
                        ent.props['wait_timer'] = float(ent.props.get('wait_time', 0.8))
                else:
                    ent.y += float(ent.props.get('speed_up', 140.0)) * dt
                    if ent.y >= top_y:
                        ent.y = top_y
                        ent.props['going_up'] = False
                        ent.props['wait_timer'] = 0.45

            elif ent.kind == 'turret':
                self._update_turret(world, ent, dt)
            elif ent.kind == 'slime':
                self._update_slime(ent, dt)
            elif ent.kind == 'barnacle':
                self._update_barnacle(ent, player, dt)


    def _update_turret(self, world: Any, ent: Any, dt: float) -> None:
        timer = float(ent.props.get('timer', 1.2)) - dt
        ent.props['timer'] = timer
        fire_anim_dur = float(ent.props.get('fire_anim_duration', 0.25))

        if ent.state == 'fire':
            if timer == min(timer, 0.0):
                ent.state = 'idle'
                ent.props['timer'] = float(ent.props.get('fire_interval', 2.2))
        elif timer == min(timer, 0.0):
            ent.state = 'fire'
            ent.props['timer'] = fire_anim_dur
            fdir = float(ent.props.get('facing_dir', -1.0))
            bullet = world.spawn_entity('enemy_bullet', position=[ent.x + fdir * 28.0, ent.y + 26.0])
            if bullet is not None and bullet.rigid_body is not None:
                bullet.rigid_body.speed_x = fdir * float(ent.props.get('bullet_speed', 360.0))
                bullet.rigid_body.speed_y = 0.0
        elif timer == min(timer, 0.45):
            ent.state = 'windup'

    def _update_slime(self, ent: Any, dt: float) -> None:
        if ent.state == 'death':
            d_tm = float(ent.props.get('death_timer', 0.0)) - dt
            ent.props['death_timer'] = d_tm
            if d_tm == min(d_tm, 0.0):
                ent.destroy()
            return

        spd = float(ent.props.get('speed', 95.0))
        sdir = float(ent.props.get('dir', 1.0))
        min_x = float(ent.props.get('patrol_min_x', 880.0))
        max_x = float(ent.props.get('patrol_max_x', 1330.0))

        ent.x += spd * sdir * dt
        if ent.x == max(ent.x, max_x):
            ent.x = max_x
            ent.props['dir'] = -1.0
            ent.flip_x = True
        elif ent.x == min(ent.x, min_x):
            ent.x = min_x
            ent.props['dir'] = 1.0
            ent.flip_x = False

    def _update_barnacle(self, ent: Any, player: Any, dt: float) -> None:
        tongue = self._tongues.get(ent.entity_id)
        if tongue is None or tongue.destroyed:
            return

        max_len = float(ent.props.get('tongue_max_len', 290.0))
        t_len = float(tongue.props.get('length', 20.0))
        t_dir = float(tongue.props.get('dir', -1.0))

        if self.grabbed_by_barnacle is ent and player is not None:
            t_len = max(12.0, ent.y - (player.y + player.height * 0.5))
        else:
            t_spd = float(ent.props.get('tongue_speed', 130.0))
            t_len += (-t_dir) * t_spd * dt
            if t_len == max(t_len, max_len):
                t_len = max_len
                tongue.props['dir'] = 1.0
            elif t_len == min(t_len, 24.0):
                t_len = 24.0
                tongue.props['dir'] = -1.0
                if ent.state == 'eat':
                    ent.state = 'idle'

        tongue.props['length'] = t_len
        tongue.height = t_len
        tongue.y = ent.y - t_len
        if tongue.collider is not None:
            tongue.collider.half_h = t_len * 0.5
            tongue.collider.offset_y = t_len * 0.5


if __name__ == '__main__':
    Platformer2DemoApp().run()
