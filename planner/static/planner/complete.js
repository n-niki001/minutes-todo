// data-complete の付いた入力欄で、自作 LLM にタスク名の続きを提案させる。
// 候補は入力欄の下に出し、↑↓ で選んで Enter（または Tab）で確定、Esc で閉じる。
(() => {
  const API_URL = document.currentScript.dataset.url;
  const DEBOUNCE_MS = 400;
  // 候補のクリックより先に blur で閉じてしまわないよう、閉じるのを少し待つ
  const BLUR_CLOSE_MS = 150;
  // 未学習などで使えないと分かったら、以後は問い合わせない
  let disabledMessage = null;

  const states = new WeakMap();

  function stateFor(input) {
    let st = states.get(input);
    if (st) return st;
    // 候補の吹き出しを入力欄の真下に出すため、親要素を位置の基準にする
    // （入力欄を別要素で包み直すと、入力中にフォーカスが外れてしまう）
    const wrap = input.parentElement;
    wrap.classList.add("complete-wrap");
    st = { wrap, pop: null, buttons: [], active: -1, timer: null, seq: 0 };
    states.set(input, st);
    return st;
  }

  function close(st) {
    st.pop?.remove();
    st.pop = null;
    st.buttons = [];
    st.active = -1;
  }

  function setActive(st, i) {
    st.active = i;
    st.buttons.forEach((b, j) => b.classList.toggle("active", j === i));
  }

  function choose(input, st, text) {
    input.value = text;
    close(st);
    input.focus();
    input.dispatchEvent(new Event("input", { bubbles: true }));
    st.seq += 1; // 確定した直後に再度候補を出さない
    clearTimeout(st.timer);
  }

  function render(input, st, q, suggestions, note) {
    close(st);
    if (!suggestions.length && !note) return;
    const pop = document.createElement("div");
    pop.className = "suggest-pop";
    pop.setAttribute("role", "listbox");
    const head = document.createElement("div");
    head.className = "head";
    head.innerHTML = '<svg class="ico"><use href="#i-ai"/></svg>';
    head.append(note || "自作 AI の候補");
    pop.append(head);
    for (const s of suggestions) {
      const b = document.createElement("button");
      b.type = "button";
      b.setAttribute("role", "option");
      // 入力済みの部分は薄く、AI が足した部分を目立たせる
      if (s.startsWith(q)) {
        b.append(Object.assign(document.createElement("span"), { className: "typed", textContent: q }), s.slice(q.length));
      } else {
        b.textContent = s;
      }
      b.addEventListener("mousedown", (e) => e.preventDefault());
      b.addEventListener("click", () => choose(input, st, s));
      pop.append(b);
      st.buttons.push(b);
    }
    if (suggestions.length) {
      pop.append(Object.assign(document.createElement("div"), { className: "hint", textContent: "↑↓ で選択 ・ Enter で決定 ・ Esc で閉じる" }));
    }
    pop.style.top = `${input.offsetTop + input.offsetHeight + 4}px`;
    pop.style.left = `${input.offsetLeft}px`;
    pop.style.width = `${input.offsetWidth}px`;
    st.wrap.append(pop);
    st.pop = pop;
  }

  async function fetchSuggestions(input, st) {
    const q = input.value;
    const mySeq = ++st.seq;
    if (!q.trim()) { close(st); return; }
    try {
      const res = await fetch(`${API_URL}?q=${encodeURIComponent(q)}`);
      const data = await res.json();
      if (mySeq !== st.seq || document.activeElement !== input) return; // 古い応答は捨てる
      if (!data.ready) {
        disabledMessage = data.message;
        render(input, st, q, [], disabledMessage);
        return;
      }
      render(input, st, q, data.suggestions);
    } catch {
      /* 補完は補助機能なので、失敗しても入力は続けられる */
    }
  }

  document.addEventListener("input", (e) => {
    const input = e.target;
    if (!(input instanceof HTMLInputElement) || !input.matches("[data-complete]") || !e.isTrusted) return;
    const st = stateFor(input);
    clearTimeout(st.timer);
    if (disabledMessage) return;
    st.timer = setTimeout(() => fetchSuggestions(input, st), DEBOUNCE_MS);
  });

  document.addEventListener("keydown", (e) => {
    const input = e.target;
    if (!(input instanceof HTMLInputElement) || !input.matches("[data-complete]")) return;
    const st = states.get(input);
    if (!st?.pop) return;
    const n = st.buttons.length;
    if (e.key === "Escape") { e.preventDefault(); close(st); }
    else if (!n) return;
    else if (e.key === "ArrowDown") { e.preventDefault(); setActive(st, (st.active + 1) % n); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive(st, (st.active - 1 + n) % n); }
    else if ((e.key === "Enter" || e.key === "Tab") && st.active >= 0 && !e.isComposing) {
      // 選択中の候補があるときだけ確定し、フォーム送信は止める
      e.preventDefault();
      st.buttons[st.active].click();
    }
  });

  document.addEventListener("focusout", (e) => {
    const st = e.target instanceof HTMLInputElement && states.get(e.target);
    if (st) setTimeout(() => close(st), BLUR_CLOSE_MS);
  });
})();
