/**
 * Markdown preview modal: shows a document's Markdown or a retrieved chunk
 * rendered with `renderMarkdown`, which escapes raw HTML and only allows
 * http(s)/mailto links.
 *
 * It relies on `uiLinks` (links.js) and `copyToClipboard` (app.js), which are
 * only called at runtime, after all scripts have loaded.
 */
const previewUI = (() => {
  const dialog = document.getElementById("preview-dialog");
  const title = document.getElementById("preview-title");
  const status = document.getElementById("preview-status");
  const content = document.getElementById("preview-content");
  const closeButton = document.getElementById("preview-close");

  let opener = null;
  let requestId = 0;

  function reset() {
    requestId += 1;
    content.replaceChildren();
    content.hidden = true;
    status.textContent = "";
    status.hidden = true;
    return requestId;
  }

  function show(heading) {
    title.textContent = heading || "Markdown";
    if (!dialog.open) {
      opener = document.activeElement;
      dialog.showModal();
    }
    closeButton.focus();
  }

  function renderText(text) {
    content.innerHTML = renderMarkdown(String(text ?? ""));
    content.hidden = false;
    status.hidden = true;
  }

  function openText({ title: heading, text }) {
    reset();
    show(heading);
    renderText(text);
  }

  async function openUrl({ title: heading, url }) {
    const token = reset();
    show(heading);

    if (!uiLinks.isStatic(url)) {
      status.hidden = false;
      status.textContent = "This document has no Markdown preview.";
      return;
    }

    status.hidden = false;
    status.textContent = "Loading Markdown…";
    try {
      const response = await fetch(url);
      if (token !== requestId) {
        return;
      }
      if (!response.ok) {
        throw new Error();
      }
      const text = await response.text();
      if (token !== requestId) {
        return;
      }
      renderText(text);
    } catch {
      if (token === requestId) {
        status.hidden = false;
        status.textContent = "Could not load the Markdown file.";
      }
    }
  }

  content.addEventListener("click", async (event) => {
    const button = event.target.closest?.(".code-block__copy");
    if (!button) {
      return;
    }
    const code = button.closest(".code-block")?.querySelector("code");
    if (!code) {
      return;
    }
    try {
      const copied = await copyToClipboard(code.textContent);
      if (!copied) {
        return;
      }
      button.textContent = "Copied";
      setTimeout(() => {
        button.textContent = "Copy";
      }, 1500);
    } catch {
      // Clipboard access may be unavailable; leave the label unchanged.
    }
  });

  closeButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) {
      dialog.close();
    }
  });
  dialog.addEventListener("close", () => {
    requestId += 1;
    const target = opener && opener.isConnected ? opener : null;
    opener = null;
    target?.focus();
  });

  return { openText, openUrl };
})();
