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

function render(notes) {
  el("list").replaceChildren();
  el("count").textContent = notes.length;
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
    card.append(label, remove);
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
    await change([note, ...all], "Сохранено на этом компьютере");
    quote.value = "";
    source.value = "";
  } catch { say("Не удалось сохранить. Оставьте окно открытым"); }
};

read().then(render).catch(() => say("Не удалось открыть список"));