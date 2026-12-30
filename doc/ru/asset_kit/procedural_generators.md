# Руководство по процедурным генераторам в `asset_kit`

`asset_kit` отделяет **математику генерации** (создание пикселей `Texture` или геометрии `Model` в `graphic_kit`) от **кэширования и управления жизненным циклом** (`TextureStore`, `Scene3DStore`, `AssetCache`).

Каждый процедурный ресурс сохраняется в `AssetCache` с `origin=AssetOrigin.PROCEDURAL` и метаданными `GeneratorSpec(algorithm, params, context_sensitive)`, что позволяет:
- дедуплицировать одинаковые вызовы по параметрам;
- обращаться к сгенерированным ресурсам по человекочитаемому имени или по ключу `gen:<algorithm>`;
- автоматически перегенерировать UI-текстуры при смене разрешения/плотности экрана (`context_sensitive=True`);
- выгружать процедурные ресурсы уровня через `assets.unload_level()`.

---

## Часть 1. Для разработчика движка: создание и регистрация генератора

### Шаг 1. Реализация чистой функции генерации в `graphic_kit`

Генератор — это обычная функция, принимающая именованные параметры и возвращающая `Texture` или `Model`. Она не должна зависеть от `asset_kit`:

```python
# graphic_kit/procedural/textures.py
from graphic_kit.textures.texture import Texture

def build_noise_texture(width: int = 128, height: int = 128, seed: int = 42) -> Texture:
    # генерация буфера пикселей ...
    return tex
```

*(Для 3D-моделей с повторяющейся геометрией используйте `BaseModelFactory.get_or_create_mesh(...)` внутри `graphic_kit`, чтобы кэшировать сырой `Mesh`-буфер, а итоговую `Model` отдавать наружу.)*

### Шаг 2. Регистрация алгоритма в `bootstrap.py`

В точке сборки приложения (`bootstrap_assets`) зарегистрируйте генератор в нужном сторе:

```python
from graphic_kit.procedural.textures import build_noise_texture
from graphic_kit.g3d.factories.foliage import build_grass_patch

# Регистрация генератора 2D-текстур
assets.textures.register_generator('perlin_noise', build_noise_texture)

# Регистрация генератора 3D-моделей
assets.scene3d.register_generator('grass_patch', build_grass_patch)
```

---

## Часть 2. Для пользователя и игрового кода: генерация и использование

### 1. Генерация 2D-текстур (`TextureStore.generate`)

```python
from asset_kit.asset_cache import CacheScope

# Первый вызов запускает build_noise_texture(width=256, height=256, seed=7)
# и сохраняет результат в AssetCache под алиасами 'terrain_noise' и 'gen:perlin_noise?height=256,seed=7,width=256'
tex = assets.textures.generate(
    'perlin_noise',
    name='terrain_noise',
    scope=CacheScope.LOCAL,
    width=256,
    height=256,
    seed=7,
)

# Повторный вызов с теми же параметрами мгновенно берёт текстуру из кэша без пересчёта
same_tex = assets.textures.generate('perlin_noise', width=256, height=256, seed=7)

# Получение ранее сгенерированной текстуры по её имени через стандартный load_texture
cached_tex = assets.load_texture('terrain_noise')
```

### 2. Использование префикса `gen:` в строковых ссылках и манифестах

Если генератор работает с параметрами по умолчанию (без обязательных аргументов), его можно вызывать напрямую строкой `'gen:<algorithm>'` в коде или в декларативных манифестах/стилях:

```python
# Автоматически вызовет зарегистрированный алгоритм 'checkerboard' при первом обращении
tex = assets.load_texture('gen:checkerboard')
icon = assets.resolve_visual('gen:checkerboard')
```

### 3. Контекстно-зависимые текстуры (`context_sensitive=True`)

Если процедурная текстура зависит от текущего `density` или темы интерфейса, передайте `context_sensitive=True`:

```python
panel_bg = assets.textures.generate(
    'rounded_panel',
    name='hud_panel_bg',
    scope=CacheScope.SHARED,
    context_sensitive=True,
    radius=16,
)
```

При вызове `assets.set_context(...)` или `assets.update_metrics(...)` `TextureStore` автоматически перевызовет генератор с сохранённым `GeneratorSpec` и обновит текстуру в кэше на лету.

### 4. Генерация 3D-моделей (`Scene3DStore.generate_model`)

```python
# Генерация и кэширование 3D-поляны травы для текущего уровня
meadow = assets.scene3d.generate_model(
    'grass_patch',
    name='north_meadow',
    scope=CacheScope.LOCAL,
    radius=6.0,
    dryness=0.25,
    seed=101,
)

# При смене уровня (assets.unload_level()) модель автоматически удалится из LOCAL-кэша
```

### 5. Просмотр рецепта генерации в кэше

Для отладки, инспектора ресурсов или сохранения сцены рецепт всегда доступен в `AssetEntry`:

```python
entry = assets.cache.get('models', 'north_meadow')
if entry is not None and entry.generator is not None:
    print(entry.generator.algorithm)  # 'grass_patch'
    print(entry.generator.params)     # {'radius': 6.0, 'dryness': 0.25, 'seed': 101}
```
