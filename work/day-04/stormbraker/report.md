# День 04 · Собственный мод · «Гром-секира» (`ThunderAxe`)

- **Автор:** Глухов Максим
- **Дата:** 21.12.2026
- **Инструменты:** Minecraft Java Edition 1.21.4, Fabric Loader `0.20.1`, Fabric API `0.119.4+1.21.4`, Visual Studio Code, Pixilart, Python (`build.py`)

## Идея и архитектура

Разработал собственный Fabric-мод **`ThunderAxe`** (неймспейс `thunder_axe`) на базе датапака и ресурспака для Minecraft 1.21.4. Мод добавляет метательное оружие **«Гром-секира»** с собственной пиксельной текстурой и двумя режимами атаки: пробивным броском с молниями и грозовым вихрем из 3 кругов вокруг игрока.

### Структура проекта и автоматизация сборки
- Нарисовал кастомную текстуру секиры `storm_braker.png` и подключил её через формат моделей 1.21.4 (`assets/thunder_axe/items/storm_braker.json`, `models/item/storm_braker.json` с родителем `minecraft:item/handheld`).
- Оформил манифест `src/fabric.mod.json` и теги автозапуска `minecraft:load` / `minecraft:tick`.
- Написал скрипт `build.py` на Python для упаковки `src/` в `build/ThunderAxe.jar` и автоматического копирования мода в `%APPDATA%\.minecraft\mods`.

## Реализованные механики

### 1. Выдача предмета и разделение режимов (`load`, `tick`, `give`, `use`)
- В `load.mcfunction` создаются скорборды отслеживания ПКМ (`taUse` на критерии `minecraft.used:minecraft.carrot_on_a_stick`), кулдауна (`taCd`), таймера (`taTimer`) и угла вращения (`taAngle`).
- Команда `/function thunder_axe:give` выдаёт секиру с кастомной моделью `thunder_axe:storm_braker`, тегом `custom_data={thunder_axe:1b}`, названием и описанием управления.
- В `use.mcfunction` проверяется перезарядка и отсутствие уже летящей секиры (`tag=taProj`), после чего предикат `input:{sneak:true}` разделяет атаки: обычный **ПКМ** запускает пробивной бросок, **Shift + ПКМ** — грозовой вихрь.

```mcfunction
execute if predicate {condition:"minecraft:entity_properties",entity:"this",predicate:{type_specific:{type:"minecraft:player",input:{sneak:true}}}} run return run function thunder_axe:orbit
function thunder_axe:throw
```

### 2. Режим 1 — Пробивной бросок (`throw`, `step_throw`, `pierce_hit`, `hit`)
- Кулдаун: `40` тиков (2 сек). Траекторию ведёт `minecraft:marker` (`taThrow`), а визуальную модель — `minecraft:item_display` (`taVisual`, масштаб `1.35`, горизонтальная ориентация с вращением `~45°` за тик).
- Секира летит вперёд на `0.8` блока за тик со шлейфом `electric_spark` и **пробивает мобов насквозь**: всем целям (кроме `#thunder_axe:ignore`) в радиусе `1.7` блока наносится `12` ед. урона, в них бьёт `minecraft:lightning_bolt`, и вешается тег `taHit`, чтобы одна цель не получала урон повторно за один пролёт.
- При столкновении с твёрдым блоком (игнорируя воздух и траву) или на предельной дистанции (`40` тиков ≈ 32 блока) срабатывает `hit.mcfunction`: финальный удар молнии, вспышка `flash`, `14` ед. урона по области `3.5` блока и переход к возврату (`taBack`).

```mcfunction
execute unless block ^ ^ ^0.8 minecraft:air unless block ^ ^ ^0.8 minecraft:short_grass unless block ^ ^ ^0.8 minecraft:tall_grass run return run function thunder_axe:hit
tp @s ^ ^ ^0.8
execute at @s as @e[type=!#thunder_axe:ignore,tag=!taHit,distance=..1.7] at @s run function thunder_axe:pierce_hit
```

### 3. Режим 2 — Грозовой вихрь на 3 круга (`orbit`, `step_orbit`)
- Кулдаун: `80` тиков (4 сек). Маркер `taOrbit` привязывается к позиции игрока (`~ ~1 ~`) и поворачивается на `18°` каждый тик, а модель секиры движется по орбите радиусом `4.0` блока и одновременно вращается вокруг своей оси (`~50°` за тик).
- Каждые `5` тиков в текущей точке секиры вызывается `minecraft:lightning_bolt` независимо от наличия врагов рядом; все мобы в радиусе `2.2` блока от лезвия получают `8` ед. урона.
- По достижении `taAngle >= 1080°` (ровно `3` полных круга за `60` тиков) снаряд переходит в фазу возврата.

```mcfunction
execute positioned as @p rotated as @s run tp @s ~ ~1 ~ ~18 0
execute at @s positioned ^ ^ ^4.0 as @e[type=minecraft:item_display,tag=taVisual,limit=1] rotated as @s run tp @s ~ ~ ~ ~50 0
execute if score @s taTimer matches 5.. at @e[type=minecraft:item_display,tag=taVisual,limit=1] run summon minecraft:lightning_bolt ~ ~ ~
execute if score @s taAngle matches 1080.. run tag @s add taBack
```

### 4. Самонаводящийся возврат в руку (`return`)
- После обеих атак секира каждый тик наводится на глаза игрока (`facing entity @p eyes`) и летит обратно со скоростью `1.2` блока за тик, вращаясь и оставляя след `end_rod`.
- В радиусе `1.8` блока проигрывается звук возврата трезубца (`item.trident.return`), сбрасываются метки `taHit`, а маркер и визуальная модель удаляются.

```mcfunction
execute if entity @p[distance=..1.8] run return run kill @s
execute facing entity @p eyes run tp @s ^ ^ ^1.2
```

## Результат проверки
- `build.py` корректно собирает `ThunderAxe.jar` и устанавливает его в `.minecraft/mods`; Fabric 1.21.4 загружает мод без конфликтов с `Storm.jar`.
- Кастомная текстура `storm_braker.png` корректно отображается в инвентаре, в руке и в полёте.
- **ПКМ** стабильно выполняет пробивной бросок через группу мобов с ударами молний по каждой цели, финальным разрядом о препятствие и возвратом.
- **Shift + ПКМ** запускает вращающуюся секиру ровно на 3 круга вокруг игрока с регулярными разрядами молнии по траектории и последующим возвратом в руку.




**ПОДАТЬ МНЕ ТАНОСА!**


<video controls width="640">
  <source src="../stormbraker/test.mp4" type="video/mp4">
</video>