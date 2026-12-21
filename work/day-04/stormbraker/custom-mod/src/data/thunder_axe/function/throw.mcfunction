scoreboard players set @s taCd 40

# Маркер задаёт траекторию, item_display — вращающуюся модель
execute anchored eyes positioned ^ ^ ^0.8 run summon minecraft:marker ~ ~ ~ {Tags:["taProj","taThrow"]}
execute anchored eyes positioned ^ ^ ^0.8 rotated as @s run tp @e[type=minecraft:marker,tag=taThrow,limit=1,sort=nearest] ~ ~ ~ ~ ~
execute anchored eyes positioned ^ ^ ^0.8 run summon minecraft:item_display ~ ~ ~ {Tags:["taVisual"],teleport_duration:1,brightness:{block:15,sky:15},transformation:{left_rotation:[0.7071f,0.0f,0.0f,0.7071f],right_rotation:[0.0f,0.0f,0.0f,1.0f],scale:[1.35f,1.35f,1.35f],translation:[0.0f,0.0f,0.0f]},item:{id:"minecraft:carrot_on_a_stick",count:1,components:{"minecraft:item_model":"thunder_axe:storm_braker"}}}

scoreboard players set @e[type=minecraft:marker,tag=taThrow,limit=1,sort=nearest] taTimer 0
playsound minecraft:item.trident.throw player @s ~ ~ ~ 1.0 0.85
title @s actionbar {"text":"⚡ Пробивной бросок","color":"aqua"}
