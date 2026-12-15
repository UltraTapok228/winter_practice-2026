# День 2 · От комментария до заявки · Пара 3 · 3 курс РПО

## Какой пост вы подготовили, что запускает правило и какие ответы вы получили?

Подготовил макет поста с обложкой backend-guide.png и подписью: «Хотите чек-лист «Как начать изучать backend»? Напишите ГАЙД в комментариях — получите ссылку в Direct.» Сценарий автоматизации (IG · Backend Guide · Reel 01) запускается по комментарию с ключевым словом ГАЙД. Ожидаемые ответы по схеме:
— Public Reply (под постом): «Проверьте Direct — там будет ссылка на материал.»
— Private Reply (в Direct): «Привет! Вот чек-лист «Как начать изучать backend». Нажмите «Получить материал», чтобы открыть его на сайте.» + кнопка «Получить материал» (Open Website) со ссылкой https://google-analytics-winter-practice.vercel.app/guide.html?utm_source=instagram&utm_medium=social&utm_campaign=backend_guide&utm_content=reel01 .

Так как доступа к Instagram и ManyChat нет, приложены макет поста, тексты и схема сценария; итоговую ссылку открыл вручную в браузере, перешёл по кнопке «Перейти к заявке →» и отправил тестовую заявку (REQ-D2D4AC6E-A759-4924-9A7D-AF3550FF67F1, направление backend), которая успешно записалась на лист leads.

## Какие метки дошли до формы и какие попали в реестр?

— utm_source: на guide.html = instagram → в URL и скрытом поле формы contacts.html = instagram → в таблице leads = instagram.
— utm_medium: на guide.html = social → в URL и скрытом поле формы contacts.html = social → в таблице leads = social.
— utm_campaign: на guide.html = backend_guide → в URL и скрытом поле формы contacts.html = backend_guide → в таблице leads = backend_guide.
— utm_content: на guide.html = reel01 → в URL contacts.html = reel01 (guide.js перенёс все четыре метки) → в скрытых полях формы contacts.html и в таблице leads поля/столбца нет, поэтому метка utm_content не попала в реестр (потерялась при отправке и записи в Code.gs).

## Что подтверждают ваши файлы и что осталось проверить?

Приложенные файлы (макет поста backend-guide.png, схема сценария manychat-scheme.png, обновлённый messages.md и снимок строки REQ-D2D4AC6E-A759-4924-9A7D-AF3550FF67F1 в таблице leads) подтверждают, что страница guide.html опубликована, скрипт guide.js сохраняет все 4 UTM-метки при переходе на contacts.html, а приёмник Apps Script корректно записывает заявку с тремя метками (instagram / social / backend_guide) и направлением backend.
Осталось проверить: реальную публикацию поста в Instagram, срабатывание триггера по комментарию «ГАЙД» в ManyChat и доставку ответов (Public Reply и Private Reply с кнопкой в Direct) — эти этапы не проверялись из-за отсутствия доступа к Instagram и ManyChat; также при необходимости нужно добавить скрытое поле и столбец utm_content в форму и Code.gs, чтобы четвёртая метка не терялась.