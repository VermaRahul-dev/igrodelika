# Руководство по слою ввода-вывода (`IOBackend` и `MediaAssetIO`)

В новой архитектуре чтение и запись ресурсов разделены на два независимых слоя:
- **`IOBackend` (`io_kit.io_backend`)** — универсальный файловый I/O для словарей, текста, байтов, резолвинга путей (`PathResolver`) и доменных кодеков (`register_codec`).
- **`MediaAssetIO` (`asset_kit.io.media_asset_io`)** — низкоуровневый загрузчик медиа-ресурсов (текстур, звуков, глифов, 3D-моделей, скелетных анимаций и шейдеров) поверх `IOBackend`.

Оба слоя работают **напрямую с диском без записи в `AssetCache`** и изолируют игровой код от конкретного графического движка (Kivy, Headless и др.).

---

## 1. Главный принцип: `Path` vs `str`

Как в `IOBackend`, так и в `MediaAssetIO`, режим работы определяется типом переданного аргумента `target`:

| Тип аргумента `target` | Режим работы | Использует `PathResolver`? | Когда применять |
| :--- | :--- | :--- | :--- |
| **`Path(...)`** | **Прямой доступ (Direct)** — читает или пишет строго по указанному пути на диске. | **Нет** (`kind` можно не указывать). | Генераторы контента, редакторы уровней, экспорт скриншотов, тесты. |
| **`str`** | **Управляемый доступ (Managed)** — ищет или вычисляет путь по правилам проекта (`assets/<kind>/<lang>/...`). | **Да** (указывается `kind`). | Загрузка и сохранение ресурсов внутри игры по логическому имени. |

---

## 2. Инициализация и настройка (Composition Root)

Конкретные драйверы (`TextureBackend`, `SoundBackend`, `GlyphBackend`) передаются один раз при запуске приложения в `bootstrap_assets()`:

```python
from io_kit.path_resolver import PathResolver
from io_kit.io_backend import IOBackend
from asset_kit.io.media_asset_io import MediaAssetIO
from backend.kivy.asset_backends import (
    KivyTextureBackend,
    KivySoundBackend,
    KivyGlyphBackend,
)

# 1. Инициализируем резолвер и базовый файловый бэкенд
resolver = PathResolver(lang='ru')
io = IOBackend(resolver=resolver)

# 2. Регистрируем кодеки для автоматической конвертации dict <-> модель
io.register_codec('themes', lambda data: Theme.from_dict(data, ''), Theme.to_dict)
io.register_codec('menus', MenuParser.parse, MenuParser.to_dict)

# 3. Инициализируем медиа-загрузчик поверх IOBackend
media = MediaAssetIO(
    io=io,
    texture_backend=KivyTextureBackend(),
    sound_backend=KivySoundBackend(),
    glyph_backend=KivyGlyphBackend(),
)
```

Внутри `AssetManager` они доступны как `assets.io` и `assets.media`.

---

## 3. Примеры использования

### А. Прямое сохранение и загрузка по точному пути (`Path`)

```python
from pathlib import Path

# Сохраняем сгенерированную текстуру в папку экспорта и в локализованную папку игры
assets.media.save_texture(text_3d_tex, Path('D:/exports/victory_3d.png'))
assets.media.save_texture(text_3d_tex, Path('assets/textures/ru/victory_3d.png'))

# Загружаем текстуру напрямую с диска в обход кэша
tex, loaded_path = assets.media.load_texture(Path('D:/exports/victory_3d.png'))

# Прямое чтение/запись словаря (.json или отступной TextDic)
assets.io.save({'score': 100, 'name': 'Hero'}, Path('D:/saves/profile.json'))
data = assets.io.load(Path('D:/saves/profile.json'), as_type=dict)
```

> **Автосоздание папок:** все методы `save` и `save_texture` автоматически создают недостающие родительские директории (`mkdir(parents=True, exist_ok=True)`).

### Б. Работа по логическим именам и кодекам (`str`)

```python
# Загрузить тему сразу в виде объекта Theme (через зарегистрированный codec)
theme = assets.io.load('dark_theme', kind='themes')

# Загрузить сырой словарь в обход зарегистрированного кодека (через as_type=dict)
raw_menu_dict = assets.io.load('main_menu', kind='menus', as_type=dict)

# Сохранить изменённую тему обратно в assets/themes/custom_theme.theme
assets.io.save(theme, 'custom_theme', kind='themes', fmt='theme')

# Загрузить текстуру через MediaAssetIO с учётом текущего языка и DPI
tex, tex_path = assets.media.load_texture('play_button', kind='textures')
```

### В. Автономный запуск без `AssetManager` (для CLI-утилит)

```python
from pathlib import Path
from io_kit.io_backend import IOBackend
from asset_kit.io.media_asset_io import MediaAssetIO
from backend.kivy.asset_backends import KivyTextureBackend

standalone_media = MediaAssetIO(io=IOBackend(), texture_backend=KivyTextureBackend())
standalone_media.save_texture(generated_tex, Path('output/atlas_01.png'))
```

---

## 4. Важные нюансы

1. **Строгое различие `Path` и `str`:** если передать строку вида `'D:/exports/a.png'` без обёртки `Path(...)`, `IOBackend` воспримет её как логическое имя для `PathResolver`. Для прямых путей всегда оборачивайте строку в `Path(...)`.
2. **Единый тип `Texture`:** все методы чтения текстур (включая `render_glyph` для MDI-иконок) возвращают платформенно-независимый объект `Texture`. Движок-специфичный объект (например, `kivy.graphics.texture.Texture`) скрыт внутри `texture.native`.
3. **Обход кэша при прямом вызове `IOBackend` / `MediaAssetIO`:** оба класса работают напрямую с диском и **не обновляют `AssetCache`**. Для работы с кэшем используйте фасад `AssetManager` или доменные сторы (`assets.textures`, `assets.audio`, `assets.scene3d`, `assets.ui`, `assets.worlds`).
4. **Выбор формата сериализации:**
   * Файлы с расширением `.json` читаются и пишутся стандартным `json` (`UTF-8`, `indent=2`).
   * Любые другие расширения (`.theme`, `.style`, `.menu`, `.lvl`, `.txt`) обрабатываются через `TextDic` (`IndentedParser` / `IndentedSerializer`).
5. **Переворот текстур при сохранении в Kivy:** в `KivyTextureBackend.save()` используется `flipped=False`. Если вы сохраняете текстуру, снятую с `FBO` (FrameBuffer Object) в OpenGL/Kivy, и картинка оказывается перевёрнутой по вертикали — учтите это при извлечении текстуры из FBO.
