// 画面共通の動き：トースト通知、新規作成メニュー、サイドバー、処理中表示、一覧の絞り込みなど
(() => {
  const TOAST_MS = 4000;
  // エラーは読み落とさないよう長めに出す
  const TOAST_ERROR_MS = 10000;
  const TOAST_UNDO_MS = 6000;
  const FADE_MS = 300;
  const TICK_MS = 1000;

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const isTyping = (el) => el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));

  // ---- トースト通知 ----
  const toastBox = $("#toasts");

  function decorateToast(el, { ms, action } = {}) {
    const body = Object.assign(document.createElement("span"), { className: "toast-body", textContent: el.textContent.trim() });
    const close = Object.assign(document.createElement("button"), { type: "button", className: "toast-close" });
    close.setAttribute("aria-label", "閉じる");
    close.innerHTML = '<svg class="ico"><use href="#i-x"/></svg>';
    el.replaceChildren(body);
    if (action) {
      const b = Object.assign(document.createElement("button"), { type: "button", className: "btn sm toast-action" });
      b.innerHTML = '<svg class="ico"><use href="#i-back"/></svg>';
      b.append(action.label);
      b.addEventListener("click", () => { action.run(); dismiss(); });
      el.append(b);
    }
    el.append(close);

    let timer;
    const dismiss = () => {
      clearTimeout(timer);
      el.classList.add("leaving");
      el.addEventListener("animationend", () => el.remove(), { once: true });
    };
    const start = () => { timer = setTimeout(dismiss, ms ?? (el.classList.contains("toast-error") ? TOAST_ERROR_MS : TOAST_MS)); };
    // マウスを乗せている間は消さない
    el.addEventListener("mouseenter", () => clearTimeout(timer));
    el.addEventListener("mouseleave", start);
    close.addEventListener("click", dismiss);
    start();
  }

  window.toast = (message, type = "info", opts = {}) => {
    const el = Object.assign(document.createElement("div"), { className: `toast toast-${type}`, textContent: message });
    el.setAttribute("role", "status");
    toastBox.append(el);
    decorateToast(el, opts);
  };
  $$(".toast", toastBox).forEach((el) => decorateToast(el));

  // ---- 新規作成メニュー（N キーでも開く） ----
  $$(".dropdown").forEach((dd) => {
    const toggle = $("[data-dropdown-toggle]", dd);
    const items = $$("[role=menuitem]", dd);
    const setOpen = (open, focusFirst = false) => {
      dd.classList.toggle("open", open);
      toggle.setAttribute("aria-expanded", String(open));
      if (open && focusFirst) items[0]?.focus();
    };
    toggle.addEventListener("click", () => setOpen(!dd.classList.contains("open"), true));
    document.addEventListener("click", (e) => { if (!dd.contains(e.target)) setOpen(false); });
    dd.addEventListener("keydown", (e) => {
      const i = items.indexOf(document.activeElement);
      if (e.key === "Escape") { setOpen(false); toggle.focus(); }
      else if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key.toLowerCase() === "n" && !e.ctrlKey && !e.metaKey && !e.altKey && !isTyping(e.target) && !$("dialog[open]")) {
        e.preventDefault();
        setOpen(true, true);
      }
    });
  });

  // ---- 狭い画面のサイドバー ----
  $("#menu-toggle")?.addEventListener("click", () => document.body.classList.toggle("side-open"));
  $("[data-close-sidebar]")?.addEventListener("click", () => document.body.classList.remove("side-open"));

  // ---- AI 抽出など時間のかかる送信：二度押しを防ぎ、経過秒数を出す ----
  $$("form[data-loading]").forEach((form) => {
    form.addEventListener("submit", () => {
      const overlay = document.createElement("div");
      overlay.className = "loading-overlay";
      overlay.innerHTML = '<div class="loading-box"><span class="spinner"></span><b></b><p class="note"></p><p class="elapsed"></p></div>';
      $("b", overlay).textContent = `${form.dataset.loading}…`;
      $(".note", overlay).textContent = form.dataset.loadingNote || "";
      document.body.append(overlay);
      const started = Date.now();
      const elapsed = $(".elapsed", overlay);
      const tick = () => { elapsed.textContent = `経過 ${Math.floor((Date.now() - started) / TICK_MS)} 秒`; };
      tick();
      const timer = setInterval(tick, TICK_MS);
      // 送信内容が確定してから無効化する（先に無効化すると送信が止まるため）
      setTimeout(() => $$("button[type=submit]", form).forEach((b) => { b.disabled = true; }));
      // ブラウザの「戻る」でこの画面に戻ってきたときに表示が残らないようにする
      window.addEventListener("pageshow", () => {
        clearInterval(timer);
        overlay.remove();
        $$("button[type=submit]", form).forEach((b) => { b.disabled = false; });
      }, { once: true });
    });
  });

  // ---- 一覧のキーワード絞り込み ----
  $$("input[data-filter-rows]").forEach((input) => {
    const body = $(input.dataset.filterRows);
    const rows = $$("[data-row]", body);
    const noMatch = $("[data-no-match]", body);
    input.addEventListener("input", () => {
      const q = input.value.trim().toLowerCase();
      let shown = 0;
      rows.forEach((r) => {
        const hit = !q || r.textContent.toLowerCase().includes(q);
        r.hidden = !hit;
        if (hit) shown += 1;
      });
      if (noMatch) noMatch.hidden = !(rows.length && shown === 0);
    });
  });

  // ---- ToDo の状態をページ再読み込みなしで切り替える ----
  function bumpTab(name, delta) {
    const count = $(`.tabs [data-tab="${name}"] .count`);
    if (count) count.textContent = String(Number(count.textContent) + delta);
  }

  // 今の絞り込みで、その状態の行を表示し続けるか
  function visibleInFilter(filter, status) {
    if (filter === "all") return true;
    if (!filter) return status !== "done";
    return filter === status;
  }

  async function setStatus(form, status, { undoable = true } = {}) {
    const current = $("button.on", form)?.value;
    if (!status || status === current) return;
    const data = new FormData(form);
    data.set("status", status);
    form.classList.add("busy");
    try {
      const res = await fetch(form.action, { method: "POST", body: data, headers: { Accept: "application/json" } });
      if (!res.ok) throw new Error((await res.json()).error || res.statusText);
      const json = await res.json();
      $$("button", form).forEach((b) => {
        const on = b.value === json.status;
        b.classList.toggle("on", on);
        b.setAttribute("aria-pressed", String(on));
      });
      const row = form.closest("tr");
      row.classList.toggle("is-done", json.status === "done");
      bumpTab(current, -1);
      bumpTab(json.status, 1);
      if ((current === "done") !== (json.status === "done")) bumpTab("open", json.status === "done" ? -1 : 1);

      if (!visibleInFilter(form.dataset.filter, json.status)) {
        row.classList.add("fade-out");
        setTimeout(() => { row.hidden = true; }, FADE_MS);
      }
      const undo = undoable && current
        ? { label: "元に戻す", run: () => { row.hidden = false; row.classList.remove("fade-out"); setStatus(form, current, { undoable: false }); } }
        : null;
      window.toast(`「${form.dataset.title}」を${json.label}にしました。`, "success", { action: undo, ms: undo ? TOAST_UNDO_MS : undefined });
    } catch (err) {
      window.toast(`状態を変更できませんでした（${err.message}）`, "error");
    } finally {
      form.classList.remove("busy");
    }
  }

  $$("form[data-status-form]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      setStatus(form, e.submitter?.value);
    });
  });

  // ---- 議事録：本文の文字数表示と .txt のドラッグ＆ドロップ ----
  $$("[data-dropzone]").forEach((zone) => {
    const area = $("textarea", zone);
    const counter = $("[data-counter]", zone);
    const count = () => { counter.textContent = `${area.value.length.toLocaleString()} 文字`; };
    area.addEventListener("input", count);
    count();
    ["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.add("drag"); }));
    ["dragleave", "drop"].forEach((t) => zone.addEventListener(t, () => zone.classList.remove("drag")));
    zone.addEventListener("drop", async (e) => {
      e.preventDefault();
      const file = e.dataTransfer.files[0];
      if (!file) return;
      if (!file.name.toLowerCase().endsWith(".txt")) {
        window.toast("読み込めるのは .txt ファイルだけです。", "error");
        return;
      }
      const buf = await file.arrayBuffer();
      let text;
      try {
        text = new TextDecoder("utf-8", { fatal: true }).decode(buf);
      } catch {
        // Windows のメモ帳で保存された Shift_JIS も読めるようにする
        text = new TextDecoder("shift_jis").decode(buf);
      }
      area.value = text.replace(/^﻿/, "");
      count();
      window.toast(`「${file.name}」を読み込みました。`, "success");
    });
  });

  // ---- ファイル選択：選んだファイル名を表示し、取り消せるようにする ----
  $$("[data-file-field]").forEach((field) => {
    const input = $("input[type=file]", field);
    const name = $("[data-file-name]", field);
    const clear = $("[data-file-clear]", field);
    const show = () => {
      const file = input.files[0];
      name.textContent = file ? `${file.name}（${Math.ceil(file.size / 1024)} KB）` : "選択されていません";
      field.classList.toggle("has-file", Boolean(file));
      clear.hidden = !file;
    };
    input.addEventListener("change", show);
    clear.addEventListener("click", () => { input.value = ""; show(); });
    show();
  });

  // ---- 議事録の候補確認：登録しない行を薄くし、件数をボタンに出し、行を追加できるようにする ----
  const confirmForm = $("#confirm-form");
  if (confirmForm) {
    const keepCount = $("[data-keep-count]", confirmForm);
    const countKept = (kind) => $$(`[data-rows="${kind}"] tr[data-candidate]`, confirmForm).filter((tr) => {
      const keep = $("input[name$=-keep]", tr);
      tr.classList.toggle("skipped", !keep.checked);
      return keep.checked && $("input[name$=-title]", tr).value.trim();
    }).length;
    const refresh = () => {
      keepCount.textContent = `（ToDo ${countKept("task")} 件・予定 ${countKept("event")} 件）`;
    };
    confirmForm.addEventListener("change", refresh);
    confirmForm.addEventListener("input", refresh);
    $$("[data-add-row]", confirmForm).forEach((btn) => {
      const kind = btn.dataset.addRow;
      const tmpl = $(`template[data-row-template="${kind}"]`, confirmForm);
      const total = $(`input[name="${tmpl.dataset.total}"]`, confirmForm);
      const body = $(`[data-rows="${kind}"]`, confirmForm);
      btn.addEventListener("click", () => {
        const index = Number(total.value);
        // 「見つかりませんでした」の行は、実際の行を足したら不要になる
        const emptyRow = $("[data-empty]", body);
        if (emptyRow) emptyRow.hidden = true;
        body.insertAdjacentHTML("beforeend", tmpl.innerHTML.replaceAll("__prefix__", String(index)));
        total.value = String(index + 1);
        const row = body.lastElementChild;
        $("input[name$=-keep]", row).checked = true;
        $("input[name$=-title]", row).focus();
        refresh();
      });
    });
    refresh();
  }

  // ---- 取り返しのつきにくい送信（チームを抜けるなど）は、送る前に確かめる ----
  $$("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  // ---- 招待コードのコピー ----
  $$("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(btn.dataset.copy);
        window.toast(`招待コード ${btn.dataset.copy} をコピーしました。`, "success");
      } catch {
        window.toast("コピーできませんでした。コードを選んでコピーしてください。", "error");
      }
    });
  });
})();
