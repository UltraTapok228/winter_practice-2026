# Перезарядка
scoreboard players remove @a[scores={taCd=1..}] taCd 1

# Отслеживаем ПКМ с Гром-секирой в основной руке
execute as @a[scores={taUse=1..}] at @s if items entity @s weapon.mainhand minecraft:carrot_on_a_stick[minecraft:custom_data~{thunder_axe:1b}] run function thunder_axe:use
scoreboard players reset @a[scores={taUse=1..}] taUse

# Тик активных атак
execute as @e[type=minecraft:marker,tag=taThrow,tag=!taBack] at @s run function thunder_axe:step_throw
execute as @e[type=minecraft:marker,tag=taOrbit,tag=!taBack] at @s run function thunder_axe:step_orbit
execute as @e[type=minecraft:marker,tag=taBack] at @s run function thunder_axe:return
