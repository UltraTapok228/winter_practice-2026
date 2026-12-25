# День 04 · Пара 02 · Отчёт

- **Автор:** Глухов Максим
- **Дата:** 21.12.2026
- **Инструменты:** Minecraft Java Edition 1.21.4, Fabric Loader `0.20.1`, Fabric API `0.119.4+1.21.4`, мастерская Storm (`Studio.jar`, `.mcfunction`)

## Выполненная работа

Реализовал механику метательного «Молота грома» в функциях `storm:hammer/*`: бросок с кулдауном, полёт с проверкой препятствий и врагов, удар с безопасным электрическим разрядом, урон с отбрасыванием и самонаводящийся возврат к игроку.

### 1. Бросок и перезарядка (`hammer/use.mcfunction`)
- Добавил защиту от спама: по скорборду `stHamCd` проверяется кулдаун (выводится сообщение `"Молот перезаряжается"` в `actionbar`), а также блокируется повторный бросок, пока в мире уже летит `item_display` с тегом `storm.hammer`.
- Из уровня глаз игрока (`anchored eyes`) спавнится сущность `minecraft:item_display` с моделью `storm:hammer`, `billboard:"center"`, максимальной яркостью (`brightness:{block:15,sky:15}`) и копированием поворота игрока (`Rotation`).
- Запускается таймер `stHamAge = 0`, ставится перезарядка `stHamCd = 40` тиков (2 сек) и проигрывается звук `item.trident.throw`.

```mcfunction
execute anchored eyes run summon minecraft:item_display ^ ^ ^ {Tags:["storm.hammer"],billboard:"center",teleport_duration:1,brightness:{block:15,sky:15},item:{id:"minecraft:carrot_on_a_stick",count:1,components:{"minecraft:item_model":"storm:hammer"}}}
data modify entity @e[type=minecraft:item_display,tag=storm.hammer,limit=1,sort=nearest] Rotation set from entity @s Rotation
scoreboard players set @s stHamCd 40
```

### 2. Полёт и детекция столкновений (`hammer/step.mcfunction`)
- На каждом тике сначала проверяется следующая точка впереди (`^ ^ ^0.5`): если там не `minecraft:air`, сразу вызывается `storm:hammer/hit`.
- Если путь свободен, молот смещается вперёд на `0.5` блока со шлейфом из частиц `electric_spark` и проверяет попадание по целям `tag=storm.enemy` в кубе `1×1×1` вокруг себя (`dx=0,dy=0,dz=0`).

```mcfunction
execute unless block ^ ^ ^0.5 minecraft:air run return run function storm:hammer/hit
tp @s ^ ^ ^0.5
execute at @s positioned ~-0.5 ~-0.5 ~-0.5 if entity @e[type=!minecraft:player,tag=storm.enemy,dx=0,dy=0,dz=0] at @s run function storm:hammer/hit
```

### 3. Удар молнией, урон и отбрасывание (`hammer/hit.mcfunction`, `hammer/push.mcfunction`)
- При срабатывании `hit.mcfunction` на молот вешается тег `storm.back` (переход в режим возврата), проигрывается гром (`entity.lightning_bolt.thunder`) и рисуется эффект разряда из `flash`, `electric_spark` и зигзага частиц `end_rod` — вместо настоящей молнии, чтобы не поджигать арену.
- Всем врагам (`tag=storm.enemy`) в радиусе `3` блоков передаётся `storm:hammer/push`: наносится `9` ед. урона от имени игрока (`damage @s 9 minecraft:player_attack by @p`), после чего враг отбрасывается на `0.8` блока назад, только если позади свободны 3 блока по высоте и под ногами есть пол (защита от застревания в стенах и падения с края).

```mcfunction
damage @s 9 minecraft:player_attack by @p
execute facing entity @p feet rotated ~ 0 if block ^ ^ ^-1 minecraft:air if block ^ ^1 ^-1 minecraft:air if block ^ ^2 ^-1 minecraft:air unless block ^ ^-1 ^-1 minecraft:air run tp @s ^ ^ ^-0.8
```

### 4. Возврат молота (`hammer/back.mcfunction`)
- Молот каждый тик наводится на глаза игрока (`facing entity @p eyes`) и летит обратно со скоростью `1.2` блока за тик (`^ ^ ^1.2`), оставляя след из `end_rod` — догоняет даже при смещении игрока вбок.
- В радиусе `2` блоков от игрока проигрывается звук `item.trident.return`, и сущность молота удаляется (`kill @s`).

```mcfunction
execute if entity @p[distance=..2] run return run kill @s
execute facing entity @p eyes run tp @s ^ ^ ^1.2
```

## Результат проверки
- Молот вылетает по направлению взгляда, не даёт спамить бросками до окончания кулдауна (`40` тиков) и до возврата в руку.
- При попадании в блок или врага срабатывает разряд с зигзагом из частиц, противники в радиусе `3` блоков получают урон и безопасно отбрасываются.
- После удара молот автоматически разворачивается и возвращается к игроку даже на ходу.

[Скачать Storm.jar](./Storm.jar)
