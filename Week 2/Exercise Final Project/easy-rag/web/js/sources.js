/**
 * Sources under an agent answer: the collapsible block of retrieved chunks and
 * the closest-match line of a refusal. Every server value is rendered with
 * textContent and links only point at local /static documents.
 *
 * It relies on `uiLinks` (links.js), which is only called at runtime.
 */
const sourcesUI = (() => {
  function similarity(value) {
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(2) : "?";
  }

  function chunkNumber(value) {
    const number = Number(value);
    return Number.isInteger(number) && number >= 0 ? String(number) : "?";
  }

  function removeExisting(bubble) {
    bubble
      .querySelectorAll(".message__sources, .message__closest")
      .forEach((node) => node.remove());
  }

  function sourceRow(chunk, index) {
    const item = document.createElement("li");
    item.className = "source";

    const head = document.createElement("div");
    head.className = "source__head";

    const number = document.createElement("span");
    number.className = "source__number";
    const position = Number.isInteger(Number(chunk.n))
      ? Number(chunk.n)
      : index + 1;
    number.textContent = `[${position}]`;

    const titleText = String(chunk.title ?? chunk.filename ?? "Document");
    const title = uiLinks.create(chunk.doc_url, titleText, "source__title");

    const markdown = document.createElement("button");
    markdown.type = "button";
    markdown.className = "source__link";
    markdown.textContent = "Markdown";
    if (chunk.text !== undefined && chunk.text !== null) {
      markdown.addEventListener("click", () => {
        previewUI.openText({
          title: `${titleText} · chunk ${chunkNumber(chunk.chunk_number)}`,
          text: String(chunk.text),
        });
      });
    } else {
      markdown.disabled = true;
    }

    const meta = document.createElement("span");
    meta.className = "source__meta";
    meta.textContent =
      `chunk ${chunkNumber(chunk.chunk_number)} · ` +
      `similarity ${similarity(chunk.similarity)}`;

    head.append(number, title, markdown, meta);
    item.append(head);
    return item;
  }

  function renderRefusal(bubble, sources) {
    bubble.classList.add("message--refusal");

    const note = document.createElement("p");
    note.className = "message__closest";
    const closest = sources.closest;
    if (closest && closest.title !== undefined) {
      note.textContent =
        `Closest match: ${String(closest.title)}, ` +
        `chunk ${chunkNumber(closest.chunk_number)}, ` +
        `similarity ${similarity(closest.similarity)} ` +
        `(threshold ${similarity(sources.threshold)})`;
    } else {
      note.textContent = "No close match found.";
    }
    bubble.append(note);
  }

  function render(bubble, sources) {
    removeExisting(bubble);
    if (!sources) {
      return;
    }
    if (sources.refused) {
      renderRefusal(bubble, sources);
      return;
    }

    const chunks = Array.isArray(sources.chunks) ? sources.chunks : [];
    if (chunks.length === 0) {
      return;
    }

    const block = document.createElement("details");
    block.className = "message__sources";

    const summary = document.createElement("summary");
    summary.className = "message__sources-summary";
    summary.textContent = `Sources (${chunks.length})`;
    block.append(summary);

    const list = document.createElement("ul");
    list.className = "sources";
    chunks.forEach((chunk, index) => {
      list.append(sourceRow(chunk, index));
    });
    block.append(list);

    bubble.append(block);
  }

  return { render };
})();
