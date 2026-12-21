const el = id => document.getElementById(id);
const quote = el("quote");
const source = el("source");
const say = text => { el("status").textContent = text; };

async function read() {
  const data = await chrome.storage.local.get({ notes: [] });
  return data.notes;
}

async function change(notes, message) {
  await chrome.storage.local.set({ notes });
  render(notes);
  say(message);
}

let library = [];
let favoritesOnly = false;

function visible() {
  const query = el("find").value.trim().toLowerCase();
  return library.filter(note => {
    const line = (note.text + " " + note.source).toLowerCase();
    return line.includes(query) && (!favoritesOnly || note.star);
  });
}

function render(all) {
  library = all;
  const notes = visible();
  el("list").replaceChildren();
  el("count").textContent = notes.length + " из " + all.length;
  if (all.length && !notes.length) {
    el("list").textContent = "Нет совпадений. Проверьте фильтры";
  }
  for (const note of notes) {
    const card = document.createElement("article");
    card.textContent = note.text;
    const label = document.createElement("small");
    label.textContent = note.source;
    const remove = document.createElement("button");
    remove.textContent = "Удалить";
    remove.onclick = async () => {
      try {
        const all = await read();
        await change(all.filter(n => n.id !== note.id), "Цитата удалена");
      } catch { say("Не удалось удалить цитату"); }
    };
    const star = document.createElement("button");
    star.textContent = note.star ? "★ Убрать" : "☆ В избранное";
    star.setAttribute("aria-pressed", String(Boolean(note.star)));
    star.onclick = async () => {
      try {
        const rows = await read();
        const next = rows.map(n => n.id === note.id
          ? { ...n, star: !n.star }
          : n);
        await change(next, "Избранное обновлено");
      } catch { say("Не удалось поменять отметку"); }
    };
    card.append(label, star, remove);
    el("list").append(card);
  }
}

el("save").onclick = async () => {
  const text = quote.value.trim();
  if (!text) return say("Введите цитату");
  const note = {
    id: crypto.randomUUID(),
    text,
    source: source.value.trim() || "Без источника"
  };
  try {
    const all = await read();
    if (all.some(n => n.text === text && n.source === note.source)) {
      return say("Такая цитата уже есть");
    }
    el("find").value = "";
    favoritesOnly = false;
    el("stars").setAttribute("aria-pressed", "false");
    await change([note, ...all], "Сохранено на этом компьютере");
    quote.value = "";
    source.value = "";
  } catch { say("Не удалось сохранить. Оставьте окно открытым"); }
};

read().then(render).catch(() => say("Не удалось открыть список"));

el("take").onclick = async () => {
  try {
    const [tab] = await chrome.tabs.query({
      active: true, currentWindow: true
    });
    const [answer] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => ({
        text: window.getSelection().toString().trim(),
        title: document.title
      })
    });
    const { text, title } = answer.result;
    if (!text) return say("Сначала выделите текст на странице");
    if (text.length > 400) return say("Выберите фрагмент до 400 знаков");
    quote.value = text;
    source.value = title.slice(0, 100);
    say("Проверьте текст и нажмите «Сохранить»");
  } catch {
    say("Нет доступа к странице. Вставьте текст вручную");
  }
};

el("find").oninput = () => render(library);
el("stars").onclick = () => {
  favoritesOnly = !favoritesOnly;
  el("stars").setAttribute("aria-pressed", String(favoritesOnly));
  render(library);
};

el("export").onclick = () => {
  const rows = visible();
  if (!rows.length) return say("Нет записей для выгрузки");
  const text = rows.map(n => n.text + "\n— " + n.source).join("\n\n");
  const file = new Blob([text], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file);
  a.download = "quotes.txt";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
};
