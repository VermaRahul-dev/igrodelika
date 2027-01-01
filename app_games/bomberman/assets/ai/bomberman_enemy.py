from __future__ import annotations

import random
from typing import Any

from app_games.bomberman.model.bomberman_world import EnemyStepCommand

DIRS: tuple[tuple[int, int], ...] = ((-1, 0), (1, 0), (0, -1), (0, 1))

def think(self: Any, ctx: Any) -> None:
    """Autonomous Bomberman patrol enemy AI executed every simulation tick."""
    world = ctx.world
    if world is None or world.core.game_over or world.core.won:
        return

    uid = int(self.props.get('enemy_uid', 0))
    if uid <= 0:
        return

    move_timer = float(self.props.get('move_timer', 0.42)) - ctx.dt
    if move_timer > 0.0:
        self.props['move_timer'] = move_timer
        return

    self.props['move_timer'] = move_timer + 0.42

    dr = int(self.props.get('dr', 0))
    dc = int(self.props.get('dc', 0))

    if (dr != 0 or dc != 0) and world.can_enemy_step(uid, dr, dc):
        ctx.emit(EnemyStepCommand(uid=uid, dr=dr, dc=dc))
        return

    choices = [d for d in DIRS if world.can_enemy_step(uid, d[0], d[1])]
    if choices:
        ndr, ndc = random.choice(choices)
        self.props['dr'] = ndr
        self.props['dc'] = ndc
        ctx.emit(EnemyStepCommand(uid=uid, dr=ndr, dc=ndc))
