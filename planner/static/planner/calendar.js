document.addEventListener("DOMContentLoaded", () => {
  const el = document.getElementById("calendar");
  const dialog = document.getElementById("add-dialog");

  const calendar = new FullCalendar.Calendar(el, {
    locale: "ja",
    initialView: "dayGridMonth",
    headerToolbar: { left: "prev,next today", center: "title", right: "dayGridMonth,timeGridWeek,listWeek" },
    height: "auto",
    events: el.dataset.feed,
    // 日付をクリックしたら、その日に予定か ToDo を追加できるようにする
    dateClick: (info) => {
      const date = info.dateStr.slice(0, 10);
      document.getElementById("add-date").textContent = `${date} に追加`;
      document.getElementById("add-event").href = `${el.dataset.eventNew}?date=${date}`;
      document.getElementById("add-todo").href = `${el.dataset.todoNew}?date=${date}`;
      dialog.showModal();
    },
  });
  calendar.render();
});
