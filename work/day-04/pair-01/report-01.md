# День 04 · Пара 01 · Отчёт

- **Автор:** Глухов Максим
- **Дата:** 18.12.2026
- **Инструменты:** Minecraft Java Edition 1.21.4, Fabric Loader `0.20.1`, Fabric API `0.119.4+1.21.4`, мастерская Storm (`Studio.jar`, `.mcfunction`)

## Выполненная работа

Настроил среду запуска модов на Fabric 1.21.4, реализовал логику полёта на ковре-самолёте в функциях `storm:flight/*`, собрал `Storm.jar` и проверил механику в одиночном мире.

### 1. Подготовка окружения и сборка мода
- Настроил профиль `Storm` (`fabric-loader-0.20.1-1.21.4`), очистил `.minecraft/mods` от несовместимых модов других версий и установил `fabric-api-0.119.4+1.21.4.jar`.
- Распаковал проект `Storm`, заполнил 4 файла первой пары в `Studio.jar`, прошёл сверку и собрал мод `Storm.jar`.

### 2. Посадка на ковёр (`flight/mount.mcfunction`)
- Призываю сущность `minecraft:item_display` с тегом `stFlySeat`, кастомной моделью `storm:flying`, отключённой гравитацией (`NoGravity:1b`) и `teleport_duration:1` для плавного движения.
- Сажаю игрока на эту сущность через `ride @s mount`, навешиваю тег `stFlyPilot` (сбрасывая `stFlySoft`) и вывожу подсказку управления в `actionbar`.

```mcfunction
summon minecraft:item_display ~ ~ ~ {Tags:["stFlySeat"],item_display:"none",item:{id:"minecraft:paper",count:1,components:{"minecraft:item_model":"storm:flying"}},teleport_duration:1,NoGravity:1b}
ride @s mount @e[type=minecraft:item_display,tag=stFlySeat,distance=..1,sort=nearest,limit=1]
```

### 3. Управление скоростью и проверка пути (`flight/steer.mcfunction`)
- Через встроенный предикат `minecraft:entity_properties` считываю состояние ввода игрока (`input: forward` и `sprint`).
- При зажатом `W` ковёр смещается вперёд на `0.22` блока за тик (`^ ^ ^0.22`), при ускорении с `Ctrl` — вдвое быстрее (`^ ^ ^0.44`). Перед перемещением позиция передаётся в `storm:flight/check` для проверки препятствий.

```mcfunction
execute if predicate {condition:"minecraft:entity_properties",entity:"this",predicate:{type_specific:{type:"minecraft:player",input:{forward:true,sprint:false}}}} on vehicle positioned as @s positioned ^ ^ ^0.22 rotated ~ 0 run function storm:flight/check
execute if predicate {condition:"minecraft:entity_properties",entity:"this",predicate:{type_specific:{type:"minecraft:player",input:{forward:true,sprint:true}}}} on vehicle positioned as @s positioned ^ ^ ^0.44 rotated ~ 0 run function storm:flight/check
```

### 4. Перемещение и посадка (`flight/move.mcfunction`, `flight/land.mcfunction`)
- В `move.mcfunction` переношу ковёр в проверенную точку с выравниванием по горизонтали (`tp @s ~ ~ ~ ~ 0`) и спавню шлейф частиц `minecraft:end_rod` позади модели (`^ ^0.08 ^-1.1`).
- В `land.mcfunction` вызываю `storm:flight/release` для завершения полёта и добавляю обратную связь: частицы `minecraft:cloud`, звук `block.amethyst_block.chime` и статус `Мягкая посадка` в `actionbar`.

```mcfunction
tp @s ~ ~ ~ ~ 0
particle minecraft:end_rod ^ ^0.08 ^-1.1 0.25 0.03 0.12 0.01 2 normal @a[distance=..32]
```

## Результат проверки
- Профиль `Minecraft 1.21.4 / Fabric` успешно запускается с `Fabric API` и собранным `Storm.jar`.
- При использовании предмета «Ковёр-самолёт» игрок садится на ковёр, плавно летит по направлению взгляда и оставляет шлейф из частиц `end_rod`.
- При подлёте к блокам (платформа, потолок) срабатывает проверка столкновений с предупреждением `Препятствие. Отпустите W и поверните` — ковёр не проваливается в блоки.
- При спешивании на `Shift` срабатывает `Мягкая посадка` с эффектом облака частиц и звуком.

<video controls width="640">
  <source src="./test.mp4" type="video/mp4">
</video>
