# День 04 · Пара 04 · Отчёт

- **Автор:** Глухов Максим
- **Дата:** 21.12.2026
- **Инструменты:** Minecraft Java Edition 1.21.4, Fabric Loader `0.20.1`, Fabric API `0.119.4+1.21.4`, мастерская Storm (`Studio.jar`, `.mcfunction`)

## Выполненная работа

Реализовал финальный артефакт «Печать ветра» в функциях `storm:wind/*`: разблокировку рецепта крафта из ядра грозы, активацию с кулдауном, импульс ветра с ускорением игрока и пошаговое отбрасывание ближайших целей с замедлением.

### 1. Разблокировка рецепта крафта (`wind/forge.mcfunction`)
- Открываю игроку кастомный рецепт `storm:artifact` командой `recipe give` (сами ресурсы списываются стандартно на верстаке).
- Вывожу в чат подсказку по раскладке крафта: ядро грозы в центре, аметист слева и справа, перья сверху и снизу.

```mcfunction
recipe give @s storm:artifact
tellraw @s {"text":"В центр — ядро грозы. Слева и справа — аметист. Сверху и снизу — перья.","color":"aqua"}
```

### 2. Активация и перезарядка (`wind/use.mcfunction`)
- Проверяю скорборд `stWind`: если таймер `>= 1`, прерываю выполнение (`return`) и показываю в `actionbar` жёлтое уведомление `"Печать перезаряжается"`.
- Когда артефакт готов, выставляю кулдаун `stWind = 100` тиков (5 сек) и запускаю `storm:wind/pulse`.

```mcfunction
execute if score @s stWind matches 1.. run return run title @s actionbar {"text":"Печать перезаряжается","color":"yellow"}
scoreboard players set @s stWind 100
function storm:wind/pulse
```

### 3. Импульс ветра и ускорение (`wind/pulse.mcfunction`)
- Проигрываю звук порыва бриза (`entity.breeze.wind_burst`), спавню облако частиц `minecraft:cloud` (`60` шт.) и выдаю игроку `minecraft:speed` II на `3` секунды (без лишних частиц эффекта).
- Временно вешаю на владельца тег `storm.caster`, чтобы от него считалось направление толчка, запускаю `storm:wind/push` для всех целей из тега сущностей `#storm:wind_targets` в радиусе `6` блоков, сразу снимаю тег и вывожу `"Порыв ветра"` в `actionbar`.

```mcfunction
effect give @s minecraft:speed 3 1 true
tag @s add storm.caster
execute as @e[type=#storm:wind_targets,distance=..6] at @s run function storm:wind/push
tag @s remove storm.caster
```

### 4. Пошаговое отбрасывание и замедление (`wind/push.mcfunction`)
- Четыре раза подряд ориентирую цель на ноги кастера (`facing entity @a[tag=storm.caster,...] feet rotated ~ 0`) и вызываю `storm:gust/step` — пошаговый сдвиг проверяет путь перед каждым шагом, чтобы мобы не застревали в стенах.
- После толчка накладываю на цель `minecraft:slowness` II на `2` секунды и спавню вокруг неё `15` частиц `end_rod`.

```mcfunction
execute at @s facing entity @a[tag=storm.caster,limit=1,sort=nearest] feet rotated ~ 0 run function storm:gust/step
effect give @s minecraft:slowness 2 1 true
execute at @s run particle minecraft:end_rod ~ ~1 ~ 0.4 0.6 0.4 0.03 15 force
```

## Результат проверки
- Рецепт `storm:artifact` открывается корректно, Печать ветра крафтится на верстаке из ядра грозы, аметистов и перьев.
- При использовании Печати срабатывает волна частиц и звука, игрок получает ускорение, а цели в радиусе `6` блоков безопасно отталкиваются на 4 шага и замедляются.
- Повторная активация блокируется на `100` тиков с уведомлением в `actionbar`.

<video controls width="640">
  <source src="../pair-04/test.mp4" type="video/mp4">
</video>