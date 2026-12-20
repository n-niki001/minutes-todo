document.addEventListener("DOMContentLoaded", () => {
  const el = document.getElementById("calendar");
  const dialog = document.getElementById("add-dialog");
  const tip = document.getElementById("event-tip");
  // ツールチップを予定の少し下に出す間隔（px）
  const TIP_GAP = 8;
  const WEEKDAYS = ["日", "月", "火", "水", "木", "金", "土"];
  const KIND_LABELS = { todo: "TODO", event: "予定" };
  // 絞り込みの文字を打ち終わってから問い合わせるまでの待ち時間（ms）
  const SEARCH_DELAY_MS = 250;

  const fmtTime = (d) => d.toLocaleTimeString("ja-JP", { hour: "2-digit", minute: "2-digit" });

  function addRow(dl, term, value) {
    if (!value) return;
    dl.append(Object.assign(document.createElement("dt"), { textContent: term }),
              Object.assign(document.createElement("dd"), { textContent: value }));
  }

  // 予定にマウスを乗せたら詳細を浮かせて見せる（中身は textContent で入れ、HTML として解釈させない）
  function showTip(info) {
    const ev = info.event;
    const p = ev.extendedProps;
    tip.replaceChildren();
    // 色は CSS の配色（--st-todo など）をそのまま使う
    const k = Object.assign(document.createElement("div"), { className: "tip-kind", textContent: KIND_LABELS[p.kind] || KIND_LABELS.event });
    k.style.color = `var(--st-${p.colorKey || "event"})`;
    const title = Object.assign(document.createElement("div"), { className: "tip-title", textContent: p.name || ev.title });
    const dl = document.createElement("dl");
    if (p.kind === "todo") {
      addRow(dl, "状態", p.status);
      addRow(dl, "担当", p.assignee || "未定");
      addRow(dl, "期限", ev.start.toLocaleDateString("ja-JP", { month: "long", day: "numeric", weekday: "short" }));
      addRow(dl, "議事録", p.meeting);
      addRow(dl, "共有", p.team);
    } else if (ev.allDay) {
      addRow(dl, "日時", "終日");
    } else {
      addRow(dl, "日時", `${fmtTime(ev.start)}${ev.end ? ` 〜 ${fmtTime(ev.end)}` : ""}`);
    }
    if (p.kind !== "todo") addRow(dl, "共有", p.team);
    tip.append(k, title, dl);
    if (p.memo) tip.append(Object.assign(document.createElement("div"), { className: "tip-memo", textContent: p.memo }));

    const r = info.el.getBoundingClientRect();
    const w = tip.offsetWidth;
    const left = Math.min(Math.max(TIP_GAP, r.left), window.innerWidth - w - TIP_GAP);
    const below = r.bottom + TIP_GAP;
    const top = below + tip.offsetHeight > window.innerHeight ? r.top - tip.offsetHeight - TIP_GAP : below;
    tip.style.left = `${left}px`;
    tip.style.top = `${top}px`;
    tip.classList.add("show");
  }
  const hideTip = () => tip.classList.remove("show");

  // FullCalendar は Ctrl を押したままのマウス押下を「Mac の右クリック」とみなして無視するため、
  // そのままではドラッグが始まらず、ブラウザ標準のリンクのドラッグ（🚫 のマーク）になってしまう。
  // 予定の上で Ctrl / ⌘ を押してマウスを押したときは、コピーのつもりだと覚えておき、
  // Ctrl を外したマウス押下として FullCalendar に渡し直す。
  let copyMode = false;
  el.addEventListener("mousedown", (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.button !== 0 || !e.target.closest(".fc-event")) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    copyMode = true;
    e.target.dispatchEvent(new MouseEvent("mousedown", {
      bubbles: true, cancelable: true, view: window, button: 0, buttons: e.buttons,
      clientX: e.clientX, clientY: e.clientY, screenX: e.screenX, screenY: e.screenY, shiftKey: e.shiftKey, altKey: e.altKey,
    }));
  }, true);
  // 予定はリンクなので、ブラウザ標準の「リンクのドラッグ」（🚫 のマーク）が始まらないよう止めておく
  el.addEventListener("dragstart", (e) => {
    if (e.target.closest && e.target.closest(".fc-event")) e.preventDefault();
  }, true);
  // ドラッグせずに離したときは、次の操作に持ち越さない
  document.addEventListener("mouseup", () => { setTimeout(() => { copyMode = false; }, 0); });

  // Ctrl（Mac は ⌘）を押しながらドラッグしたら、離した日にコピーする。押さずに動かしたものは元に戻す
  // 予定・ToDo を、コピー元からのずれ（ドラッグ）またはコピー先の日付で、サーバーにコピーさせる
  async function postCopy(copyUrl, fields) {
    const data = new FormData();
    Object.entries(fields).forEach(([k, v]) => data.set(k, String(v)));
    try {
      const res = await fetch(copyUrl, {
        method: "POST", body: data, headers: { Accept: "application/json", "X-CSRFToken": el.dataset.csrf },
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.error || res.statusText);
      const d = new Date(`${json.date}T00:00`);
      window.toast(`「${json.title}」を${d.getMonth() + 1}月${d.getDate()}日にコピーしました。`, "success");
      calendar.refetchEvents();
      return true;
    } catch (err) {
      window.toast(`コピーできませんでした（${err.message}）`, "error");
      return false;
    }
  }

  function copyOnDrop(info) {
    const ev = info.event;
    // 押し始めに Ctrl を押していた場合も、ドラッグの途中で押した場合もコピーにする
    const wantsCopy = copyMode || info.jsEvent.ctrlKey || info.jsEvent.metaKey;
    copyMode = false;
    info.revert();
    if (!wantsCopy) {
      window.toast("予定や ToDo をコピーするには、Ctrl（Mac は ⌘）を押しながらドラッグしてください。");
      return;
    }
    postCopy(ev.extendedProps.copyUrl, { days: info.delta.days, milliseconds: info.delta.milliseconds });
  }

  const calendar = new FullCalendar.Calendar(el, {
    locale: "ja",
    initialView: "dayGridMonth",
    headerToolbar: { left: "prev,next today", center: "title", right: "dayGridMonth,timeGridWeek,listMonth" },
    buttonText: { listMonth: "リスト" },
    titleFormat: { year: "numeric", month: "long" },
    height: "auto",
    // その月に必要な週だけ出し、空の6週目で縦に間延びしないようにする
    fixedWeekCount: false,
    dayMaxEvents: 3,
    moreLinkText: (n) => `ほか ${n} 件`,
    nowIndicator: true,
    events: el.dataset.feed,
    // ドラッグはコピーのためだけに使う（長さの変更はしない）
    editable: true,
    eventDurationEditable: false,
    eventDragStart: hideTip,
    eventDrop: copyOnDrop,
    // 時刻のある予定も点ではなく帯で表示し、ToDo と見た目をそろえる
    eventDisplay: "block",
    eventTimeFormat: { hour: "2-digit", minute: "2-digit", hour12: false },
    dayHeaderFormat: { weekday: "short" },
    // 週表示は業務時間帯を中心に見せる
    slotMinTime: "07:00:00",
    slotMaxTime: "22:00:00",
    slotLabelFormat: { hour: "numeric", minute: "2-digit", hour12: false },
    allDayText: "終日",
    // 「1日」の「日」を省いて数字だけにし、すっきり見せる
    dayCellContent: (arg) => ({ html: String(arg.date.getDate()) }),
    // 色はサーバーが付けた st-todo などのクラスで CSS が決める（淡い背景＋左の色帯）
    eventDidMount: (info) => {
      const p = info.event.extendedProps;
      if (p.done) info.el.classList.add("is-done");
    },
    eventMouseEnter: showTip,
    eventMouseLeave: hideTip,
    eventClick: hideTip,
    // 日付をクリックしたら、その日に予定か ToDo を追加できるようにする
    dateClick: (info) => {
      const date = info.dateStr.slice(0, 10);
      const d = info.date;
      document.getElementById("add-date").textContent = `${d.getMonth() + 1}月${d.getDate()}日（${WEEKDAYS[d.getDay()]}）`;
      document.getElementById("add-event").href = `${el.dataset.eventNew}?date=${date}`;
      document.getElementById("add-todo").href = `${el.dataset.todoNew}?date=${date}`;
      dialog.dataset.date = date;
      showPicker(false);
      hideTip();
      dialog.showModal();
    },
  });
  calendar.render();

  // 「過去の予定から追加」：最近の予定・ToDo を並べ、選んだものをクリックした日にコピーする
  const choices = document.getElementById("add-choices");
  const picker = document.getElementById("past-picker");
  const pastQ = document.getElementById("past-q");
  const pastList = document.getElementById("past-list");
  let searchTimer = null;
  let searchSeq = 0;

  function showPicker(on) {
    choices.hidden = on;
    picker.hidden = !on;
    if (on) {
      pastQ.value = "";
      loadPastItems();
      pastQ.focus();
    }
  }

  function pastMessage(text) {
    pastList.replaceChildren(Object.assign(document.createElement("li"), { className: "empty", textContent: text }));
  }

  async function loadPastItems() {
    // 打つたびに問い合わせるので、遅れて返ってきた古い結果で上書きしないよう番号で見分ける
    const seq = ++searchSeq;
    pastMessage("読み込み中…");
    try {
      const res = await fetch(`${el.dataset.pastItems}?${new URLSearchParams({ q: pastQ.value })}`,
                              { headers: { Accept: "application/json" } });
      if (!res.ok) throw new Error(res.statusText);
      const { items } = await res.json();
      if (seq !== searchSeq) return;
      if (!items.length) {
        pastMessage(pastQ.value ? "見つかりませんでした。" : "過去の予定や ToDo はまだありません。");
        return;
      }
      // 名前は textContent で入れ、HTML として解釈させない
      pastList.replaceChildren(...items.map((item) => {
        const d = new Date(`${item.date}T00:00`);
        const btn = document.createElement("button");
        btn.type = "button";
        const icon = Object.assign(document.createElement("span"), { className: `mi-icon sm ${item.kind}` });
        icon.innerHTML = `<svg class="ico"><use href="#i-${item.kind === "todo" ? "todo" : "calendar"}"/></svg>`;
        btn.append(icon,
          Object.assign(document.createElement("span"), { className: "past-title", textContent: item.title }),
          Object.assign(document.createElement("small"), {
            textContent: `${d.getMonth() + 1}/${d.getDate()}${item.time ? ` ${item.time}` : ""}`,
          }));
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          if (await postCopy(item.copyUrl, { date: dialog.dataset.date })) dialog.close();
          btn.disabled = false;
        });
        const li = document.createElement("li");
        li.append(btn);
        return li;
      }));
    } catch (err) {
      if (seq === searchSeq) pastMessage(`読み込めませんでした（${err.message}）`);
    }
  }

  document.getElementById("add-past").addEventListener("click", () => showPicker(true));
  document.getElementById("past-back").addEventListener("click", () => showPicker(false));
  pastQ.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadPastItems, SEARCH_DELAY_MS);
  });

  // ダイアログの外側（暗い部分）をクリックしたら閉じる
  dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });
  window.addEventListener("scroll", hideTip, { passive: true });
});
