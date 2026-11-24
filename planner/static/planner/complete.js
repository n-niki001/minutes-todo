// data-complete の付いた入力欄で、自作 LLM にタスク名の続きを提案させる
(() => {
  const API_URL = document.currentScript.dataset.url;
  const DEBOUNCE_MS = 400;

  function attach(input) {
    const box = document.createElement("div");
    box.className = "suggest";
    input.after(box);
    let timer = null;
    let seq = 0;

    input.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const q = input.value;
        const mySeq = ++seq;
        box.replaceChildren();
        if (!q) return;
        try {
          const res = await fetch(`${API_URL}?q=${encodeURIComponent(q)}`);
          const data = await res.json();
          if (mySeq !== seq) return; // 古い応答は捨てる
          if (!data.ready) {
            box.append(Object.assign(document.createElement("span"), { className: "note", textContent: data.message }));
            return;
          }
          if (data.suggestions.length) {
            box.append(Object.assign(document.createElement("span"), { className: "note", textContent: "自作AIの候補:" }));
          }
          for (const s of data.suggestions) {
            const b = Object.assign(document.createElement("button"), { type: "button", textContent: s });
            b.addEventListener("click", () => { input.value = s; box.replaceChildren(); input.focus(); });
            box.append(b);
          }
        } catch {
          /* 補完は補助機能なので、失敗しても入力は続けられる */
        }
      }, DEBOUNCE_MS);
    });
  }

  document.querySelectorAll("input[data-complete]").forEach(attach);
})();
