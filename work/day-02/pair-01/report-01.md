# День 2 · Что фиксирует форма · Пара 1 · 3 курс РПО

## Какие действия вы выполнили и на каких данных?

Проверил учебный сайт https://google-analytics-winter-practice.vercel.app (поток GA4 G-878G1S4TQJ) в режиме отладки через Tag Assistant и GA4 DebugView. На главной странице (index.html) добавил внешнюю ссылку на GitHub, ссылку на скачивание assets/analytics-guide.pdf и кнопку «Посмотреть программу» (#program-cta). На странице контактов (contacts.html) обновил форму (#lead-form с полями «Имя» и «Email»). В js/script.js настроил отправку событий cta_click и generate_lead, закоммитил и запушил изменения на Vercel, после чего протестировал действия во вкладке отладки.

## Что показали три проверки и какие параметры пришли?

1. Действие: скачивание файла «Скачать материал» (assets/analytics-guide.pdf) | Ожидаемое: file_download | Фактическое: file_download | Параметры: file_name: analytics-guide.pdf, file_extension: pdf.

2. Действие: клик по кнопке «Посмотреть программу» | Ожидаемое: cta_click | Фактическое: cta_click | Параметры: button_name: program, page_section: hero.

3. Действие: заполнение и отправка формы «Отправить заявку» на contacts.html | Ожидаемое: generate_lead | Фактическое: form_start и generate_lead | Параметры: lead_source: contact_form.

## Что подтверждают ваши файлы и что осталось проверить?

Скриншоты Tag Assistant и GA4 DebugView подтверждают, что Google Tag (G-878G1S4TQJ) корректно работает на опубликованном сайте, автоматические события Enhanced Measurement (scroll, click, file_download, form_start) и кастомные события (cta_click, generate_lead) приходят с нужными параметрами. Осталось проверить: реальное сохранение заявок на сервере, так как сейчас generate_lead фиксирует только факт отправки формы в браузере (попытку), а не успешную запись данных на бэкенде.