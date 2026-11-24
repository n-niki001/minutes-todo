document.addEventListener("DOMContentLoaded", () => {
  const el = document.getElementById("calendar");
  const dialog = document.getElementById("add-dialog");
  const tip = document.getElementById("event-tip");
  // ツールチップを予定の少し下に出す間隔（px）
  const TIP_GAP = 8;
  const WEEKDAYS = ["日", "月", "火", "水", "木", "金", "土"];
  const KIND = {
    todo: { label: "TODO", color: "var(--st-todo)" },
    event: { label: "予定", color: "var(--st-event)" },
  };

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
    const kind = KIND[p.kind] || KIND.event;
    tip.replaceChildren();
    const k = Object.assign(document.createElement("div"), { className: "tip-kind", textContent: kind.label });
    k.style.color = p.kind === "todo" ? ev.backgroundColor : kind.color;
    const title = Object.assign(document.createElement("div"), { className: "tip-title", textContent: p.name || ev.title });
    const dl = document.createElement("dl");
    if (p.kind === "todo") {
      addRow(dl, "状態", p.status);
      addRow(dl, "担当", p.assignee || "未定");
      addRow(dl, "期限", ev.start.toLocaleDateString("ja-JP", { month: "long", day: "numeric", weekday: "short" }));
      addRow(dl, "議事録", p.meeting);
    } else if (ev.allDay) {
      addRow(dl, "日時", "終日");
    } else {
      addRow(dl, "日時", `${fmtTime(ev.start)}${ev.end ? ` 〜 ${fmtTime(ev.end)}` : ""}`);
    }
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
    // 色は CSS 変数で渡し、淡い背景＋左の色帯で見せる（濃い塗りつぶしは文字が読みにくいため）
    eventDidMount: (info) => {
      const p = info.event.extendedProps;
      info.el.style.setProperty("--ev", info.event.backgroundColor);
      info.el.classList.add(`kind-${p.kind || "event"}`);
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
      hideTip();
      dialog.showModal();
    },
  });
  calendar.render();

  // ダイアログの外側（暗い部分）をクリックしたら閉じる
  dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });
  window.addEventListener("scroll", hideTip, { passive: true });
});
