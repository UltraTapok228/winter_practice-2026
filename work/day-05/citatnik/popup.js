const el = id => document.getElementById(id);
el("save").onclick = () => {
  const text = el("quote").value.trim();
  if (!text) {
    el("status").textContent = "Введите цитату";
    return;
  }
  el("list").textContent = text;
  el("count").textContent = "1";
  el("status").textContent = "До закрытия окна";
};