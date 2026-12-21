scoreboard players add @s taAngle 18
scoreboard players add @s taTimer 1

# Держим центр на игроке и поворачиваем орбиту на 18° за тик
execute positioned as @p rotated as @s run tp @s ~ ~1 ~ ~18 0

# Ставим секиру на радиус 4 блока и вращаем её вокруг своей оси
execute at @s positioned ^ ^ ^4.0 as @e[type=minecraft:item_display,tag=taVisual,limit=1] rotated as @s run tp @s ~ ~ ~ ~50 0

# Частицы по траектории секиры
execute at @e[type=minecraft:item_display,tag=taVisual,limit=1] run particle minecraft:electric_spark ~ ~ ~ 0.2 0.2 0.2 0.04 5 force
execute at @e[type=minecraft:item_display,tag=taVisual,limit=1] run particle minecraft:end_rod ~ ~ ~ 0.08 0.08 0.08 0.01 2 force

# Молния каждые 5 тиков независимо от наличия врагов
execute if score @s taTimer matches 5.. at @e[type=minecraft:item_display,tag=taVisual,limit=1] run summon minecraft:lightning_bolt ~ ~ ~
execute if score @s taTimer matches 5.. run scoreboard players set @s taTimer 0

# Урон врагам под лезвием
execute at @e[type=minecraft:item_display,tag=taVisual,limit=1] as @e[type=!#thunder_axe:ignore,distance=..2.2] run damage @s 8 minecraft:player_attack by @p

# 3 полных круга (1080°) -> возврат из текущей точки секиры
execute if score @s taAngle matches 1080.. run tp @s @e[type=minecraft:item_display,tag=taVisual,limit=1]
execute if score @s taAngle matches 1080.. run tag @s add taBack
