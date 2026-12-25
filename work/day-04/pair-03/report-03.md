# День 04 · Пара 03 · Отчёт

- **Автор:** Глухов Максим
- **Дата:** 21.12.2026
- **Инструменты:** Minecraft Java Edition 1.21.4, Fabric Loader `0.20.1`, Fabric API `0.119.4+1.21.4`, мастерская Storm (`Studio.jar`, `.mcfunction`)

## Выполненная работа

Реализовал босса «Хранитель бури» в функциях `storm:boss/*`: настройку характеристик и кастомной маски, цикл боя с синхронизацией боссбара, телеграф-атаки по таймеру, переход во вторую фазу на 50% HP и обработку победы с выдачей награды.

### 1. Параметры и экипировка босса (`boss/gear.mcfunction`)
- Настроил базовые атрибуты Хранителя: `max_health = 60` (с установкой текущего `Health = 60.0f`), `armor = 0`, `movement_speed = 0.18` и увеличенный размер `scale = 1.35`.
- Надел в слот головы `armor.head` предмет с кастомной моделью `storm:mask` (на базе `carved_pumpkin`).
- Задал начальное состояние через скорборды: `stBossPhase = 1` и таймер первой атаки `stBossTime = 100` тиков (5 сек).

```mcfunction
attribute @s minecraft:max_health base set 60
attribute @s minecraft:scale base set 1.35
item replace entity @s armor.head with minecraft:carved_pumpkin[minecraft:item_model="storm:mask"]
scoreboard players set @s stBossPhase 1
scoreboard players set @s stBossTime 100
```

### 2. Игровой цикл боя и телеграф атаки (`boss/update.mcfunction`)
- Каждый тик считываю текущее здоровье босса (`data get entity @s Health 1`) в `stBossHP` и передаю его в боссбар `storm:keeper`.
- При падении HP до `30` и ниже (`..30`) на первой фазе запускается переход в ярость (`storm:boss/enrage`).
- Таймер `stBossTime` тикает вниз: на отметке `30` вызывается предупреждение (`storm:boss/warn`), в диапазоне `1..30` на маркере `storm.circle` отрисовывается зона удара (`storm:boss/ring`), а на `0` наносится удар (`storm:boss/strike`).

```mcfunction
execute store result score @s stBossHP run data get entity @s Health 1
execute store result bossbar storm:keeper value run scoreboard players get @s stBossHP
execute if score @s stBossHP matches ..30 if score @s stBossPhase matches 1 run function storm:boss/enrage
execute if score @s stBossTime matches 1..30 at @e[type=minecraft:marker,tag=storm.circle,limit=1] run function storm:boss/ring
execute if score @s stBossTime matches 0 run function storm:boss/strike
```

### 3. Вторая фаза и удар молнией (`boss/enrage.mcfunction`, `boss/strike.mcfunction`)
- В `enrage.mcfunction` босс переходит во 2-ю фазу (`stBossPhase = 2`), ускоряется с `0.18` до `0.27`, боссбар переименовывается в `Хранитель бури · II` и становится красным, проигрывается рёв (`entity.ravager.roar`) и выводится предупреждение в чат.
- В `strike.mcfunction` в позиции маркера `storm.circle` вызывается разряд (`storm:boss/bolt`), маркер удаляется, а таймер сбрасывается на `100` тиков (5 сек) в 1-й фазе или на `60` тиков (3 сек) во 2-й.

```mcfunction
attribute @s minecraft:movement_speed base set 0.27
bossbar set storm:keeper name {"text":"Хранитель бури · II"}
bossbar set storm:keeper color red

execute at @e[type=minecraft:marker,tag=storm.circle,limit=1] run function storm:boss/bolt
scoreboard players set @s stBossTime 100
execute if score @s stBossPhase matches 2 run scoreboard players set @s stBossTime 60
```

### 4. Завершение боя и награда (`boss/win.mcfunction`)
- Отслеживаю убийство босса через достижение `storm:guardian` (сразу сбрасываю его через `advancement revoke` для повторных боёв) и проверяю наличие тега активного боя `storm.fight`.
- После победы снимаю `storm.fight`, удаляю оставшийся маркер `storm.circle`, скрываю боссбар `storm:keeper`, выдаю ядро грозы (`storm:give/core`), проигрываю `entity.player.levelup` и вывожу финальное сообщение в чат.

```mcfunction
execute unless entity @s[advancements={storm:guardian=true}] run return 0
advancement revoke @s only storm:guardian
bossbar set storm:keeper visible false
execute at @s run function storm:give/core
```

## Результат проверки
- Хранитель появляется с увеличенным масштабом (`1.35`), маской `storm:mask` и корректно синхронизированным боссбаром на `60` HP.
- Разряды срабатывают с предварительным кольцом-предупреждением за `30` тиков до удара; на `<= 30` HP босс переходит во 2-ю фазу, ускоряется и бьёт чаще (раз в `60` тиков вместо `100`).
- После победы боссбар и маркеры очищаются, игроку выдаётся ядро грозы для следующей пары.

<video controls width="640">
  <source src="../pair-03/test.mp4" type="video/mp4">
</video>