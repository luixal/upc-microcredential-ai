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

let isPending = false;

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
  item.scrollIntoView({ block: "end", behavior: "smooth" });
  return item;
}

function setPending(pending) {
  isPending = pending;
  input.disabled = pending;
  sendButton.disabled = pending;
  sendButton.textContent = pending ? "Sending..." : "Send";
}

function errorMessage(data, status) {
  if (data && typeof data.detail === "string") {
    return data.detail;
  }
  return `Request failed (HTTP ${status}).`;
}

async function sendMessage() {
  const text = input.value.trim();
  if (!text || isPending) {
    return;
  }

  input.value = "";
  appendMessage("user", text);
  const thinking = appendMessage("thinking", "Thinking...");
  setPending(true);

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // Stage 02 sends only the latest message; history arrives in stage 04.
      body: JSON.stringify({ messages: [{ role: "user", content: text }] }),
    });

    const data = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(errorMessage(data, response.status));
    }

    const reply = data?.message?.content;
    if (typeof reply !== "string") {
      throw new Error("The server returned an unexpected response.");
    }

    thinking.remove();
    appendMessage("assistant", reply);
  } catch (error) {
    thinking.remove();
    const reason = error instanceof Error ? error.message : "Something went wrong.";
    appendMessage("error", reason);
  } finally {
    setPending(false);
    input.focus();
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage();
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

input.focus();