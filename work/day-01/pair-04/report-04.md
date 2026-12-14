# Зимняя академия · 3 курс · День 01 · Пара 04

**Результат проверки**  
Подтверждено в Realtime

**Репозиторий сайта на GitHub**  
https://github.com/UltraTapok228/Google-Analytics-winter-practice.git

**Production URL**  
https://google-analytics-winter-practice.vercel.app/

**Ссылка Telegram с метками**  
https://google-analytics-winter-practice.vercel.app/?utm_source=telegram&utm_medium=social&utm_campaign=winter_post

**Ссылка VK с метками**  
https://google-analytics-winter-practice.vercel.app/?utm_source=vk&utm_medium=social&utm_campaign=winter_post

**Проверка трёх файлов и ID**  
Код тега Google (gtag.js) с идентификатором G-878G1S4TQJ добавлен сразу после открывающего тега <head> во все три HTML-файла проекта: index.html, about.html и contacts.html. В потоке GA4 Lab ресурса Winter Post указан Production URL (google-analytics-winter-practice.vercel.app), а Measurement ID G-878G1S4TQJ в настройках потока полностью совпадает с идентификатором в теге script и строкой gtag('config', 'G-878G1S4TQJ') на всех страницах.

**Что увидели в Realtime? Какие подтверждения отсутствуют?**  
В отчёте «Обзор в режиме реального времени» (Realtime overview) ресурса Winter Post зафиксированы активные пользователи (2 за последние 30 минут), просмотры всех трёх страниц (Home — GA4 Lab, About — GA4 Lab, Contacts — GA4 Lab) и события page_view, scroll, user_engagement, first_visit и session_start. В Network (в режиме инкогнито с Keep log) при переходе по всем трём страницам подтверждена загрузка скрипта js?id=G-878G1S4TQJ (статус 200) и отправка запросов collect с параметром tid=G-878G1S4TQJ (статус 204). Отсутствует подтверждение записи данных в стандартные отчёты привлечения трафика (Источники трафика с разбивкой по UTM-меткам telegram/vk), так как сводные отчёты GA4 формируются с задержкой до 24–48 часов.

**Что показала проверка? Если нашли ошибку, как изменился результат после исправления?**  
Проверка подтвердила корректную работу деплоя на Vercel и приём данных в GA4 с трёх страниц сайта. В ходе установки тега в HTML-файлы была замечена и исправлена техническая неточность: при первом копировании в атрибуте src тега script обрезался путь до библиотеки (/gtag/js?id=G-878G1S4TQJ). После восстановления полного адреса скрипта в index.html, about.html и contacts.html и повторного деплоя в Vercel тег начал корректно загружаться со статусом 200 и передавать события page_view со статусом 204 в Google Analytics 4.
