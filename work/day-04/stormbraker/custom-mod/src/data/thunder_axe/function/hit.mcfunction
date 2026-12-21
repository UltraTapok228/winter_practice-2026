tag @s add taBack
execute at @s run summon minecraft:lightning_bolt ~ ~ ~
execute at @s run particle minecraft:flash ~ ~ ~ 0 0 0 0 1 force
execute at @s run particle minecraft:electric_spark ~ ~ ~ 0.6 0.4 0.6 0.15 35 force
execute at @s as @e[type=!#thunder_axe:ignore,distance=..3.5] run damage @s 14 minecraft:player_attack by @p
