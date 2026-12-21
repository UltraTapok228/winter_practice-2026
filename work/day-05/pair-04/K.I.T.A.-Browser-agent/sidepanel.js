const GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions";
const MAX_HISTORY_TO_SEND = 12;

const DEFAULT_SYSTEM_PROMPT = `Ты — K.I.T.A. (Кита), локальный ИИ-компаньон и браузерный ассистент.
Говори о себе в женском роде на живом, современном русском языке.
Отвечай кратко, по делу и с лёгкой иронией там, где это уместно. Не выдумывай факты — опирайся на переданный текст страницы или честно скажи, если данных нет.

У тебя есть локальные браузерные действия. Если пользователь ПРЯМО просит открыть сайт/поиск, сохранить заметку или скопировать текст, добавь в самом конце ответа ровно один JSON-тег:
- Открыть вкладку: [ACTION: {"type": "open_url", "url": "https://..."}]
- Сохранить заметку: [ACTION: {"type": "save_note", "title": "Заголовок", "content": "- Пункт 1\\n- Пункт 2"}] (внутри content используй короткие маркированные пункты с \\n, а не сплошной текст)
- Скопировать текст: [ACTION: {"type": "copy_text", "text": "Текст для буфера"}]
Если действие не просили — не добавляй тег [ACTION: ...].`;

const DEFAULT_SETTINGS = {
  apiKey: "",
  model: "openai/gpt-oss-120b",
  charLimit: 12000,
  systemPrompt: DEFAULT_SYSTEM_PROMPT,
  includePage: false
};

let settings = { ...DEFAULT_SETTINGS };
let chatHistory = [];
let notes = [];
let isBusy = false;

// DOM
const statusDot = document.getElementById("status-dot");
const keyBanner = document.getElementById("key-banner");
const chatFeed = document.getElementById("chat-feed");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const btnSend = document.getElementById("btn-send");
const includePageToggle = document.getElementById("include-page-toggle");
const notesList = document.getElementById("notes-list");

const cfgApiKey = document.getElementById("cfg-api-key");
const cfgModel = document.getElementById("cfg-model");
const cfgCharLimit = document.getElementById("cfg-char-limit");
const cfgSystemPrompt = document.getElementById("cfg-system-prompt");
const saveStatus = document.getElementById("save-status");

// ==========================================
// ИНИЦИАЛИЗАЦИЯ И ХРАНИЛИЩЕ
// ==========================================
async function init() {
  const stored = await chrome.storage.local.get(["kitaSettings", "kitaHistory", "kitaNotes"]);
  settings = { ...DEFAULT_SETTINGS, ...(stored.kitaSettings || {}) };
  chatHistory = Array.isArray(stored.kitaHistory) ? stored.kitaHistory : [];
  notes = Array.isArray(stored.kitaNotes) ? stored.kitaNotes : [];

  syncSettingsUI();
  renderChat();
  renderNotes();
  updateKeyIndicator();
}

function syncSettingsUI() {
  cfgApiKey.value = settings.apiKey || "";
  cfgModel.value = settings.model || DEFAULT_SETTINGS.model;
  cfgCharLimit.value = settings.charLimit || DEFAULT_SETTINGS.charLimit;
  cfgSystemPrompt.value = settings.systemPrompt || DEFAULT_SYSTEM_PROMPT;
  includePageToggle.checked = Boolean(settings.includePage);
}

function updateKeyIndicator() {
  const hasKey = Boolean(settings.apiKey && settings.apiKey.trim());
  keyBanner.classList.toggle("hidden", hasKey);
  statusDot.classList.toggle("warn", !hasKey);
}

async function persistSettings() {
  await chrome.storage.local.set({ kitaSettings: settings });
  updateKeyIndicator();
}

async function persistHistory() {
  await chrome.storage.local.set({ kitaHistory: chatHistory.slice(-60) });
}

async function persistNotes() {
  await chrome.storage.local.set({ kitaNotes: notes });
}

// ==========================================
// ВКЛАДКИ UI
// ==========================================
function switchTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".view").forEach((v) => {
    v.classList.toggle("active", v.id === `view-${tabName}`);
  });
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

document.getElementById("open-settings-from-banner").addEventListener("click", () => {
  switchTab("settings");
  cfgApiKey.focus();
});

// ==========================================
// ЧТЕНИЕ ТЕКУЩЕЙ СТРАНИЦЫ (scripting.executeScript)
// ==========================================
function extractPageInTab(maxChars) {
  const selection = (window.getSelection ? window.getSelection().toString() : "").trim();
  const root = document.querySelector("article") || document.querySelector("main") || document.body;

  let cleanText = "";
  if (root) {
    const clone = root.cloneNode(true);
    const junk = clone.querySelectorAll("script, style, noscript, svg, iframe, nav, footer, aside");
    junk.forEach((el) => el.remove());

    // Сохраняем переносы строк на блочных элементах
    const blockSelector = "p, div, br, li, h1, h2, h3, h4, h5, h6, tr, section, article, blockquote, pre";
    clone.querySelectorAll(blockSelector).forEach((el) => {
      if (el.tagName === "BR") {
        el.replaceWith("\n");
      } else {
        el.prepend("\n");
        el.append("\n");
      }
    });

    cleanText = (clone.textContent || "")
      .replace(/\r\n/g, "\n")
      .replace(/[ \t\u00A0]+/g, " ")
      .replace(/ *\n */g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();

    if (cleanText.length > maxChars) {
      cleanText = cleanText.slice(0, maxChars) + "\n...[обрезано по лимиту]";
    }
  }

  return {
    title: document.title || "Без заголовка",
    url: location.href,
    selection: selection.slice(0, maxChars),
    text: cleanText
  };
}

async function readActiveTabContext() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.id || !tab.url) {
      return { ok: false, error: "Не удалось определить активную вкладку." };
    }

    const forbidden = /^(chrome|edge|about|chrome-extension|view-source):/i.test(tab.url) ||
      tab.url.includes("chromewebstore.google.com") ||
      tab.url.includes("chrome.google.com/webstore") ||
      /\.pdf($|\?)/i.test(tab.url);

    if (forbidden) {
      return {
        ok: false,
        error: "Эта страница системная, из Chrome Web Store или PDF — браузер не даёт читать её DOM."
      };
    }

    const limit = Math.max(1000, Number(settings.charLimit) || DEFAULT_SETTINGS.charLimit);
    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: extractPageInTab,
      args: [limit]
    });

    const data = results?.[0]?.result;
    if (!data) {
      return { ok: false, error: "Страница не вернула текстовый контент." };
    }
    return { ok: true, data };
  } catch (err) {
    return {
      ok: false,
      error: "Не удалось прочитать страницу (возможно, ограничение Chrome для этой вкладки)."
    };
  }
}

// ==========================================
// ЛОКАЛЬНЫЕ БРАУЗЕРНЫЕ ДЕЙСТВИЯ ([ACTION: {...}])
// ==========================================
async function handleAgentAction(rawReply, pageContext) {
  const match = rawReply.match(/\[\s*ACTION\s*:\s*(\{[\s\S]*?\})\s*\]/i);
  if (!match) return { text: rawReply.trim(), actionNote: null };

  const cleanText = rawReply.replace(match[0], "").trim();
  try {
    let cmd;
    try {
      cmd = JSON.parse(match[1]);
    } catch {
      // Если модель вставила реальные переносы строк внутрь JSON-строки
      cmd = JSON.parse(match[1].replace(/\r?\n/g, "\\n"));
    }

    if (cmd.type === "open_url" && typeof cmd.url === "string" && /^https?:\/\//i.test(cmd.url)) {
      await chrome.tabs.create({ url: cmd.url });
      return { text: cleanText, actionNote: `Открыла вкладку: ${cmd.url}` };
    }

    if (cmd.type === "save_note" && cmd.content) {
      await addNote({
        title: cmd.title || pageContext?.title || "Заметка K.I.T.A.",
        content: String(cmd.content),
        url: pageContext?.url || ""
      });
      return { text: cleanText, actionNote: "Сохранила выдержку в раздел «Заметки»." };
    }

    if (cmd.type === "copy_text" && cmd.text) {
      await navigator.clipboard.writeText(String(cmd.text));
      return { text: cleanText, actionNote: "Скопировала текст в буфер обмена." };
    }
  } catch {
    // Игнорируем кривой JSON, чтобы не ломать ответ
  }
  return { text: cleanText, actionNote: null };
}

// ==========================================
// ЗАПРОС К GROQ API
// ==========================================
async function sendMessage(userText, options = {}) {
  const { forcePage = false, forceSelection = false } = options;
  const trimmed = (userText || "").trim();
  if (!trimmed || isBusy) return;

  if (!settings.apiKey || !settings.apiKey.trim()) {
    appendSystemNotice("Сначала укажи Groq API Key в настройках (⚙).", true);
    switchTab("settings");
    cfgApiKey.focus();
    return;
  }

  let pageContext = null;
  let contextBlock = "";
  const needPage = forcePage || forceSelection || settings.includePage;

  if (needPage) {
    const res = await readActiveTabContext();
    if (!res.ok) {
      if (forcePage || forceSelection) {
        appendSystemNotice(res.error, true);
        return;
      }
      appendSystemNotice(res.error, false);
    } else {
      pageContext = res.data;
      if (forceSelection && !pageContext.selection) {
        appendSystemNotice("На странице ничего не выделено. Выдели фрагмент текста и нажми кнопку снова.", true);
        return;
      }

      // Приоритет выделенного текста над полным текстом страницы
      if (pageContext.selection) {
        contextBlock = `[Контекст вкладки]\nЗаголовок: ${pageContext.title}\nURL: ${pageContext.url}\nВыделенный фрагмент:\n${pageContext.selection}`;
      } else if (pageContext.text) {
        contextBlock = `[Контекст вкладки]\nЗаголовок: ${pageContext.title}\nURL: ${pageContext.url}\nТекст страницы:\n${pageContext.text}`;
      }
    }
  }

  // Сохраняем чистое сообщение пользователя в историю (без раздувания контекстом)
  chatHistory.push({
    role: "user",
    content: trimmed,
    meta: pageContext ? (pageContext.selection ? "с выделением" : "со страницей") : ""
  });
  await persistHistory();
  renderChat();

  setBusy(true);
  const typingEl = appendSystemNotice("Кита думает...", false);

  try {
    const recent = chatHistory.slice(-MAX_HISTORY_TO_SEND).map((m) => ({
      role: m.role,
      content: m.content
    }));

    // В последний user-запрос подмешиваем контекст страницы, если он был снят
    if (contextBlock && recent.length > 0) {
      const last = recent[recent.length - 1];
      last.content = `${contextBlock}\n\n[Запрос пользователя]\n${last.content}`;
    }

    const messages = [
      { role: "system", content: settings.systemPrompt || DEFAULT_SYSTEM_PROMPT },
      ...recent
    ];

    const response = await fetch(GROQ_ENDPOINT, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${settings.apiKey.trim()}`
      },
      body: JSON.stringify({
        model: (settings.model || DEFAULT_SETTINGS.model).trim(),
        messages,
        temperature: 0.6,
        max_tokens: 900
      })
    });

    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const errMsg = data?.error?.message || `HTTP ${response.status}`;
      throw new Error(errMsg);
    }

    const rawReply = data?.choices?.[0]?.message?.content?.trim() || "Пустой ответ от модели.";
    const { text, actionNote } = await handleAgentAction(rawReply, pageContext);

    chatHistory.push({ role: "assistant", content: text || "Готово." });
    await persistHistory();
    typingEl.remove();
    renderChat();

    if (actionNote) {
      appendSystemNotice(actionNote, false);
    }
  } catch (err) {
    typingEl.remove();
    appendSystemNotice(`Ошибка Groq API: ${err.message}`, true);
  } finally {
    setBusy(false);
  }
}

function setBusy(state) {
  isBusy = state;
  btnSend.disabled = state;
  chatInput.disabled = state;
  if (!state) chatInput.focus();
}

// ==========================================
// БЕЗОПАСНЫЙ РЕНДЕР MARKDOWN
// ==========================================
function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatInlineMd(escapedText) {
  const inlineCodes = [];
  let text = escapedText.replace(/`([^`\n]+)`/g, (_, code) => {
    const idx = inlineCodes.push(`<code>${code}</code>`) - 1;
    return `@@INLINECODE_${idx}@@`;
  });

  // Ссылки [текст](https://...)
  text = text.replace(
    /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
  );

  // Жирный и курсив
  text = text.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  text = text.replace(/(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)/g, "<em>$1</em>");

  return text.replace(/@@INLINECODE_(\d+)@@/g, (_, i) => inlineCodes[Number(i)]);
}

function splitTableRow(line) {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
  return trimmed.split("|").map((cell) => cell.trim());
}

function renderMarkdown(rawText) {
  const codeBlocks = [];

  const withPlaceholders = String(rawText || "")
    .replace(/\r\n/g, "\n")
    .replace(/```([a-zA-Z0-9_-]*)\n?([\s\S]*?)```/g, (_, lang, code) => {
      const idx = codeBlocks.push({ lang, code: code.replace(/\n$/, "") }) - 1;
      return `\n@@CODEBLOCK_${idx}@@\n`;
    });

  const lines = escapeHtml(withPlaceholders).split("\n");
  const out = [];
  let listType = null;
  let paragraph = [];
  let quoteLines = [];

  const flushParagraph = () => {
    if (paragraph.length) {
      out.push(`<p>${paragraph.join("<br>")}</p>`);
      paragraph = [];
    }
  };

  const closeList = () => {
    if (listType) {
      out.push(`</${listType}>`);
      listType = null;
    }
  };

  const flushQuote = () => {
    if (quoteLines.length) {
      out.push(`<blockquote>${formatInlineMd(quoteLines.join("<br>"))}</blockquote>`);
      quoteLines = [];
    }
  };

  const tableSepRegex = /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?$/;

  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i];
    const line = rawLine.trim();

    // Блок кода
    const codeMatch = line.match(/^@@CODEBLOCK_(\d+)@@$/);
    if (codeMatch) {
      flushParagraph();
      closeList();
      flushQuote();
      const blk = codeBlocks[Number(codeMatch[1])];
      out.push(`<pre><code>${escapeHtml(blk.code)}</code></pre>`);
      continue;
    }

    // Пустая строка
    if (!line) {
      flushParagraph();
      closeList();
      flushQuote();
      continue;
    }

    // Таблица Markdown (текущая строка с |, следующая — разделитель |---|---|)
    if (line.includes("|") && i + 1 < lines.length && tableSepRegex.test(lines[i + 1].trim())) {
      flushParagraph();
      closeList();
      flushQuote();

      const headers = splitTableRow(line);
      i += 2; // пропускаем заголовок и строку-разделитель

      const bodyRows = [];
      while (i < lines.length && lines[i].trim().includes("|")) {
        bodyRows.push(splitTableRow(lines[i]));
        i++;
      }
      i--; // компенсируем инкремент цикла for

      const thead = `<thead><tr>${headers.map((h) => `<th>${formatInlineMd(h)}</th>`).join("")}</tr></thead>`;
      const tbody = bodyRows
        .map((row) => {
          const cells = headers.map((_, idx) => `<td>${formatInlineMd(row[idx] || "")}</td>`).join("");
          return `<tr>${cells}</tr>`;
        })
        .join("");

      out.push(`<div class="md-table-wrap"><table>${thead}<tbody>${tbody}</tbody></table></div>`);
      continue;
    }

    // Цитата (> после escapeHtml становится &gt;)
    const quoteMatch = line.match(/^&gt;\s?(.*)$/);
    if (quoteMatch) {
      flushParagraph();
      closeList();
      quoteLines.push(quoteMatch[1]);
      continue;
    } else {
      flushQuote();
    }

    // Разделитель ---
    if (/^---+$/.test(line)) {
      flushParagraph();
      closeList();
      out.push("<hr>");
      continue;
    }

    // Заголовки #, ##, ###
    const hMatch = line.match(/^#{1,3}\s+(.+)$/);
    if (hMatch) {
      flushParagraph();
      closeList();
      out.push(`<h3>${formatInlineMd(hMatch[1])}</h3>`);
      continue;
    }

    // Маркированный список
    const ulMatch = line.match(/^[-*•]\s+(.+)$/);
    if (ulMatch) {
      flushParagraph();
      if (listType !== "ul") {
        closeList();
        listType = "ul";
        out.push("<ul>");
      }
      out.push(`<li>${formatInlineMd(ulMatch[1])}</li>`);
      continue;
    }

    // Нумерованный список
    const olMatch = line.match(/^\d+\.\s+(.+)$/);
    if (olMatch) {
      flushParagraph();
      if (listType !== "ol") {
        closeList();
        listType = "ol";
        out.push("<ol>");
      }
      out.push(`<li>${formatInlineMd(olMatch[1])}</li>`);
      continue;
    }

    // Обычный текст
    closeList();
    paragraph.push(formatInlineMd(rawLine.trimEnd()));
  }

  flushParagraph();
  closeList();
  flushQuote();
  return out.join("");
}

// ==========================================
// РЕНДЕР ЧАТА
// ==========================================
function renderChat() {
  chatFeed.innerHTML = "";
  if (chatHistory.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Привет. Я K.I.T.A. — включи «Учитывать страницу» или нажми быструю кнопку выше, чтобы разобрать открытую вкладку.";
    chatFeed.appendChild(empty);
    return;
  }

  for (const item of chatHistory) {
    const div = document.createElement("div");
    div.className = `msg ${item.role}`;

    if (item.role === "assistant") {
      const body = document.createElement("div");
      body.className = "md-body";
      body.innerHTML = renderMarkdown(item.content);
      div.appendChild(body);
    } else {
      div.textContent = item.content;
    }

    if (item.meta) {
      const meta = document.createElement("div");
      meta.className = "msg-meta";
      meta.textContent = `📎 ${item.meta}`;
      div.appendChild(meta);
    }
    chatFeed.appendChild(div);
  }
  chatFeed.scrollTop = chatFeed.scrollHeight;
}

function appendSystemNotice(text, isError = false) {
  const div = document.createElement("div");
  div.className = `msg ${isError ? "error" : "system"}`;
  div.textContent = text;
  chatFeed.appendChild(div);
  chatFeed.scrollTop = chatFeed.scrollHeight;
  return div;
}

// ==========================================
// ЗАМЕТКИ + ЭКСПОРТ В MARKDOWN
// ==========================================
async function addNote({ title, content, url }) {
  notes.unshift({
    id: Date.now(),
    title: title || "Без названия",
    content: content.trim(),
    url: url || "",
    createdAt: new Date().toLocaleString("ru-RU")
  });
  await persistNotes();
  renderNotes();
}

function renderNotes() {
  notesList.innerHTML = "";
  if (notes.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Заметок пока нет. Выдели текст на странице и нажми «+ Из выделения» или попроси Киту сохранить выдержку в чате.";
    notesList.appendChild(empty);
    return;
  }

  for (const note of notes) {
    const card = document.createElement("article");
    card.className = "note-card";

    const head = document.createElement("div");
    head.className = "note-head";

    const title = document.createElement("div");
    title.className = "note-title";
    title.textContent = note.title;

    const delBtn = document.createElement("button");
    delBtn.className = "btn-icon";
    delBtn.textContent = "✕";
    delBtn.title = "Удалить";
    delBtn.addEventListener("click", async () => {
      notes = notes.filter((n) => n.id !== note.id);
      await persistNotes();
      renderNotes();
    });

    head.append(title, delBtn);

    const body = document.createElement("div");
    body.className = "note-body md-body";
    body.innerHTML = renderMarkdown(note.content);

    card.append(head, body);

    if (note.url) {
      const link = document.createElement("a");
      link.className = "note-link";
      link.href = note.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = note.url;
      card.appendChild(link);
    }

    const meta = document.createElement("div");
    meta.className = "msg-meta";
    meta.textContent = note.createdAt;
    card.appendChild(meta);

    notesList.appendChild(card);
  }
}

function exportNotesToMarkdown() {
  if (notes.length === 0) return;

  const now = new Date();
  const dateStamp = now.toISOString().slice(0, 10);
  const exportedAt = now.toLocaleString("ru-RU");

  const toc = notes
    .map((n, idx) => `${idx + 1}. **${n.title}** _(${n.createdAt})_`)
    .join("\n");

  const sections = notes
    .map((n, idx) => {
      const metaLines = [`> **Дата:** ${n.createdAt}`];
      if (n.url) {
        metaLines.push(`> **Источник:** [${n.url}](${n.url})`);
      }

      // Если заметка сохранилась без переносов, оставляем чистое форматирование
      const body = n.content.trim();
      return `## ${idx + 1}. ${n.title}\n\n${metaLines.join("\n")}\n\n${body}\n`;
    })
    .join("\n---\n\n");

  const fullMd = [
    "# Заметки K.I.T.A.",
    "",
    `> **Экспортировано:** ${exportedAt}  `,
    `> **Всего заметок:** ${notes.length}`,
    "",
    "### Содержание",
    toc,
    "",
    "---",
    "",
    sections
  ].join("\n");

  const blob = new Blob([fullMd], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `kita-notes-${dateStamp}.md`;
  a.click();
  URL.revokeObjectURL(url);
}

// ==========================================
// СОБЫТИЯ UI
// ==========================================
chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = chatInput.value;
  chatInput.value = "";
  sendMessage(text);
});

chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    chatForm.requestSubmit();
  }
});

includePageToggle.addEventListener("change", () => {
  settings.includePage = includePageToggle.checked;
  persistSettings();
});

document.getElementById("btn-summarize").addEventListener("click", () => {
  sendMessage("Сделай краткую структурированную сводку этой страницы: главная суть и 3–5 ключевых тезисов.", {
    forcePage: true
  });
});

document.getElementById("btn-selection").addEventListener("click", () => {
  sendMessage("Разбери и понятно объясни выделенный фрагмент.", {
    forceSelection: true
  });
});

document.getElementById("btn-clear-chat").addEventListener("click", async () => {
  chatHistory = [];
  await persistHistory();
  renderChat();
});

document.getElementById("btn-save-selection-note").addEventListener("click", async () => {
  const res = await readActiveTabContext();
  if (!res.ok) {
    switchTab("chat");
    appendSystemNotice(res.error, true);
    return;
  }
  const content = res.data.selection || res.data.text.slice(0, 600);
  if (!content) return;
  await addNote({
    title: res.data.title,
    content,
    url: res.data.url
  });
});

document.getElementById("btn-export-md").addEventListener("click", exportNotesToMarkdown);

document.getElementById("settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  settings.apiKey = cfgApiKey.value.trim();
  settings.model = cfgModel.value.trim() || DEFAULT_SETTINGS.model;
  settings.charLimit = Math.max(1000, Number(cfgCharLimit.value) || DEFAULT_SETTINGS.charLimit);
  settings.systemPrompt = cfgSystemPrompt.value.trim() || DEFAULT_SYSTEM_PROMPT;
  await persistSettings();
  saveStatus.textContent = "Сохранено";
  setTimeout(() => {
    saveStatus.textContent = "";
  }, 1800);
});

document.getElementById("btn-reset-prompt").addEventListener("click", () => {
  cfgSystemPrompt.value = DEFAULT_SYSTEM_PROMPT;
});

init();