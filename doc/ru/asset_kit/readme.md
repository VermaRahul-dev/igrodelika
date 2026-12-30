# `asset_kit` — Подсистема управления игровыми и UI-ресурсами

`asset_kit` — платформонезависимый слой управления ресурсами, локализацией, экранными метриками и процедурными ассетами. Все ресурсы приложения проходят через единый централизованный кэш (`AssetCache`), разделённый на два времени жизни:
- **`CacheScope.LOCAL`** — ассеты текущего уровня/сцены (очищаются при вызове `assets.unload_level()`).
- **`CacheScope.SHARED`** — общие ресурсы интерфейса, шрифты, иконки и шейдеры (живут всё время работы приложения).

---

## Навигация по документации

* **[Слой ввода-вывода (`IOBackend` и `MediaAssetIO`)](docs/io_and_media.md)** — прямое (`Path`) и управляемое (`str`) чтение/сохранение текстур, звуков, словарей и кодеков.
* **[Процедурные генераторы (`GeneratorSpec`)](docs/procedural_generators.md)** — как регистрировать генераторы из `graphic_kit` и создавать процедурные текстуры и 3D-модели с кэшированием.
* **[Загрузчик бандлов и манифестов (`BundleLoader`)](docs/bundles_and_manifests.md)** — синтаксис `.atlas`, `.model`, `.shader`, `.tileset`, `.world`, `SectionHandlers` и защита от коллизий.
* **[Добавление новых форматов манифестов](docs/extending_manifests.md)** — пошаговое руководство по расширению через `register_codec` и `BundleSectionHandler`.
* **[Система 2D-анимаций (`visual_compiler.py`)](docs/animations_pipeline.md)** — покадровые и UV-анимации, секция `animations:` и inline-анимации в тайлсетах.
* **[Структура ассетов и локализация (`PathResolver`)](docs/path_resolver.md)** — иерархия папок, RU/EN локализация, DPI-квалификаторы, моды (`prepend_paths`) и PyInstaller.
* **[Экранные метрики (`ScreenMetrics`)](docs/screen_metrics.md)** — единицы `dp`, `sp`, `pt`, `%` и автоопределение профиля экрана.
* **[Текстовый формат `TextDic`](docs/text_dic_format.md)** — отступной синтаксис конфигурации с round-trip сериализацией.

---

## 1. Архитектура: тонкий фасад + доменные сторы

`AssetManager` выступает единой точкой входа и координатором поверх специализированных подсистем (сторов), разделяющих общий `AssetCache`:

| Компонент | Доступ через `assets` | Зона ответственности |
| :--- | :--- | :--- |
| **`IOBackend`** (`io_kit`) | `assets.io` | Чтение/запись файлов, резолв путей, кодеки словарей (`register_codec`). |
| **`MediaAssetIO`** | `assets.media` | Низкоуровневое чтение медиа-ресурсов (текстуры, звуки, глифы, 3D-модели, шейдеры) без кэша. |
| **`TextureStore`** | `assets.textures` | 2D-текстуры, субрегионы атласов, MDI-иконки, 2D-анимации, процедурные текстуры. |
| **`AudioStore`** | `assets.audio` | Звуковые эффекты (`sfx`), стриминг музыки (`music`), многоканальные пулы (`SoundPool`). |
| **`Scene3DStore`** | `assets.scene3d` | 3D-модели, LOD-ы, скелетные анимации (`animations3d`), 2D/3D шейдеры, процедурные 3D-модели. |
| **`UIStyleStore`** | `assets.ui` | Темы, правила стилей, меню, шрифты (`CacheScope.SHARED`). |
| **`WorldAssetStore`** | `assets.worlds` | Тайлсеты, тайлмапы, декларативные префабы (`object_types`), бандлы игровых миров. |
| **`BundleLoader`** | `assets.bundles` | Парсинг декларативных манифестов и атомарная запись в `AssetCache`. |
| **`LocalizationStore`** | `assets.l10n` | Переводы (`tr`), плюрализация CLDR (`trn`), наблюдатели смены языка. |

---

## 2. Быстрый старт

```python
from bootstrap import get_assets
from asset_kit.asset_cache import CacheScope

assets = get_assets()

# Текстуры, регионы атласов и MDI-иконки
tex = assets.load_texture('player_idle')
sub = assets.resolve_texture('spritesheet', region=(0, 0, 32, 32))
icon = assets.resolve_visual('mdi:home', preferred_size=48, fallback='mdi:help')

# Звуки и пулы
sfx = assets.load_sound('explosion')
pool = assets.load_sound_pool('laser', channels=4, volume=0.8)
music = assets.load_music('main_theme')

# 3D-модели и шейдеры
ship = assets.load_model('spaceship', load_lods=True)
shader_3d = assets.load_shader3d('water')   # при отсутствии water.vert подставит lit.vert
shader_2d = assets.load_shader2d('glow')    # при отсутствии glow.vert подставит default_2d.vert

# Локализация
title = assets.tr('menu.play', default='Play')
items = assets.trn('ui.items_count', count=5)
```

> **Прямой доступ к сторам:** любой метод можно вызывать как через фасад `assets.load_texture(...)`, так и напрямую через подсистему `assets.textures.load(...)`.

---

## 3. Шейдеры (2D и 3D фолбэки)

При загрузке шейдера по имени (`assets.load_shader3d('custom')` или `assets.load_shader2d('custom')`):
1. Ищется манифест `custom.shader` или пара файлов `custom.vert` + `custom.frag`.
2. Если одна из стадий (`.vert` или `.frag`) отсутствует на диске, подставляется исходный код базового шейдера из `assets/shaders/`:
   - Для 3D (`is_2d=False`) — из `'lit'` (`lit.vert` / `lit.frag`).
   - Для 2D (`is_2d=True`) — из `'default_2d'` (`default_2d.vert` / `default_2d.frag`).
3. Базовые шейдеры лениво загружаются с диска один раз и хранятся в `CacheScope.SHARED`. Имена базовых шейдеров можно переопределить:
   ```python
   assets.scene3d.configure_default_shaders(shader_3d='lit', shader_2d='sprite_2d')
   assets.scene3d.warmup_default_shaders()  # опциональный прогрев при старте
   ```

---

## 4. Контекст, Hot-Reload и жизненный цикл уровня

```python
# Смена языка, профиля экрана или плотности пикселей на лету:
# автоматически очищает промахи, перегенерирует context_sensitive текстуры
# и перезагружает изменившиеся на диске файлы (текстуры, иконки, звуки)
assets.set_context(lang='ru', screen='large', density='hdpi')
assets.update_metrics(width=1920, height=1080, density=2.0)

# Выгрузка текущего уровня (очищает LOCAL-кэш, сохраняя SHARED UI/шрифты/шейдеры)
assets.unload_level()

# Полный сброс всего кэша
assets.invalidate_all()
```
