# Руководство по добавлению новых манифестов в `asset_kit`

Архитектура `asset_kit` позволяет добавлять новые типы манифестов (диалоги, квесты, таблицы лута, пользовательские форматы уровней и т. д.) без изменения ядра `IOBackend` (`io_kit`) и парсера `TextDic`. Любой новый формат автоматически получает поддержку `.json`, отступного `TextDic`, локализации (`lang`), пользовательских модов и кэширования по `CacheScope`.

---

## Выбор сценария интеграции

Перед добавлением определите, к какому типу относится новый манифест:

| Сценарий | Описание | Примеры | Что требуется реализовать |
| :--- | :--- | :--- | :--- |
| **А. Простой объект (Codec)** | Самостоятельная структура данных без подгрузки текстур, шейдеров или звуков. | `LootTable`, `DialogTree`, `Theme`, `Style` | Шаги **1 → 2 → 3** (`IOBackend.register_codec`) |
| **Б. Составной бандл (Handler)** | Ссылается на другие ассеты (текстуры, модели, звуки) и должен компилироваться/выгружаться вместе с уровнем. | `QuestBundle`, `Cutscene`, `World`, `Tileset` | Шаги **1 → 4** (`BundleSectionHandler` + `BundleLoader`) |

---

## Шаг 1. Регистрация категории (`kind`) в `PathResolver` и `BundleLoader`

1. Добавьте новую категорию и список поддерживаемых расширений (в порядке приоритета) в `EXTS_BY_KIND` внутри `io_kit/path_resolver.py`:

    EXTS_BY_KIND: dict[str, tuple[str, ...]] = {
        ...,
        'dialogs': ('.dialog', '.json', '.txt'),
        'quests': ('.quest', '.json', '.txt'),
    }

2. Если манифест будет загружаться через `assets.load_bundle('quest_01')` без указания расширения, добавьте категорию в `DEFAULT_MANIFEST_KINDS` и (при необходимости) суффикс в `DEFAULT_SUFFIX_BY_KIND` внутри `asset_kit/bundles/loader.py`:

    DEFAULT_MANIFEST_KINDS: tuple[str, ...] = (
        ...,
        'quests',
    )

    DEFAULT_SUFFIX_BY_KIND: dict[str, str] = {
        ...,
        'quests': '.quest',
    }

* Если манифест зависит от разрешения или плотности пикселей экрана, добавьте его также в `SCREEN_QUALIFIED_KINDS` в `io_kit/path_resolver.py`.
* После этого резолвер начнёт автоматически искать файлы в `assets/<kind>/` (включая подпапки локализации вроде `assets/quests/ru/`) и в пользовательских директориях рядом с `.exe`.

---

## Сценарий А: Простой объект через `IOBackend.register_codec`

### Шаг 2. Создание доменной модели (`from_dict` / `to_dict`)

Создайте dataclass-модель в вашем доменном модуле, реализующую сериализацию из обычного `dict` и обратно:

    from dataclasses import dataclass, field
    from typing import Any

    @dataclass
    class DialogLine:
        speaker: str
        text: str

    @dataclass
    class DialogTree:
        id: str
        lines: list[DialogLine] = field(default_factory=list)

        @classmethod
        def from_dict(cls, data: dict[str, Any]) -> 'DialogTree':
            lines = [
                DialogLine(speaker=str(item['speaker']), text=str(item['text']))
                for item in data.get('lines',)
            ]
            return cls(id=str(data.get('id', 'default')), lines=lines)

        def to_dict(self) -> dict[str, Any]:
            return {
                'id': self.id,
                'lines': [vars(line) for line in self.lines],
            }

### Шаг 3. Регистрация кодека в `bootstrap.py`

В точке сборки приложения (`bootstrap_assets`) свяжите `kind` с методами модели через `register_codec`:

    assets.io.register_codec('dialogs', DialogTree.from_dict, DialogTree.to_dict)

После регистрации `IOBackend` и `AssetManager` прозрачно читают и сохраняют манифест как в `.json`, так и в отступном `TextDic` (например, `assets/dialogs/intro.dialog`):

    # Загрузка с автоматическим кэшированием в AssetCache
    dialog: DialogTree = assets.load_data('dialogs', 'intro', scope=CacheScope.LOCAL)

    # Или прямая загрузка без кэша через IOBackend
    raw_dialog: DialogTree = assets.io.load('intro', kind='dialogs')

    # Сохранение в пользовательскую директорию рядом с .exe
    assets.save_data(dialog, 'custom_intro', kind='dialogs', fmt='dialog')

---

## Сценарий Б: Составной манифест через `BundleSectionHandler`

### Шаг 4. Создание и регистрация хендлера секции

Для манифестов, которые подтягивают текстуры, модели, шейдеры или раскладываются в `AssetCache` по `CacheScope` (и автоматически очищаются в `assets.unload_level()`), создайте обработчик, реализующий протокол `BundleSectionHandler`:

    from typing import Any
    from asset_kit.bundles.context import BundleContext

    class QuestSectionHandler:
        """Обработчик секций `quest` и `quests` в манифестах бандлов."""

        kind: str = 'quests'
        priority: int = 90  # выполняется после текстур (10), шейдеров (15), моделей (40) и анимаций (50)

        def can_handle(self, section_key: str) -> bool:
            return section_key in ('quest', 'quests')

        def normalize_root(self, raw: dict[str, Any]) -> dict[str, Any]:
            """Позволяет писать плоские .quest-файлы без корневой обёртки `quest:`."""
            if 'quest' in raw or 'quests' in raw:
                return raw
            if 'objectives' in raw or 'reward' in raw:
                return {'quest': dict(raw)}
            return raw

        def handle(self, section_key: str, value: Any, ctx: BundleContext) -> dict[str, Any]:
            if not isinstance(value, dict):
                return {}

            items = {ctx.default_name: value} if section_key == 'quest' else value
            out: dict[str, Any] = {}

            for quest_id, cfg in items.items():
                if not isinstance(cfg, dict):
                    continue
                qid = str(quest_id).strip()
                spec = dict(cfg)
                spec['id'] = qid

                # Разрешение текстуры иконки из бандла или кэша
                icon_name = spec.get('icon')
                if isinstance(icon_name, str) and ctx.resolve_texture is not None:
                    spec['icon_texture'] = ctx.resolve_texture(icon_name)

                # При необходимости можно подгружать медиа через ctx.media или данные через ctx.io
                out[qid] = spec

            return out

Зарегистрируйте хендлер в `bootstrap_assets()` (или в `BundleLoader.__init__`):

    assets.bundles.register_handler(QuestSectionHandler())

После этого квесты автоматически работают через стандартный конвейер бандлов (`BundleLoader.load_and_commit`):

    # Загрузит assets/quests/chapter_1.quest и закэширует в AssetCache['quests'] с scope=LOCAL
    assets.load_bundle('chapter_1', scope=CacheScope.LOCAL)

    # Получение распарсенного квеста из кэша
    entry = assets.cache.get('quests', 'chapter_1')
    quest_data = entry.value if entry is not None else None

    # При выгрузке уровня запись из 'quests' удалится автоматически
    assets.unload_level()

---

## Важные нюансы

1. **Разделение `ctx.io` и `ctx.media` в хендлерах:** внутри `BundleSectionHandler` для чтения словарей/текста используйте `ctx.io.load(..., as_type=dict)`, а для загрузки текстур, шейдеров, 3D-моделей и скелетных анимаций — `ctx.media.load_texture(...)`, `ctx.media.load_shader(...)`, `ctx.media.load_model(...)`.
2. **Единые правила `TextDic`:** для всех не-`.json` расширений (`.quest`, `.dialog`, `.world`, `.tileset`, `.menu`) автоматически работают отступная вложенность, списки через запятую и кортежи метрик (`16dp`, `50%`).
3. **Единый источник правды для имён:** в одиночных файлах (`chapter_1.quest`) ключом объекта становится `ctx.default_name` (имя файла без расширения), а во множественных секциях (`quests:`) — ключ подсекции. Дублировать поле `id` внутри файла не нужно.
4. **Пользовательские уровни и моды:** любой манифест, зарегистрированный по этой схеме, автоматически подхватывается из папки `assets/<kind>/` рядом с `.exe` в собранном билде.
