# Поимка в руку
execute if entity @p[distance=..1.8] run playsound minecraft:item.trident.return player @p ~ ~ ~ 0.9 1.2
execute if entity @p[distance=..1.8] run tag @e[tag=taHit] remove taHit
execute if entity @p[distance=..1.8] run kill @e[type=minecraft:item_display,tag=taVisual]
execute if entity @p[distance=..1.8] run return run kill @s

# Полёт обратно к игроку с вращением
execute facing entity @p eyes run tp @s ^ ^ ^1.2
execute at @s as @e[type=minecraft:item_display,tag=taVisual,limit=1] rotated as @s run tp @s ~ ~ ~ ~50 0
execute at @s run particle minecraft:end_rod ~ ~ ~ 0.06 0.06 0.06 0.01 2 force
