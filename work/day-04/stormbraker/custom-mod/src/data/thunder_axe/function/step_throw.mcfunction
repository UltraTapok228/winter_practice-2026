scoreboard players add @s taTimer 1

# Удар о блок -> молния и разворот
execute unless block ^ ^ ^0.8 minecraft:air unless block ^ ^ ^0.8 minecraft:short_grass unless block ^ ^ ^0.8 minecraft:tall_grass run return run function thunder_axe:hit

# Летим вперёд и крутим модель секиры
tp @s ^ ^ ^0.8
execute at @s as @e[type=minecraft:item_display,tag=taVisual,limit=1] rotated as @s run tp @s ~ ~ ~ ~45 0
execute at @s run particle minecraft:electric_spark ~ ~ ~ 0.12 0.12 0.12 0.03 4 force

# Сквозное пробитие: бьёт каждого врага на пути по 1 разу + молния
execute at @s as @e[type=!#thunder_axe:ignore,tag=!taHit,distance=..1.7] at @s run function thunder_axe:pierce_hit

# Макс. дальность (~32 блока) -> финальная молния и возврат
execute if score @s taTimer matches 40.. run function thunder_axe:hit
