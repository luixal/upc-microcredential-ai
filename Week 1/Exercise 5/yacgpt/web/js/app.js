const form = document.getElementById("composer");
const input = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const messageList = document.getElementById("messages");
const newChatButton = document.getElementById("new-chat");
const emptyState = document.getElementById("empty-state");
const contextNotice = document.getElementById("context-notice");

const toggleSidebarButton = document.getElementById("toggle-sidebar");
const sidebar = document.getElementById("sidebar");
const sidebarResizer = document.getElementById("sidebar-resizer");
const inputTokensEl = document.getElementById("input-tokens");
const outputTokensEl = document.getElementById("output-tokens");
const tokensHint = document.getElementById("tokens-hint");
const contextSummary = document.getElementById("context-summary");
const queriesEmpty = document.getElementById("queries-empty");
const queryList = document.getElementById("query-list");
const sidebarQueries = document.getElementById("sidebar-queries");

const ROLE_LABELS = {
  user: "You",
  assistant: "YACGPT",
  thinking: "YACGPT",
  error: "Error",
};

const EVENT_SEPARATOR = /\r?\n\r?\n/;
const AUTO_SCROLL_THRESHOLD = 48;
const DEFAULT_MAX_MESSAGES = 50;
const DEFAULT_MAX_MESSAGE_CHARS = 8000;
const MIN_SIDEBAR_WIDTH = 240;
const MAX_SIDEBAR_WIDTH = 640;

const conversation = new Conversation();
const metrics = { inputTokens: 0, outputTokens: 0, estimated: false };
const queries = [];

let controller = null;
let autoScroll = true;
let maxMessages = DEFAULT_MAX_MESSAGES;
let maxMessageChars = DEFAULT_MAX_MESSAGE_CHARS;

function isNearBottom() {
  const distance =
    messageList.scrollHeight - messageList.scrollTop - messageList.clientHeight;
  return distance <= AUTO_SCROLL_THRESHOLD;
}

function scrollToBottom() {
  messageList.scrollTop = messageList.scrollHeight;
}

function updateEmptyState() {
  emptyState.hidden = messageList.children.length > 0;
}

function appendMessage(kind, text) {
  const item = document.createElement("li");
  item.className = `message message--${kind}`;

  const role = document.createElement("span");
  role.className = "message__role";
  role.textContent = ROLE_LABELS[kind] ?? "";

  // textContent only: message text is never interpreted as HTML.
  const body = document.createElement("p");
  body.className = "message__text";
  body.textContent = text;

  item.append(role, body);
  messageList.append(item);
  updateEmptyState();
  if (autoScroll) {
    scrollToBottom();
  }
  return item;
}

function updateSendButton() {
  const idle = controller === null && input.value.trim() === "";
  sendButton.classList.toggle("composer__send--idle", idle);
}

function setStreaming(streaming) {
  input.disabled = streaming;
  sendButton.classList.toggle("composer__send--stop", streaming);
  const label = streaming ? "Stop generating" : "Send message";
  sendButton.setAttribute("aria-label", label);
  sendButton.title = label;
  updateSendButton();
}

function errorMessage(data, status) {
  if (data && typeof data.detail === "string") {
    return data.detail;
  }
  return `Request failed (HTTP ${status}).`;
}

function takeEvent(buffer) {
  const match = buffer.match(EVENT_SEPARATOR);
  if (!match) {
    return null;
  }
  return {
    raw: buffer.slice(0, match.index),
    rest: buffer.slice(match.index + match[0].length),
  };
}

function parseEvent(raw) {
  const data = raw
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice("data:".length).replace(/^ /, ""))
    .join("\n");
  if (!data) {
    return null;
  }
  try {
    return JSON.parse(data);
  } catch {
    return null;
  }
}

function estimateTokens(text) {
  return Math.ceil(text.length / 4);
}

function renderMetrics() {
  const prefix = metrics.estimated ? "~" : "";
  inputTokensEl.textContent = `${prefix}${metrics.inputTokens}`;
  outputTokensEl.textContent = `${prefix}${metrics.outputTokens}`;
  tokensHint.hidden = !metrics.estimated;
}

function addUsage(inputTokens, outputTokens, estimated) {
  metrics.inputTokens += inputTokens;
  metrics.outputTokens += outputTokens;
  metrics.estimated = metrics.estimated || estimated;
  renderMetrics();
}

function renderContext() {
  const { messages, trimmed } = conversation.context(maxMessages);

  if (messages.length === 0) {
    contextSummary.textContent = "No context yet.";
    return;
  }

  const size = JSON.stringify(messages).length.toLocaleString("en-US");
  const noun = messages.length === 1 ? "message" : "messages";
  const summary = trimmed
    ? `Sending the last ${messages.length} of ${conversation.length} messages`
    : `Sending all ${messages.length} ${noun}`;
  contextSummary.textContent = `${summary} · ${size} chars`;
}

function escapeHtml(value) {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function highlightJson(value) {
  const json = escapeHtml(JSON.stringify(value, null, 2));
  return json.replace(
    /("(?:\\u[a-fA-F0-9]{4}|\\[^u]|[^\\"])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/g,
    (match, stringToken, colon, keyword, number) => {
      if (stringToken !== undefined) {
        return colon !== undefined
          ? `<span class="json-key">${stringToken}${colon}</span>`
          : `<span class="json-string">${stringToken}</span>`;
      }
      if (keyword !== undefined) {
        const kind = keyword === "null" ? "null" : "boolean";
        return `<span class="json-${kind}">${keyword}</span>`;
      }
      return `<span class="json-number">${number}</span>`;
    },
  );
}

function renderQueries() {
  queriesEmpty.hidden = queries.length > 0;
  queryList.replaceChildren();

  // Newest first; the most recent query starts fully expanded.
  [...queries].reverse().forEach((query, index) => {
    const item = document.createElement("details");
    item.className = "query-item";
    if (index === 0) {
      item.open = true;
    }

    const summary = document.createElement("summary");
    summary.className = "query-item__summary";
    summary.textContent = `POST /api/chat/stream · ${query.at.toLocaleTimeString()}`;

    const body = document.createElement("pre");
    body.className = "query-item__json";
    body.innerHTML = highlightJson(query.body);

    item.append(summary, body);
    queryList.append(item);
  });
}

function logQuery(messages) {
  queries.push({ at: new Date(), body: { messages } });
  renderQueries();
  sidebarQueries.scrollTop = 0;
}

function showResponseMetrics(bubble, inputTokens, outputTokens, estimated, elapsedMs) {
  if (!bubble.isConnected) {
    return;
  }
  const prefix = estimated ? "~" : "";
  const meta = document.createElement("p");
  meta.className = "message__meta";
  meta.textContent =
    `In ${prefix}${inputTokens} · Out ${prefix}${outputTokens} tokens · ` +
    `${(elapsedMs / 1000).toFixed(1)} s`;
  if (estimated) {
    meta.title = "Estimated from text length; the server did not report usage.";
  }
  bubble.append(meta);
}

async function loadConfig() {
  try {
    const response = await fetch("/api/config");
    if (!response.ok) {
      return;
    }
    const config = await response.json();
    if (Number.isInteger(config.max_messages) && config.max_messages > 0) {
      maxMessages = config.max_messages;
    }
    if (
      Number.isInteger(config.max_message_chars) &&
      config.max_message_chars > 0
    ) {
      maxMessageChars = config.max_message_chars;
    }
    renderContext();
  } catch {
    // Keep the defaults; the server enforces the limits anyway.
  }
}

async function sendMessage() {
  const text = input.value.trim();
  if (!text || controller) {
    return;
  }
  if (text.length > maxMessageChars) {
    appendMessage(
      "error",
      `Message is too long (max ${maxMessageChars} characters).`,
    );
    return;
  }

  input.value = "";
  sendButton.classList.remove("composer__send--sent");
  void sendButton.offsetWidth;
  sendButton.classList.add("composer__send--sent");

  appendMessage("user", text);
  autoScroll = true;
  scrollToBottom();

  const userEntry = conversation.addUser(text);
  const version = conversation.version;
  const { messages, trimmed } = conversation.context(maxMessages);
  const estimatedInputTokens = estimateTokens(
    messages.map((message) => message.content).join(""),
  );
  contextNotice.hidden = !trimmed;
  renderContext();
  logQuery(messages);

  const bubble = appendMessage("assistant", "Thinking...");
  bubble.classList.add("message--thinking");
  const textNode = bubble.querySelector(".message__text");

  let started = false;
  let partial = "";
  let outcome = "error";
  let usage = null;

  const current = new AbortController();
  controller = current;
  setStreaming(true);
  const startedAt = performance.now();

  try {
    const response = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // The whole history of the current chat is sent with every request.
      body: JSON.stringify({ messages }),
      signal: current.signal,
    });

    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new Error(errorMessage(data, response.status));
    }
    if (!response.body) {
      throw new Error("Streaming is not supported by this browser.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finished = false;

    try {
      while (!finished) {
        const { value, done } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true });

        let event = takeEvent(buffer);
        while (event) {
          buffer = event.rest;
          const payload = parseEvent(event.raw);

          if (
            payload &&
            payload.type === "delta" &&
            typeof payload.content === "string"
          ) {
            if (!started) {
              started = true;
              bubble.classList.remove("message--thinking");
              textNode.textContent = "";
            }
            partial += payload.content;
            textNode.textContent = partial;
            if (autoScroll) {
              scrollToBottom();
            }
          } else if (payload && payload.type === "usage") {
            const inputTokens = Number(payload.prompt_tokens);
            const outputTokens = Number(payload.completion_tokens);
            if (Number.isFinite(inputTokens) && Number.isFinite(outputTokens)) {
              usage = { inputTokens, outputTokens };
            }
          } else if (payload && payload.type === "error") {
            throw new Error(payload.detail || "The reply failed.");
          } else if (payload && payload.type === "done") {
            finished = true;
            break;
          }

          event = takeEvent(buffer);
        }
      }
    } finally {
      await reader.cancel().catch(() => {});
    }

    outcome = "done";
  } catch (error) {
    if (error.name === "AbortError") {
      outcome = "stopped";
    } else {
      outcome = "error";
      if (!started) {
        bubble.remove();
      }
      appendMessage(
        "error",
        error instanceof Error ? error.message : "Something went wrong.",
      );
    }
  } finally {
    const elapsedMs = performance.now() - startedAt;

    if (controller === current) {
      controller = null;
      setStreaming(false);
    }

    if (conversation.version === version) {
      if (partial) {
        // Keep what is on screen: a completed or stopped partial reply.
        conversation.addAssistant(partial);
      } else if (outcome === "error") {
        // The request failed before any text: drop it so it is never resent.
        conversation.remove(userEntry);
      }

      if (started || usage) {
        const inputTokens = usage ? usage.inputTokens : estimatedInputTokens;
        const outputTokens = usage
          ? usage.outputTokens
          : estimateTokens(partial);
        addUsage(inputTokens, outputTokens, usage === null);
        showResponseMetrics(
          bubble,
          inputTokens,
          outputTokens,
          usage === null,
          elapsedMs,
        );
      }
    }

    if (!started) {
      bubble.remove();
    }
    renderContext();
    input.focus();
  }
}

function startNewChat() {
  if (controller) {
    controller.abort();
    controller = null;
  }
  conversation.clear();
  messageList.replaceChildren();
  contextNotice.hidden = true;

  metrics.inputTokens = 0;
  metrics.outputTokens = 0;
  metrics.estimated = false;
  renderMetrics();

  queries.length = 0;
  renderQueries();
  renderContext();

  setStreaming(false);
  updateEmptyState();
  input.focus();
}

function setSidebarOpen(open) {
  sidebar.hidden = !open;
  toggleSidebarButton.setAttribute("aria-expanded", String(open));
  toggleSidebarButton.textContent = open ? "Hide details" : "Show details";
}

function setSidebarWidth(width) {
  const clamped = Math.min(
    MAX_SIDEBAR_WIDTH,
    Math.max(MIN_SIDEBAR_WIDTH, width),
  );
  document.documentElement.style.setProperty("--sidebar-width", `${clamped}px`);
}

messageList.addEventListener("scroll", () => {
  autoScroll = isNearBottom();
});

newChatButton.addEventListener("click", startNewChat);

toggleSidebarButton.addEventListener("click", () => {
  setSidebarOpen(sidebar.hidden);
});

let resizing = false;
let resizeStartX = 0;
let resizeStartWidth = 0;

sidebarResizer.addEventListener("pointerdown", (event) => {
  if (sidebar.hidden) {
    return;
  }
  resizing = true;
  resizeStartX = event.clientX;
  resizeStartWidth = sidebar.getBoundingClientRect().width;
  sidebarResizer.setPointerCapture(event.pointerId);
  document.body.classList.add("is-resizing");
  event.preventDefault();
});

sidebarResizer.addEventListener("pointermove", (event) => {
  if (!resizing) {
    return;
  }
  setSidebarWidth(resizeStartWidth + (resizeStartX - event.clientX));
});

function stopResizing() {
  if (!resizing) {
    return;
  }
  resizing = false;
  document.body.classList.remove("is-resizing");
}

sidebarResizer.addEventListener("pointerup", stopResizing);
sidebarResizer.addEventListener("pointercancel", stopResizing);

sidebarResizer.addEventListener("keydown", (event) => {
  if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") {
    return;
  }
  event.preventDefault();
  const width = sidebar.getBoundingClientRect().width;
  setSidebarWidth(width + (event.key === "ArrowLeft" ? 16 : -16));
});

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (controller) {
    // The send button acts as Stop while a reply is streaming.
    controller.abort();
    return;
  }
  sendMessage();
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

input.addEventListener("input", updateSendButton);

sendButton.addEventListener("animationend", () => {
  sendButton.classList.remove("composer__send--sent");
});

renderMetrics();
renderQueries();
renderContext();
setSidebarOpen(true);
loadConfig();
updateEmptyState();
updateSendButton();
input.focus();