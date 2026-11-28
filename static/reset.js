/*
 * Окно полной очистки данных: предупреждение, отмена и трёхсекундная задержка.
 * Браузер показывает отсчёт, но подпись и допустимость удаления проверяет app.py.
 */
"use strict";

(() => {
  // Очистка доступна на странице переноса; на других страницах скрипту нечего открывать.
  const dialog = document.getElementById("reset-dialog");
  if (!dialog) return;
  const openButton = document.getElementById("reset-open");
  const cancelButton = document.getElementById("reset-cancel");
  const deleteButton = document.getElementById("reset-delete");
  const form = document.getElementById("reset-form");
  const confirmation = document.getElementById("reset-confirmation");
  const status = document.getElementById("reset-status");
  let interval;
  let controller;
  let requestId = 0;
  let deadline = Infinity;

  // Отменяет запрос, сбрасывает таймер и запрещает удаление при следующем открытии окна.
  function resetState() {
    clearInterval(interval);
    controller?.abort();
    requestId += 1;
    deadline = Infinity;
    confirmation.value = "";
    deleteButton.disabled = true;
    deleteButton.textContent = "Удалить (3)";
  }

  // Открывает предупреждение и получает подписанное подтверждение с сервера.
  async function openDialog() {
    resetState();
    const currentRequest = requestId;
    status.textContent = "Подготовка подтверждения…";
    dialog.showModal();
    cancelButton.focus();
    controller = new AbortController();
    try {
      // Подготовка подтверждения тоже защищена CSRF-токеном текущей формы.
      const body = new FormData();
      body.set("csrf", form.elements.csrf.value);
      const response = await fetch(form.dataset.prepareUrl, {
        method: "POST",
        body,
        signal: controller.signal,
        credentials: "same-origin",
      });
      if (!response.ok) throw new Error("Confirmation request failed");
      const data = await response.json();
      if (typeof data.confirmation !== "string" || data.wait_seconds !== 3) {
        throw new Error("Invalid confirmation response");
      }
      if (currentRequest !== requestId || !dialog.open) return;
      confirmation.value = data.confirmation;
      // Отсчёт начинается после ответа сервера; performance.now не зависит от перевода часов ПК.
      deadline = performance.now() + data.wait_seconds * 1000;
      // Пересчитывает оставшиеся секунды и снимает disabled только после окончания ожидания.
      // Само окончание таймера не отправляет форму удаления.
      function tick() {
        const remaining = Math.max(
          0,
          Math.ceil((deadline - performance.now()) / 1000),
        );
        deleteButton.disabled = remaining > 0;
        deleteButton.textContent = remaining
          ? `Удалить (${remaining})`
          : "Удалить";
        status.textContent = remaining
          ? `Пожалуйста, проверьте действие. Удаление станет доступно через ${remaining} с.`
          : "Удаление доступно. Нажмите «Отмена», если хотите сохранить данные.";
        if (!remaining) clearInterval(interval);
      }
      tick();
      interval = setInterval(tick, 1000);
    } catch (error) {
      if (error.name === "AbortError" || currentRequest !== requestId) return;
      status.textContent =
        "Не удалось подготовить очистку. Закройте окно, обновите страницу и повторите попытку.";
    }
  }

  // Кнопка открытия запускает подготовку, «Отмена» закрывает окно и сбрасывает состояние.
  openButton.addEventListener("click", openDialog);
  cancelButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", resetState);
  // Не отправляем форму до готовности; после отправки блокируем повторное нажатие.
  form.addEventListener("submit", (event) => {
    if (
      deleteButton.disabled ||
      !confirmation.value ||
      performance.now() < deadline
    ) {
      event.preventDefault();
      return;
    }
    deleteButton.disabled = true;
    deleteButton.textContent = "Удаление…";
  });
})();
