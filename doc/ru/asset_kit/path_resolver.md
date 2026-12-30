# Руководство по структуре ассетов и локализации (`PathResolver`)

`PathResolver` (`io_kit.path_resolver`) отвечает за поиск и разрешение путей к игровым, 3D- и UI-ассетам с учётом локализации (`lang`), параметров экрана/плотности пикселей (`screen`, `density`), приоритетов директорий, модов и сборки через PyInstaller.

---

## 1. Быстрый старт

    from io_kit.path_resolver import PathResolver

    # Использование глобального экземпляра (Singleton) или через assets.resolver / assets.io
    resolver = PathResolver.default()
    resolver.lang = 'ru'
    resolver.screen = 'large'
    resolver.density = 'hdpi'

    # Поиск файла (выбросит FileNotFoundError, если файл не найден)
    bg_path = resolver.resolve('textures', 'background')

    # Безопасный поиск (вернёт None, если файл не найден)
    icon_path = resolver.find('icons', 'settings')

    # Получить список всех доступных имён (stem) для категории
    all_levels = resolver.list_assets('levels')

---

## 2. Базовая структура папок и поддерживаемые категории (`kind`)

По умолчанию поиск идёт в корневой папке `assets/` (а если там не найдено — в `resources/`). Если при вызове `resolve()` не указывать расширение, резолвер автоматически переберёт их слева направо по приоритету:

    project_root/
    └── assets/
        ├── textures/      # Игровые текстуры и атласы (.atlas, .png, .jpg, .webp, .9.png)
        ├── images/        # Иллюстрации и фоны (.png, .jpg, .webp, .9.png)
        ├── icons/         # Иконки интерфейса (.png, .svg, .jpg, .webp)
        ├── sfx/           # Звуковые эффекты (.wav, .ogg, .mp3)
        ├── music/         # Фоновая музыка (.ogg, .mp3, .flac, .wav)
        ├── fonts/         # Шрифты (.ttf, .otf)
        ├── lang/          # Файлы текстов и переводов (.json, .lang, .txt)
        ├── levels/        # Уровни и карты (.json, .lvl, .map, .txt)
        ├── tilesets/      # Правила и таблицы тайлов (.tileset, .json, .txt)
        ├── tilemaps/      # Отдельные тайловые карты (.tilemap, .json, .txt)
        ├── worlds/        # Декларативные миры (.world, .json, .txt)
        ├── object_types/  # Декларативные префабы сущностей (.object, .json, .txt)
        ├── animations/    # 2D-анимации (.anim, .json, .txt)
        ├── models/        # 3D-модели (.obj, .glb)
        ├── animations3d/  # 3D-скелетные анимации (.glb)
        ├── shaders/       # Шейдеры (.shader, .vert, .frag, .glsl)
        ├── themes/        # Визуальные темы и палитры (.theme, .json, .txt)
        ├── styles/        # Стили отдельных виджетов (.style, .json, .txt)
        └── menus/         # Описания экранов и вёрстка меню (.menu, .json, .txt)

| Категория (`kind`) | Поддерживаемые расширения (в порядке приоритета) | Поддержка `screen` / `density` |
| :--- | :--- | :---: |
| `textures` | `.atlas`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.9.png` | Да |
| `images` | `.png`, `.jpg`, `.jpeg`, `.webp`, `.9.png` | Да |
| `icons` | `.png`, `.svg`, `.jpg`, `.jpeg`, `.webp` | Да |
| `music` | `.ogg`, `.mp3`, `.flac`, `.wav` | Нет |
| `sfx` | `.wav`, `.ogg`, `.mp3` | Нет |
| `animations` | `.anim`, `.json`, `.txt` | Нет |
| `levels` | `.json`, `.lvl`, `.map`, `.txt` | Нет |
| `tilesets` | `.tileset`, `.json`, `.txt` | Нет |
| `tilemaps` | `.tilemap`, `.json`, `.txt` | Нет |
| `worlds` | `.world`, `.json`, `.txt` | Нет |
| `object_types` | `.object`, `.json`, `.txt` | Нет |
| `models` | `.obj`, `.glb` | Нет |
| `animations3d` | `.glb` | Нет |
| `shaders` | `.shader`, `.vert`, `.frag`, `.glsl` | Нет |
| `lang` | `.json`, `.lang`, `.txt` | Нет |
| `themes` | `.theme`, `.json`, `.txt` | Нет |
| `styles` | `.style`, `.json`, `.txt` | Нет |
| `menus` | `.menu`, `.json`, `.txt` | Нет |
| `fonts` | `.ttf`, `.otf` | Нет |

**Пример:** если в папке лежат одновременно `hero.png` и `hero.atlas`, вызов `resolver.resolve('textures', 'hero')` вернёт `hero.atlas`. Чтобы получить конкретный файл, укажите расширение явно: `resolver.resolve('textures', 'hero.png')`.

---

## 3. Структура папок и приоритеты поиска

Резолвер ищет файлы в строгом порядке от более специфичных к общим:

### А. Приоритет базовых директорий (Anchors)
1. **Явно добавленные пути** через `prepend_paths()` или `extra_paths` (высший приоритет — для демо-сцен и модов).
2. **В собранном билде (PyInstaller):**
   * Папка рядом с исполняемым файлом (`.exe`) — для пользовательских модов, туториалов и оверрайдов.
   * Внутренняя директория сборки (`sys._MEIPASS`) — для вшитых стандартных ассетов.
3. **В режиме разработки (из исходников):**
   * Папка запускаемого скрипта (`__main__`).
   * Текущая рабочая директория (`Path.cwd()`).
   * Корень проекта (`project_root`).

### Б. Приоритет корневых папок
Внутри каждой базовой директории сначала проверяется `assets/<kind>/`, затем `resources/<kind>/`.

### В. Каскад подпапок (Квалификаторы)
Внутри `assets/<kind>/` поиск идёт в следующем порядке до первого найденного файла:
1. `<screen>-<density>/` *(только для `textures`, `images`, `icons`)* — например: `large-hdpi/banner.png`
2. `<screen>/` *(только для `textures`, `images`, `icons`)* — например: `large/banner.png`
3. `<density>/` *(только для `textures`, `images`, `icons`)* — например: `hdpi/banner.png`
4. `<lang>/` *(для всех категорий)* — например: `ru_RU/voice.wav`
5. `<short_lang>/` *(если задана полная локаль)* — например: `ru/voice.wav`
6. Корень категории (fallback) — например: `assets/sfx/voice.wav`

> **Совет по локализации:** всегда кладите базовую (обычно английскую) версию в корень `assets/<kind>/`, а переводы — в подпапки `ru/`, `de/` и т. д. Тогда при отсутствии перевода для нового языка сработает безопасный откат на базовую версию без `FileNotFoundError`.

---

## 4. Примеры использования

### Локальные ассеты для отдельной сцены, демки или мода

    # Папка mods/winter_theme/assets/... получит высший приоритет
    assets.prepend_paths('mods/winter_theme')

### Смена языка или DPI на лету (с автоперезагрузкой кэша)
При смене параметров через `AssetManager` автоматически обновляются и пути в `PathResolver`, и закэшированные в `AssetCache` ресурсы:

    assets.set_context(lang='en', screen='large', density='hdpi')

### Получение пути для сохранения пользовательских данных
В собранной игре автоматически вернёт путь рядом с `.exe` (а не во временную папку PyInstaller):

    save_file = resolver.resolve_save_path('levels', 'custom_tutorial_1', fmt='json')

### Горячая перезагрузка кэша директорий
Резолвер кэширует содержимое просканированных папок в памяти (`os.scandir`) и не делает повторных обращений к диску при `resolve()`. Если пользователь добавил или удалил файлы во время работы программы, сбросьте кэш:

    resolver.invalidate_cache()
    updated_levels = resolver.list_assets('levels')
