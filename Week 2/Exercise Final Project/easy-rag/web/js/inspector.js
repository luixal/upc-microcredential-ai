/**
 * Prompt inspector: renders the `prompt` SSE event of an agent chat, that is,
 * the messages actually sent to the model, with the document collapsed.
 *
 * Everything is rendered with textContent (the document can contain anything).
 * `copyToClipboard` is defined in app.js and only called at runtime.
 */
const promptInspector = (() => {
  const ROLE_LABELS = { system: "System", user: "User", assistant: "Assistant" };

  function validRange(context, length) {
    if (!context) {
      return null;
    }
    const { start, end } = context;
    if (
      Number.isInteger(start) &&
      Number.isInteger(end) &&
      start >= 0 &&
      end >= start &&
      end <= length
    ) {
      return { start, end };
    }
    return null;
  }

  function messageText(message) {
    return typeof message.content === "string" ? message.content : "";
  }

  /** The whole prompt as plain text, one section per message. */
  function toPlainText(event) {
    return event.messages
      .map((message) => `[${message.role}]\n${messageText(message)}`)
      .join("\n\n");
  }

  /** Total characters of every message sent upstream. */
  function totalChars(event) {
    return event.messages.reduce(
      (total, message) => total + messageText(message).length,
      0,
    );
  }

  function textBlock(text) {
    const pre = document.createElement("pre");
    pre.className = "prompt-message__text";
    pre.textContent = text;
    return pre;
  }

  function documentBlock(text, entry) {
    const details = document.createElement("details");
    details.className = "prompt-document";
    details.open = Boolean(entry.documentOpen);

    const summary = document.createElement("summary");
    summary.className = "prompt-document__summary";
    summary.textContent = `Document · ${text.length.toLocaleString("en-US")} chars`;
    // Remember what the user chose: the log is re-rendered as replies arrive.
    summary.addEventListener("click", () => {
      entry.documentOpen = !details.open;
    });

    const pre = document.createElement("pre");
    pre.className = "prompt-document__text";
    pre.textContent = text;

    details.append(summary, pre);
    return details;
  }

  function messageBlock(message, entry, context) {
    const item = document.createElement("div");
    item.className = `prompt-message prompt-message--${message.role}`;

    const role = document.createElement("span");
    role.className = "prompt-message__role";
    role.textContent = ROLE_LABELS[message.role] ?? message.role;
    item.append(role);

    const text = messageText(message);
    const range = context ? validRange(context, text.length) : null;
    if (!range) {
      item.append(textBlock(text));
      return item;
    }

    if (range.start > 0) {
      item.append(textBlock(text.slice(0, range.start)));
    }
    item.append(documentBlock(text.slice(range.start, range.end), entry));
    if (range.end < text.length) {
      item.append(textBlock(text.slice(range.end)));
    }
    return item;
  }

  /** The "Prompt sent" block for a query log entry that has a prompt event. */
  function renderBlock(entry) {
    const event = entry.prompt;
    const block = document.createElement("div");
    block.className = "query-item__block query-item__block--request";

    const header = document.createElement("div");
    header.className = "query-item__block-header";

    const label = document.createElement("span");
    label.className = "query-item__block-label";
    label.textContent = "Prompt sent";

    const copy = document.createElement("button");
    copy.type = "button";
    copy.className = "query-item__action";
    copy.textContent = "Copy prompt";
    copy.addEventListener("click", async () => {
      if (await copyToClipboard(toPlainText(event))) {
        copy.textContent = "Copied";
        setTimeout(() => {
          copy.textContent = "Copy prompt";
        }, 1500);
      }
    });
    header.append(label, copy);
    block.append(header);

    const lastIndex = event.messages.length - 1;
    event.messages.forEach((message, index) => {
      block.append(
        messageBlock(message, entry, index === lastIndex ? event.context : null),
      );
    });
    return block;
  }

  /** A compact "prompt_tokens: N" chip, or null when usage is unknown. */
  function tokenChip(response) {
    const usage = response && response.usage;
    if (!usage || !Number.isFinite(usage.prompt_tokens)) {
      return null;
    }
    const chip = document.createElement("span");
    chip.className = "query-item__chip";
    const prefix = usage.estimated ? "~" : "";
    chip.textContent = `prompt_tokens: ${prefix}${usage.prompt_tokens}`;
    if (usage.estimated) {
      chip.title = "Estimated from text length; the server did not report usage.";
    }
    return chip;
  }

  return { renderBlock, tokenChip, toPlainText, totalChars };
})();
