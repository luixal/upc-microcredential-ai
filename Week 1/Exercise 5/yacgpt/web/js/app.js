const form = document.getElementById("composer");
const input = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const messageList = document.getElementById("messages");

const ROLE_LABELS = {
  user: "You",
  assistant: "YACGPT",
  thinking: "YACGPT",
  error: "Error",
};

const EVENT_SEPARATOR = /\r?\n\r?\n/;
const AUTO_SCROLL_THRESHOLD = 48;

let controller = null;
let autoScroll = true;

function isNearBottom() {
  const distance =
    messageList.scrollHeight - messageList.scrollTop - messageList.clientHeight;
  return distance <= AUTO_SCROLL_THRESHOLD;
}

function scrollToBottom() {
  messageList.scrollTop = messageList.scrollHeight;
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
  if (autoScroll) {
    scrollToBottom();
  }
  return item;
}

function setStreaming(streaming) {
  input.disabled = streaming;
  sendButton.textContent = streaming ? "Stop" : "Send";
  sendButton.classList.toggle("composer__send--stop", streaming);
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

async function sendMessage() {
  const text = input.value.trim();
  if (!text || controller) {
    return;
  }

  input.value = "";
  appendMessage("user", text);
  autoScroll = true;
  scrollToBottom();

  const bubble = appendMessage("assistant", "Thinking...");
  bubble.classList.add("message--thinking");
  const textNode = bubble.querySelector(".message__text");

  let started = false;
  let stopped = false;

  controller = new AbortController();
  setStreaming(true);

  try {
    const response = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // Stage 03 still sends only the latest message; history is stage 04.
      body: JSON.stringify({ messages: [{ role: "user", content: text }] }),
      signal: controller.signal,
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

          if (payload && payload.type === "delta" && typeof payload.content === "string") {
            if (!started) {
              started = true;
              bubble.classList.remove("message--thinking");
              textNode.textContent = "";
            }
            textNode.textContent += payload.content;
            if (autoScroll) {
              scrollToBottom();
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

    if (!started) {
      bubble.remove();
    }
  } catch (error) {
    if (error.name === "AbortError") {
      stopped = true;
    } else {
      if (!started) {
        bubble.remove();
      }
      appendMessage(
        "error",
        error instanceof Error ? error.message : "Something went wrong.",
      );
    }
  } finally {
    controller = null;
    setStreaming(false);
    if (stopped && !started) {
      bubble.remove();
    }
    input.focus();
  }
}

messageList.addEventListener("scroll", () => {
  autoScroll = isNearBottom();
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

input.focus();