# День 05 · Пара 03 · Отчёт

- **Автор:** Глухов Максим
- **Дата:** 21.12.2026
- **Инструменты:** Google Chrome, Manifest V3, HTML, CSS, JavaScript, Chrome Extensions API (`storage`, `activeTab`, `scripting`)

## Выполненная работа

Доработал Chrome-расширение «Цитатник» с прототипа `0.1.0` до рабочей версии `1.0.0`: подключил локальное хранение цитат, захват выделенного текста вместе с заголовком активной вкладки, поиск, избранное, удаление записей и экспорт отфильтрованного списка в `.txt`.

### 1. Манифест и разрешения (`manifest.json`)
- Обновил версию до `1.0.0` и описание под новый функционал локального сохранения фразы и названия страницы.
- Добавил минимально необходимые разрешения:
  - `storage` — хранение цитат в `chrome.storage.local`;
  - `activeTab` и `scripting` — временный доступ к текущей вкладке по клику пользователя для чтения выделенного текста.

```json
"version": "1.0.0",
"permissions": [
  "storage",
  "activeTab",
  "scripting"
]
```

### 2. Интерфейс и компактная вёрстка (`popup.html`, `popup.css`)
- В `popup.html` добавил кнопку `#take` («Взять выделение со страницы»), поле источника `#source` (`maxlength="100"`) и блок фильтров `.filters`: строку поиска `#find` (`type="search"`), переключатель `#stars` с `aria-pressed="false"` и кнопку выгрузки `#export` («Скачать TXT»).
- В `popup.css` сверстал `.filters` на двухколоночном Grid (поиск на всю ширину `grid-column: 1 / -1`), добавил активное состояние `button[aria-pressed=true]` с подсветкой `#d2ff79`, отступы между кнопками внутри карточек и прокрутку списка `#list` (`max-height: 192px; overflow-y: auto`).
- Уменьшил вертикальные отступы и размер шрифта заголовка (`header: 20px`), чтобы расширенный интерфейс без перегрузки помещался в popup шириной `350px`.

```css
.filters { display: grid; grid-template-columns: 1fr 1fr; gap: 6px }
.filters input { grid-column: 1 / -1 }
button[aria-pressed=true] { background: #d2ff79; color: #242046 }
#list { max-height: 192px; overflow-y: auto }
```

### 3. Локальное хранилище и сохранение записей (`popup.js`)
- Вынес работу с `chrome.storage.local` в асинхронные функции `read()` (ключ `notes` со значением по умолчанию `[]`) и `change(notes, message)` (запись, перерисовка и вывод статуса). При открытии popup сразу подгружается сохранённый список через `read().then(render)`.
- При сохранении формируется запись с уникальным `id` (`crypto.randomUUID()`), обрезанным текстом и источником (если поле пустое — `"Без источника"`).
- Добавил проверку на дубликаты по совпадению пары `text` и `source` (`"Такая цитата уже есть"`), сброс активных фильтров после успешного сохранения и добавление новой цитаты в начало списка (`[note, ...all]`). Операции чтения/записи обёрнуты в `try/catch` с понятными сообщениями в `#status`.

```js
async function read() {
  const data = await chrome.storage.local.get({ notes: [] });
  return data.notes;
}

async function change(notes, message) {
  await chrome.storage.local.set({ notes });
  render(notes);
  say(message);
}
```

### 4. Захват выделения со страницы (`popup.js`)
- По клику на `#take` выполняется `chrome.tabs.query({ active: true, currentWindow: true })`, после чего `chrome.scripting.executeScript` забирает `window.getSelection().toString().trim()` и `document.title` с текущей вкладки.
- Обработаны крайние случаи: пустое выделение (`"Сначала выделите текст на странице"`), превышение лимита `400` знаков (`"Выберите фрагмент до 400 знаков"`) и закрытые страницы браузера (`"Нет доступа к странице. Вставьте текст вручную"`). Заголовок страницы обрезается до `100` символов (`title.slice(0, 100)`).

```js
const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
const [answer] = await chrome.scripting.executeScript({
  target: { tabId: tab.id },
  func: () => ({
    text: window.getSelection().toString().trim(),
    title: document.title
  })
});
```

### 5. Карточки, фильтры, избранное и выгрузка в TXT (`popup.js`)
- В `render(all)` список пересобирается через `replaceChildren()` и DOM-методы (`createElement`, `textContent`) без `innerHTML`. Счётчик выводится в формате `shown из total`; если записи есть, но фильтры всё отсеяли, показывается `"Нет совпадений. Проверьте фильтры"`.
- У каждой карточки есть кнопки «☆ В избранное» / «★ Убрать» (переключение флага `star` и `aria-pressed`) и «Удалить». Оба обработчика заново читают актуальный список из `chrome.storage.local` перед обновлением, чтобы не перезаписать свежие изменения.
- Функция `visible()` фильтрует кэшированный массив `library` по подстроке в `text` и `source` (без учёта регистра) и флагу `favoritesOnly`.
- Кнопка `#export` выгружает только текущую выборку `visible()` в UTF-8 `Blob` и скачивает файл `quotes.txt` (формат: цитата + перевод строки + `— источник`, записи разделены пустой строкой). Через `5000` мс вызывается `URL.revokeObjectURL`.

```js
function visible() {
  const query = el("find").value.trim().toLowerCase();
  return library.filter(note => {
    const line = (note.text + " " + note.source).toLowerCase();
    return line.includes(query) && (!favoritesOnly || note.star);
  });
}

const file = new Blob([text], { type: "text/plain;charset=utf-8" });
const a = document.createElement("a");
a.href = URL.createObjectURL(file);
a.download = "quotes.txt";
a.click();
setTimeout(() => URL.revokeObjectURL(a.href), 5000);
```

## Результат
- Версия `1.0.0` хранит цитаты локально между закрытиями окна, подтягивает выделенный текст и заголовок страницы с проверками длины и доступа, не допускает дубликатов и безопасно рендерит карточки.
- Работают мгновенный поиск по тексту и источнику, фильтр избранного с обновлением счётчика `X из Y`, удаление и переключение отметок с перечитыванием хранилища.
- Экспорт формирует `quotes.txt` в кодировке UTF-8 строго из видимых по текущим фильтрам записей (при пустой выборке выводится предупреждение).

![alt text](sreens/image.png)