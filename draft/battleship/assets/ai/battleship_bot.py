from __future__ import annotations

import random
from typing import Any

from model.battleship_core import FLEET_SIZES
from model.battleship_world import BotPlaceFleetCommand, BotShootCommand


def build_fleet_layout(size: int = 10) -> list[tuple[int, int, int, bool]]:
    """Генерирует валидную расстановку кораблей противника: [(r0, c0, length, horizontal), ...]."""
    while True:
        occupied: set[tuple[int, int]] = set()
        placements: list[tuple[int, int, int, bool]] = []
        ok_all = True

        for length in FLEET_SIZES:
            placed = False
            for _ in range(500):
                horizontal = random.choice((True, False))
                max_r = size - (1 if horizontal else length)
                max_c = size - (length if horizontal else 1)
                r0 = random.randint(0, max_r)
                c0 = random.randint(0, max_c)

                cells = [
                    (r0 + (0 if horizontal else i), c0 + (i if horizontal else 0))
                    for i in range(length)
                ]
                if any(
                    (r + dr, c + dc) in occupied
                    for r, c in cells
                    for dr in (-1, 0, 1)
                    for dc in (-1, 0, 1)
                ):
                    continue

                occupied.update(cells)
                placements.append((r0, c0, length, horizontal))
                placed = True
                break

            if not placed:
                ok_all = False
                break

        if ok_all:
            return placements


def _compute_next_targets(
    hits: list[tuple[int, int]],
    shots: set[tuple[int, int]],
    size: int,
) -> list[tuple[int, int]]:
    """Вычисляет приоритетные цели добивания: крест для 1 попадания и строго по оси для 2+."""
    candidates: list[tuple[int, int]] = []
    if len(hits) == 1:
        r, c = hits[0]
        candidates = [(r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)]
        random.shuffle(candidates)
    elif len(hits) >= 2:
        rows = [r for r, _ in hits]
        cols = [c for _, c in hits]
        if len(set(rows)) == 1:
            r = rows[0]
            candidates = [(r, min(cols) - 1), (r, max(cols) + 1)]
        else:
            c = cols[0]
            candidates = [(min(rows) - 1, c), (max(rows) + 1, c)]
        random.shuffle(candidates)

    return [
        (nr, nc)
        for nr, nc in candidates
        if 0 <= nr < size and 0 <= nc < size and (nr, nc) not in shots
    ]


def think(self: Any, ctx: Any) -> None:
    """Автономный AI противника: расставляет флот и ведёт стрельбу с добиванием по оси."""
    world = ctx.world
    if world is None or not getattr(world, 'is_enemy', False):
        return

    core = world.core
    if core.phase == 'over':
        self.props.pop('targets', None)
        self.props.pop('current_hits', None)
        self.props.pop('think_timer', None)
        return

    # 1. Фаза расстановки: если флот противника ещё не выставлен — расставляем
    if core.phase == 'setup' and len(core.enemy_board.ships) == 0:
        self.props['targets'] = []
        self.props['current_hits'] = []
        self.props['think_timer'] = 0.45
        layout = build_fleet_layout(core.size)
        ctx.emit(BotPlaceFleetCommand(placements=tuple(layout)))
        return

    # 2. Фаза боя: ждём своего хода
    if core.phase != 'battle' or core.player_turn:
        self.props['think_timer'] = 0.45
        return

    dt_c = min(float(ctx.dt), 0.05)
    timer = float(self.props.get('think_timer', 0.45)) - dt_c
    if timer > 0.0:
        self.props['think_timer'] = timer
        return

    self.props['think_timer'] = 0.45

    shots = core.player_board.shots
    current_hits: list[tuple[int, int]] = list(self.props.get('current_hits', []))
    targets: list[tuple[int, int]] = [
        p for p in self.props.get('targets', []) if p not in shots
    ]

    if targets:
        r, c = targets.pop(0)
    else:
        free = [
            (rr, cc)
            for rr in range(core.size)
            for cc in range(core.size)
            if (rr, cc) not in shots
        ]
        if not free:
            return
        r, c = random.choice(free)

    # Обновляем состояние добивания по результату выстрела в (r, c)
    ship = core.player_board.cell_to_ship.get((r, c))
    if ship is not None:
        if len(ship.hits) + 1 >= ship.length:
            current_hits.clear()
            targets.clear()
        else:
            current_hits.append((r, c))
            next_shots = shots | {(r, c)}
            targets = _compute_next_targets(current_hits, next_shots, core.size)

    self.props['current_hits'] = current_hits
    self.props['targets'] = targets
    ctx.emit(BotShootCommand(row=r, col=c))
