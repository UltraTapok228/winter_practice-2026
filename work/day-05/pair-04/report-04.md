# День 05 · Пара 04 · Отчёт

- **Автор:** Глухов Максим
- **Дата:** 21.12.2026
- **Инструменты:** Google Chrome, Manifest V3, HTML, CSS, JavaScript, Chrome Extensions API (`sidePanel`, `activeTab`, `scripting`, `storage`, `tabs`), Groq API (`fetch`)

## Выполненная работа

Разработал с нуля локальное Chrome-расширение **K.I.T.A. — Browser Companion** версии `1.0.0` на базе Manifest V3 в формате боковой панели (Side Panel). Расширение работает полностью автономно без бэкенда и сборщиков: отправляет запросы напрямую в Groq API с локальным ключом пользователя, анализирует открытую вкладку и выделенный текст, рендерит Markdown-разметку, выполняет локальные браузерные действия и сохраняет структурированные заметки с экспортом в `.md`.

### 1. Манифест, фоновый скрипт и иконка (`manifest.json`, `background.js`, `icon.png`)
- Настроил `manifest.json` под Manifest V3: подключил `side_panel` (`sidepanel.html`), `background.service_worker` (`background.js`), иконку `icon.png` и необходимые разрешения:
  - `sidePanel` — работа в боковой панели браузера без закрытия чата при кликах по странице;
  - `activeTab` и `scripting` — чтение DOM и выделения текущей вкладки;
  - `storage` — локальное хранение настроек, истории чата и заметок в `chrome.storage.local`;
  - `host_permissions` (`http://*/*`, `https://*/*`) — чтение новой вкладки при переключении, пока панель открыта.
- В `background.js` настроил `chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true })` на событиях `onInstalled` и `onStartup`, чтобы клик по иконке расширения сразу открывал боковую панель.
- Подготовил иконку расширения (`128×128 px`, PNG с прозрачным фоном) через отдельный локальный HTML-генератор на Canvas.

```json
"side_panel": {
  "default_path": "sidepanel.html"
},
"background": {
  "service_worker": "background.js"
},
"permissions": ["sidePanel", "activeTab", "scripting", "storage"],
"host_permissions": ["http://*/*", "https://*/*"]
```

### 2. Интерфейс боковой панели и стилизация (`sidepanel.html`, `sidepanel.css`)
- Сверстал трёхвкладочный интерфейс («Чат», «Заметки», «Настройки ⚙») в тёмной неоновой теме K.I.T.A. (`#0c0d12`, `#14161f`, акценты `#ff2a4b` и `#00e5ff`).
- Для безопасного первого запуска без зашитого API-ключа добавил верхнюю плашку `#key-banner` с быстрым переходом в настройки и цветовой индикатор статуса `#status-dot`.
- В шапку чата вынес панель контекста `.context-bar`: чекбокс «Учитывать страницу», быстрые кнопки «Сводка страницы», «Разобрать выделение» и кнопку очистки истории.
- Во вкладке настроек добавил форму для `Groq API Key` (`type="password"`), редактируемого ID модели, лимита символов страницы и системного промпта с кнопкой сброса.

```css
.key-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--accent-soft);
  border-bottom: 1px solid rgba(255, 42, 75, 0.35);
}
```

### 3. Чтение текущей страницы и защита от системных вкладок (`sidepanel.js`)
- Реализовал функции `readActiveTabContext()` и `extractPageInTab(maxChars)` через `chrome.tabs.query` и `chrome.scripting.executeScript`.
- Скрипт забирает `document.title`, `location.href`, выделенный фрагмент (`window.getSelection()`) и очищенный текст из `<article>` / `<main>` / `body`: клонирует DOM, удаляет служебные теги (`script`, `style`, `noscript`, `svg`, `iframe`, `nav`, `footer`, `aside`), сохраняет переносы строк на блочных элементах, схлопывает лишние пробелы и обрезает текст по настраиваемому лимиту (по умолчанию `12 000` символов).
- Добавил проверку закрытых страниц (`chrome://`, `edge://`, `about:`, `chrome-extension:`, Chrome Web Store, `.pdf`) и обработку ошибок в `try/catch`, чтобы на системных вкладках выводилось понятное уведомление без ошибок в консоли.
- Реализовал приоритет выделенного текста над полной страницей и экономию токенов: без включённого чекбокса «Учитывать страницу» или нажатия быстрых кнопок текст вкладки в запрос не подмешивается.

```js
const results = await chrome.scripting.executeScript({
  target: { tabId: tab.id },
  func: extractPageInTab,
  args: [limit]
});
```

### 4. Интеграция с Groq API, контекст диалога и браузерные действия (`sidepanel.js`)
- Подключил прямые запросы к `https://api.groq.com/openai/v1/chat/completions` через `fetch` с заголовком `Authorization: Bearer ...`. Ключ, настройки, история чата и заметки сохраняются локально в `chrome.storage.local` и не сбрасываются после закрытия панели.
- В запросы передаётся системный промпт и окно последних сообщений (`MAX_HISTORY_TO_SEND = 12`), при этом тяжёлый текст страницы подмешивается разово только в текущий запрос и не раздувает сохранённую историю.
- Реализовал обработчик локальных действий `handleAgentAction()` по тегу `[ACTION: {...}]` с устойчивым парсингом пробелов и переносов строк внутри JSON:
  - `open_url` — открытие новой вкладки через `chrome.tabs.create`;
  - `save_note` — сохранение структурированной выдержки во вкладку «Заметки» с привязкой к URL текущей страницы;
  - `copy_text` — копирование текста в буфер обмена.

```js
const match = rawReply.match(/\[\s*ACTION\s*:\s*(\{[\s\S]*?\})\s*\]/i);
if (match) {
  const cleanText = rawReply.replace(match[0], "").trim();
  const cmd = JSON.parse(match[1].replace(/\r?\n/g, "\\n"));
}
```

### 5. Безопасный рендер Markdown, заметки и экспорт в `.md` (`sidepanel.js`, `sidepanel.css`)
- Написал собственный парсер `renderMarkdown()` на чистом JS без внешних зависимостей с предварительным экранированием HTML (`escapeHtml`). Поддерживаются заголовки, маркированные и нумерованные списки, жирный текст и курсив, ссылки, инлайн-код, блоки кода ```` ``` ````, цитаты (`blockquote`) и Markdown-таблицы в контейнере с горизонтальной прокруткой `.md-table-wrap`.
- Во вкладке «Заметки» реализовал сохранение выдержек кнопкой «+ Из выделения» и через чат-действия, отображение карточек с Markdown-рендером и ссылкой на источник, удаление отдельных записей.
- Доработал `exportNotesToMarkdown()`: формируется структурированный UTF-8 файл `kita-notes-YYYY-MM-DD.md` с датой экспорта, счётчиком, оглавлением, блоками метаданных (дата и кликабельный источник) и разделителями; после скачивания ссылка освобождается через `URL.revokeObjectURL`.

```js
const blob = new Blob([fullMd], { type: "text/markdown;charset=utf-8" });
const url = URL.createObjectURL(blob);
const a = document.createElement("a");
a.href = url;
a.download = `kita-notes-${dateStamp}.md`;
a.click();
URL.revokeObjectURL(url);
```

## Результат
- Расширение `K.I.T.A. — Browser Companion` (`1.0.0`) успешно загружается в Chrome как распакованное, при первом запуске без ключа показывает плашку настроек без ошибок в `Console` и не содержит секретов в исходном коде (готово к публикации в учебном репозитории и передаче на проверку одногруппнику).
- Проверены основные сценарии: обычный диалог с сохранением контекста, сводка открытой вкладки, приоритетный разбор выделенного фрагмента, защита на системных страницах `chrome://`, корректный рендер Markdown (включая списки, код, цитаты и таблицы), браузерные действия и экспорт заметок в `kita-notes-YYYY-MM-DD.md`.

## Пример сводки страницы
![alt text](sreens/summar.png)

## Пример сделанной заметки
![alt text](sreens/notes.png)