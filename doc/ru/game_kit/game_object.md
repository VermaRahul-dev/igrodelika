# Руководство по игровому объекту (`GameObject`) и компонентам

`GameObject` (`game_kit.go`) — единая компонентная сущность для всех типов миров (2D, 2.5D, тайловых и 3D). Вместо наследования специализированных подклассов любой объект собирается композицией из типизированных компонентов через декларативный `GameObjectBuilder` или напрямую в коде.

---

## 1. Архитектура и состав компонентов

Каждый `GameObject` содержит только те компоненты, которые нужны его роли (неиспользуемые остаются `None`):

| Компонент | Поле в `GameObject` | Назначение |
| :--- | :--- | :--- |
| **`ObjectInfo`** | `obj.info` | Уникальный `entity_id`, имя (`name`), класс (`kind`), тип (`entity_type`), команда (`team`, `team_id`), теги (`tags`), слой (`z_layer`), выделяемость. |
| **`Transform`** | `obj.transform`<br>`obj.transform_start` | Координаты (`x, y, z`), поворот (`rx, ry, rz`), масштаб (`sx, sy, sz`) и стартовая точка для `reset_transform()`. |
| **`PhysicsBody`** | `obj.physics` | Кинематика (`RigidBody`), активный коллайдер (`Collider2D` / `Collider3D`) и карта коллайдеров по состояниям (`colliders_by_state`). |
| **`Appearance2D`** | `obj.visual2d` | 2D-спрайты, покадровые/UV-анимации по состояниям (`visuals`), оверлеи, слоты (`VisualSlots`), габариты (`width`, `height`, `anchor`). |
| **`Appearance3D`** | `obj.visual3d` | 3D-модель (`Model`), скелетный аниматор (`ModelAnimator`), GPU-скиннинг, флаги теней и дополнительные 3D-слои. |
| **`AudioEmitter`** | `obj.audio` | Звуки спавна/уничтожения (`on_spawn`, `on_destroy`), зацикленные звуки состояний и 3D-затухание по расстоянию от камеры. |
| **`GridBody`** | `obj.grid` | Привязка к тайловой сетке (`row`, `col`, `cell`, `tile_size`, `footprint`), блокировка клеток, толкание (Sokoban) и 2.5D прыжки (`jump_z`). |
| **`Navigator`** | `obj.navigator` | Движение по путевым точкам (`PathFollower`) и поиск пути A* по сетке (`GridNavigator`). |
| **`FacingController`** | `obj.facing` | Автоматический поворот (`rotate`), отзеркаливание (`flip_x`) или выбор 8-направленных клипов (`directional_clips`). |
| **`Camera2D \| Camera3D`** | `obj.camera` | Привязанная камера слежения (от первого/третьего лица или 2D-камера). |
| **`AIComponent`** | `obj.ai` | Подключённый шаблон поведения (`.ai` / `.bt` / `.py`) и личный контекст принятия решений юнита. |
| **`TriggerZone`** | `obj.trigger` | Пространственная зона эффектов (туман мага, яд, ускорение, триггер квеста) с фильтрацией по командам и тегам. |
| **`TrackedProps`** | `obj.props` | Реактивный словарь произвольных игровых параметров (`hp`, `ammo`, `cooldown`), автоматически выставляющий `DIRTY_VISUAL` при изменении. |

---

## 2. Пресеты типов сущностей (`entity_type`)

Поле `info.entity_type` задаёт поведение по умолчанию при создании объекта:

| `entity_type` | Выделяемый (`selectable`) | Групповое выделение | Слой (`z_layer`) | Автоудаление (`auto_remove`) | Блокирует клетку (`blocks_cell`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `'unit'` | Да | Да | `20` | Нет | Нет |
| `'building'` | Да | Нет | `10` | Нет | Да |
| `'resource'` | Да | Нет | `10` | Нет | Да |
| `'item'` | Да | Нет | `15` | Нет | Нет |
| `'decoration'` | Нет | Нет | `5` | Нет | Да |
| `'effect'` | Нет | Нет | `30` | **Да** | Нет |
| `'projectile'` | Нет | Нет | `25` | Нет | Нет |
| `'trigger'` | Нет | Нет | `1` | Нет | Нет |

---

## 3. Декларативное создание через `GameObjectBuilder`

`GameObjectBuilder.build(spec)` автоматически определяет нужные компоненты из словаря или манифеста (`.world`, `.object`, `.json`).

### А. Тайловый юнит (пример: танк)

    from game_kit.go.builder import GameObjectBuilder

    tank = GameObjectBuilder.build({
        'id': 'enemy_1',
        'entity_type': 'unit',
        'team': 'enemy',
        'row': 2,
        'col': 5,
        'speed': 3.5,
        'facing_mode': 'rotate',
        'collider': {'shape': 'rect', 'size': [0.8, 0.8]},
        'visuals': {'idle': 'tank_idle', 'move': 'tank_move'},
        'audio': {
            'on_spawn': 'engine_start',
            'on_destroy': 'explosion_big',
            'states': {
                'move': {'sound': 'engine_drive', 'loop': True, 'volume': 0.7},
            },
        },
        'props': {'hp': 100, 'max_hp': 100, 'fire_cooldown': 1.2},
    })

### Б. 2D-персонаж с коллайдером по альфа-маске и сменой хитбоксов по анимации

    hero_2d = GameObjectBuilder.build({
        'id': 'player_2d',
        'entity_type': 'unit',
        'team': 'player',
        'position': [120.0, 240.0],
        'size':,
        'anchor': 'bottom_center',
        'facing_mode': 'flip_x',
        'visuals': {
            'idle': 'hero_idle',
            'attack': 'hero_slash',
            'crouch': 'hero_crouch',
        },
        # Автоматический выпуклый полигон из альфа-канала для каждого состояния
        'collider': {'shape': 'alpha_polygon', 'alpha_threshold': 0.2, 'max_vertices': 12},
        # Или явное переопределение хитбокса для конкретного состояния:
        'colliders_by_state': {
            'crouch': {'shape': 'rect', 'size':, 'offset': [0, 16]},
        },
    })

### В. 3D-персонаж со скелетной анимацией, составным коллайдером и камерой

    hero_3d = GameObjectBuilder.build({
        'id': 'player_3d',
        'entity_type': 'unit',
        'model': 'mych',
        'fit_height': 1.7,
        'gpu_skinning': True,
        'position': [0.0, 0.05, 8.0],
        'angle': 180.0,
        'rigid_body': {'mass': 80.0, 'drag': 3.0},
        'collider': {
            'shape': 'complex',
            'parts': [
                {'shape': 'aabb', 'size': [0.45, 0.75, 0.40], 'offset': [0.0, 0.375, 0.0]},
                {'shape': 'sphere', 'radius': 0.18, 'offset': [0.0, 1.55, 0.0]},
            ],
        },
        'camera': {'mode': 'first_person', 'eye_height_ratio': 0.93},
    })

### Г. Временная триггер-зона (например, облако тумана от мага)

    fog_zone = GameObjectBuilder.build({
        'entity_type': 'trigger',
        'position': [10.0, 0.0, 4.0],
        'lifetime': 15.0,  # автоматически удалится через 15 секунд
        'visual3d': {'model': 'fog_dome'},
        'trigger': {
            'radius': 4.5,
            'affect_teams': ['enemy'],
            'modifiers': {'vision_multiplier': 0.2, 'speed_multiplier': 0.85},
        },
    })

---

## 4. Работа с объектом в коде игры

### Смена состояния (`set_state`)
Вызов `obj.set_state('attack', world)` одновременно:
1. Переключает клип/спрайт в `visual2d` и `visual3d`.
2. Подменяет активный коллайдер в `physics` (если настроен `colliders_by_state`).
3. Останавливает прошлый зацикленный звук и запускает звук нового состояния в `audio`.

### Реактивные свойства (`obj.props`)
Любые кастомные параметры из секции `props:` манифеста доступны как обычный словарь `TrackedProps`. При записи (`obj.props['hp'] -= 20`) объект автоматически помечается флагом `DIRTY_VISUAL`, чтобы UI и рендерер обновили отображение.

### Жизненный цикл и Dirty-флаги
- `obj.update(dt, world)` — обновляет таймер жизни, ИИ, навигатор, сетку, физику, модификаторы, поворот, анимации и затухание звука.
- `obj.destroy(world)` — помечает объект уничтоженным, останавливает зацикленные звуки, проигрывает `audio.on_destroy` и вызывает `on_detach` у компонентов.
- `obj.consume_dirty(mask)` — считывает и сбрасывает накопленные флаги изменений (`DIRTY_POS`, `DIRTY_TRANSFORM`, `DIRTY_ANIM`, `DIRTY_VISUAL`).

---

## 5. Регистрация пользовательских фабрик

Для нестандартных сущностей можно зарегистрировать свой конструктор в `GameObjectBuilder`:

    def build_custom_portal(spec: dict) -> GameObject:
        obj = GameObjectBuilder.build({**spec, 'entity_type': 'trigger'})
        obj.props['active'] = True
        return obj

    GameObjectBuilder.register('portal', build_custom_portal)
