# Руководство по работе с единым игровым миром (`World` + `WorldBuilder` + `GameObject`)

## 1. Общая архитектура и конвейер тика (`World.update`)

Единый класс `World` (`game_kit/world/world.py`) заменяет старые доменные миры (`World2D`, `World3D`, `TileWorld`). Режим работы задаётся при инициализации через `mode` (`'3d'`, `'tile'`, `'platformer'`, `'topdown'`, `'beatemup'`, `'shooter'`, `'fighter'`).

### Порядок выполнения в `world.update(dt)`
При каждом кадре базовый метод `World.update(dt)` выполняет строго фиксированный пайплайн (учитывая `paused` и `time_scale`):

1. **Обработка команд (`_commands`)**: извлекает накопленные команды (от игрока и AI с прошлого тика) и передаёт каждую в `self.handle_command(cmd)`.
2. **Спавнеры и среда**: обновляет генераторы волн (`self.spawners.update`), погоду/время суток (`self.environment.update`) и прикладывает глобальные силы (`gravity`, `wind`).
3. **Пространственные триггеры**: проверяет зоны эффектов (`self.triggers.update`).
4. **Иерархия AI**:
   * Запускает индивидуальные AI-скрипты `think(self, ctx)` через `self.ai.update`.
   * Собирает командные приказы (`self.teams.collect_commands`) и добавляет их в очередь `_commands` на следующий тик.
5. **Игровая логика и обновление сущностей**:
   * Вызывает пользовательский хук `self.update_world(scaled_dt)`.
   * **Автоматически** вызывает `entity.update(scaled_dt, self)` для всех живых сущностей (обновляет анимации, `auto_remove`-эффекты, `GridBody`, физику).
   * *Важно:* в переопределённом `update_world(dt)` вызывать `super().update_world(dt)` **не нужно** (в базовом классе это пустой хук).
6. **Коллизии, опасности и туман войны**: синхронизирует пространственный индекс (`entities.sync_spatial_index()`), разрешает столкновения (`collision.resolve()`), обновляет `hazards` и `fog`.
7. **Очистка и события**: удаляет объекты с флагом `destroyed=True` (`prune_destroyed()`), рассылает события подписчикам (`flush_events()` -> `world.on(...)`) и обновляет `active_camera`.

---

## 2. Жизненный цикл мира: сборка, спавн и рестарт

### Сборка из `.world`-манифеста (`WorldBuilder.build`)
```python
from asset_kit import get_assets
from game_kit.world.world_builder import WorldBuilder

mgr = get_assets()
bundle = mgr.load_bundle('tanks')
lvl_spec = bundle['worlds']['level_1']

world = MyGameWorld()
WorldBuilder.build(world, lvl_spec, keep_progress=False)
```

**Что происходит внутри `WorldBuilder.build(world, manifest, **overrides)`:**
1. Вызывается `world.clear()` (полный сброс карт, сущностей, очередей и времени).
2. Регистрируются шаблоны сущностей из `object_types` (плюс доступен фолбэк в глобальный кэш `AssetManager.cache('object_types')`).
3. Настраивается `world.environment` (`mode`, `gravity`, `wind`, `ground_y`, `floor_bounds`, `lane_tolerance`, `weather`, `time_of_day`).
4. Создаются спавнеры из секции `spawners:` (или из пары `enemy_spawns` + `total_enemies`).
5. Строится окружение:
   * Если `mode != '3d'` и есть `maps`/`layers`/`rows`/`cols` — создаётся `TileMap`.
   * Если `mode != '3d'` — добавляются `parallax`-слои, статические `colliders`/`walls` и `PointLight2D`.
   * Если `mode == '3d'` — строится `SkyCycle` + `sky_dome`, `PointLight3D`, 3D-коллайдеры и процедурная геометрия.
6. Спавнятся начальные сущности из `spawn:` (или вызывается `world.spawn_default()`, если `spawn` не задан), после чего вызывается хук `world.on_spawned()`.
7. В `post_build` настраивается `world.active_camera`.

### Перезапуск уровня без пересоздания карт (`reset_layers_and_entities`)
Для быстрого рестарта матча (например, по кнопке «Заново») используйте:
```python
WorldBuilder.reset_layers_and_entities(
    self,
    self.metadata,
    clear_layers=('board', 'canopy'),
)
```
Метод очищает сущности (`world.clear(maps=False, entities=True)`), восстанавливает исходные сетки тайлов из `self.metadata['layers']` для указанных слоёв, пересоздаёт спавнеры и заново спавнит стартовые объекты с вызовом `on_spawned()`.

---

## 3. Особенности сборки сущностей (`GameObject` и `GameObjectBuilder`)

Все сущности являются экземплярами `GameObject` и собираются из компонентов на основе словаря конфигурации (из `object_types` + переопределений при спавне).

### Когда включается сеточный компонент (`obj.grid: GridBody`)
`GameObjectBuilder` создаёт компонент `GridBody` (`obj.grid`) **только если** в итоговом конфиге сущности присутствует хотя бы один из ключей:
* `row`, `col`, `tile_size`, `footprint`, `blocks_cell`, `pushable`.

**Практическое правило:**
* Если объект в `tile`-мире спавнится динамически через `world.spawn_entity('ball', id='ball_1')` без передачи `row`/`col` в момент вызова (или координаты задаются позже в `_sync_all_entities`), **обязательно указывайте `footprint: [1, 1]`** (или `[1, 3]` для широкой ракетки) в `object_types` в `.world`-манифесте. Без этого `obj.grid` будет равен `None`.
* Если `row` или `col` переданы в `spawn_entity(..., row=5, col=3)`, `WorldBuilder` автоматически подставит `tile_size` из `world.active_map` и создаст `obj.grid`.

### Визуал и масштаб (`obj.visual2d` и `obj.transform`)
* `obj.visual2d` (`Appearance2D`) создаётся только при наличии хотя бы одного из ключей: `visuals`, `assets`, `current_visual`, `width`, `size`. Если их нет — `obj.visual2d` будет `None`, и менять `tint_color` будет негде.
* Для одноразовых эффектов (взрывов) используйте связку `initial_state: boom` + `auto_remove: true` + `audio: { on_spawn: explosion }`. Движок сам проиграет звук при спавне и удалит сущность по завершении анимации.
* Переопределения при спавне (`world.spawn_entity('ball', id='b1', tint_color=(1, 1, 1, 1), scale=0.8)`) передаются напрямую в `GameObjectBuilder.build`.

---

## 4. Шаблон реализации игрового мира (Headless MVVM)

Игровой мир не должен зависеть от виджетов UI. Взаимодействие с `ViewModel` строится строго через команды (`WorldCommand`) и события (`WorldEvent`).

### Пример структуры класса мира
```python
from dataclasses import dataclass
from game_kit.go.game_object import GameObject
from game_kit.world.protocols import WorldCommand, WorldEvent
from game_kit.world.world import World
from game_kit.world.world_builder import WorldBuilder


@dataclass(frozen=True, slots=True)
class PlayerActionCommand(WorldCommand):
    direction: str = 'up'


@dataclass(frozen=True, slots=True)
class ScoreChangedEvent(WorldEvent):
    score: int = 0


class MyGameWorld(World):
    def __init__(self) -> None:
        super().__init__(mode='tile', team_count=2, selection_enabled=False)
        self.score: int = 0
        self.player: GameObject | None = None

    def on_spawned(self) -> None:
        """Вызывается после WorldBuilder.build и reset_layers_and_entities."""
        self.score = 0
        self.player = self.entities.get('player')
        self.emit_event(ScoreChangedEvent(score=self.score))

    def handle_command(self, command: WorldCommand) -> None:
        """Обработка команд от ViewModel и AI."""
        if isinstance(command, PlayerActionCommand) and self.player is not None:
            # Изменение состояния объекта через компоненты
            if self.player.grid is not None:
                self.player.props['direction'] = command.direction

    def update_world(self, dt: float) -> None:
        """Правила игры, проверка победы/поражения, подсчёт очков."""
        # Логика одного тика...
        pass
```

### Подписка на события во `ViewModel`
```python
self.world = MyGameWorld()
self.world.on(ScoreChangedEvent, self._on_score_changed)

# Отправка команды из UI / контроллера:
self.world.send_command(PlayerActionCommand(direction='left'))
```

---

## 5. AI-скрипты и декларативные ассеты

* Поведение ботов выносится в отдельный `.py`-файл в ассетах и привязывается в `.world` через ключ `ai: <script_name>`.
* Контракт точки входа: `def think(self: GameObject, ctx: Any) -> None:`.
* Состояние каждого бота (таймеры перезарядки, выбранное направление, текущая цель) должно храниться в `self.props` (`TrackedProps`), а не в глобальных переменных модуля.
* Для принятия решений скрипт использует `ctx.world`, `ctx.dt`, сенсоры (`ctx.nearest_enemy`) и отправляет действия через `ctx.emit(SomeWorldCommand(...))`.
* Звуки и AI-скрипты предзагружаются в `App._preload_assets()` с `CacheScope.SHARED`:
  ```python
  mgr.load_sound_pool('explosion', channels=4, scope=CacheScope.SHARED)
  mgr.load_ai('tank_enemy', scope=CacheScope.SHARED)
  ```
