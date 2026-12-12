/**
 * In-app confirmation dialog. `ask()` returns a Promise<boolean> and mirrors
 * the style of the rest of the app instead of using window.confirm.
 *
 * The confirm action is focused only by intent, not by default: focus starts on
 * Cancel so an accidental Enter does not delete anything.
 */
const confirmUI = (() => {
  const dialog = document.getElementById("confirm-dialog");
  const title = document.getElementById("confirm-title");
  const message = document.getElementById("confirm-message");
  const cancelButton = document.getElementById("confirm-cancel");
  const acceptButton = document.getElementById("confirm-accept");

  let resolver = null;

  function settle(value) {
    if (resolver === null) {
      return;
    }
    const resolve = resolver;
    resolver = null;
    if (dialog.open) {
      dialog.close();
    }
    resolve(value);
  }

  function ask({
    title: heading = "Are you sure?",
    message: text = "",
    acceptLabel = "Continue",
    cancelLabel = "Cancel",
    danger = false,
  } = {}) {
    if (dialog.open) {
      return Promise.resolve(false);
    }

    title.textContent = heading;
    message.textContent = text;
    message.hidden = !text;
    cancelButton.textContent = cancelLabel;
    acceptButton.textContent = acceptLabel;
    dialog.classList.toggle("confirm-dialog--danger", danger);
    dialog.classList.toggle("confirm-dialog--info", !danger);
    acceptButton.classList.toggle(
      "confirm-dialog__accept--danger",
      danger,
    );

    return new Promise((resolve) => {
      resolver = resolve;
      dialog.showModal();
      cancelButton.focus();
    });
  }

  cancelButton.addEventListener("click", () => settle(false));
  acceptButton.addEventListener("click", () => settle(true));
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    settle(false);
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) {
      settle(false);
    }
  });
  dialog.addEventListener("close", () => settle(false));

  return { ask };
})();
