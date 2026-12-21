scoreboard players set @s taCd 80

# Маркер — центр вращения на игроке, модель летает по радиусу 4 блока
summon minecraft:marker ~ ~1 ~ {Tags:["taProj","taOrbit"]}
execute rotated as @s run tp @e[type=minecraft:marker,tag=taOrbit,limit=1,sort=nearest] ~ ~1 ~ ~ 0
summon minecraft:item_display ~ ~1 ~ {Tags:["taVisual"],teleport_duration:1,brightness:{block:15,sky:15},transformation:{left_rotation:[0.7071f,0.0f,0.0f,0.7071f],right_rotation:[0.0f,0.0f,0.0f,1.0f],scale:[1.45f,1.45f,1.45f],translation:[0.0f,0.0f,0.0f]},item:{id:"minecraft:carrot_on_a_stick",count:1,components:{"minecraft:item_model":"thunder_axe:storm_braker"}}}

scoreboard players set @e[type=minecraft:marker,tag=taOrbit,limit=1,sort=nearest] taAngle 0
scoreboard players set @e[type=minecraft:marker,tag=taOrbit,limit=1,sort=nearest] taTimer 0
playsound minecraft:entity.breeze.wind_burst player @s ~ ~ ~ 1.0 0.9
title @s actionbar {"text":"⚡ Грозовой вихрь (3 круга)","color":"gold"}
