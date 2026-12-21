execute if score @s taCd matches 1.. run return run title @s actionbar {"text":"Гром-секира перезаряжается","color":"red"}
execute if entity @e[type=minecraft:marker,tag=taProj] run return run title @s actionbar {"text":"Секира ещё в полёте","color":"yellow"}

# Очищаем метки пробития перед новым броском
tag @e[tag=taHit] remove taHit

# Shift + ПКМ -> 3 круга вокруг игрока, обычный ПКМ -> пробивной бросок
execute if predicate {condition:"minecraft:entity_properties",entity:"this",predicate:{type_specific:{type:"minecraft:player",input:{sneak:true}}}} run return run function thunder_axe:orbit
function thunder_axe:throw
