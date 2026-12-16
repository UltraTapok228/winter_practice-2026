# День 03 · Пара 01 · Отчёт

- **Автор:** Глухов Максим
- **Дата:** 16.12.2026
- **Инструмент:** Godot 4 (GDScript)

## Выполненная работа

Собрал базовую 2D-сцену с управляемым персонажем (вид сверху), пиксельной графикой, камерой, хитбоксом и координатной сеткой.

### 1. Инициализация сцены и управление (`_ready`)
- Программно привязал клавиши **WASD** (`KEY_A`, `KEY_D`, `KEY_W`, `KEY_S`) к действиям `ui_left`, `ui_right`, `ui_up`, `ui_down` в `InputMap`.
- Настроил пиксельный рендер (`TEXTURE_FILTER_NEAREST`), подключил спрайтшит `res://guard.png` (`hframes = 2`) и перевёл `CharacterBody2D` в режим свободного движения без гравитации (`MOTION_MODE_FLOATING`).
- Из кода добавил дочерние узлы персонажу: камеру `Camera2D` с 4-кратным зумом (`zoom = Vector2(4, 4)`) и коллизию `CollisionShape2D` (`RectangleShape2D` `10×10`).

```gdscript
var ev := InputEventKey.new()
ev.physical_keycode = keys[action]
InputMap.action_add_event(action, ev)

texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
hero.texture = preload("res://guard.png")
hero.hframes = 2
player.motion_mode = CharacterBody2D.MOTION_MODE_FLOATING
```

### 2. Координатная сетка (`_draw`)
- Отрисовал фоновую сетку с шагом `16` пикселей в диапазоне `-640..640` по обеим осям цветом `#697583` для визуального контроля масштаба и перемещения.

```gdscript
for i in range(-40, 41):
	draw_line(Vector2(i*16,-640), Vector2(i*16,640), Color("#697583"))
	draw_line(Vector2(-640,i*16), Vector2(640,i*16), Color("#697583"))
```

### 3. Движение и анимация (`_physics_process`)
- Движение в 8 направлениях реализовал через `Input.get_vector(...)` со скоростью `64.0` px/s и `move_and_slide()` (без ускорения по диагонали).
- Добавил отражение спрайта при повороте влево (`hero.flip_h = direction.x < 0`) и покадровую анимацию шага (`int(steps) % 2`), которая сбрасывается на кадр `0` при остановке.

```gdscript
var direction := Input.get_vector("ui_left", "ui_right", "ui_up", "ui_down")
player.velocity = direction * 64.0
player.move_and_slide()
if direction.x != 0:
	hero.flip_h = direction.x < 0
steps += delta * 7.0
hero.frame = 0 if player.velocity.is_zero_approx() else int(steps) % 2
```

## Результат проверки
- Персонаж плавно двигается по WASD и стрелкам, камера следует за ним с зумом `4x`.
- Спрайт отображается чётко без мыла, поворачивается по направлению движения и анимируется только на ходу.
- Коллизия и сетка `16×16` работают корректно.