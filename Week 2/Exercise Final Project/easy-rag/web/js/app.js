const form = document.getElementById("composer");
const input = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const messageList = document.getElementById("messages");
const newChatButton = document.getElementById("new-chat");
const emptyState = document.getElementById("empty-state");
const emptyStateText = document.getElementById("empty-state-text");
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

const modelPicker = document.getElementById("model-picker");
const modelButton = document.getElementById("model-button");
const modelValue = document.getElementById("model-value");
const modelMenu = document.getElementById("model-menu");
const modelOptions = document.getElementById("model-options");
const modelStatus = document.getElementById("model-status");

const chatElement = document.querySelector(".chat");
const imageButton = document.getElementById("image-button");
const imageInput = document.getElementById("image-input");
const attachmentsEl = document.getElementById("attachments");

const ROLE_LABELS = {
  user: "You",
  assistant: "Easy RAG",
  thinking: "Easy RAG",
  error: "Error",
};

const EVENT_SEPARATOR = /\r?\n\r?\n/;
const AUTO_SCROLL_THRESHOLD = 48;
const DEFAULT_MAX_MESSAGES = 50;
const DEFAULT_MAX_MESSAGE_CHARS = 8000;
const EMPTY_STATE_TEXT = "No messages yet. Type something to start.";
const LAST_MODEL_KEY = "easy-rag.lastModel";
const MIN_SIDEBAR_WIDTH = 240;
const MAX_SIDEBAR_WIDTH = 640;
const MAX_ATTACHMENTS = 4;
const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const MAX_IMAGE_SIDE = 1400;

const conversation = new Conversation();
const metrics = { inputTokens: 0, outputTokens: 0, estimated: false };
const queries = [];

let controller = null;
let autoScroll = true;
let maxMessages = DEFAULT_MAX_MESSAGES;
let maxMessageChars = DEFAULT_MAX_MESSAGE_CHARS;
let defaultPromptTemplate = "";
let ragDefaults = {
  chunkStrategy: "chars",
  chunkSize: 800,
  chunkOverlap: 100,
  chunkHeadingLevel: 2,
  topK: 4,
  threshold: 0.55,
};
let availableModels = [];
let defaultModel = null;
let selectedModel = null;
let modelsLoaded = false;
let modelsError = false;
let modelsLoading = false;
let attachments = [];
// Prompt history, navigated with the up and down arrows. Kept in memory only.
// ``historyIndex`` is null while editing the draft, otherwise it points at an
// entry of promptHistory. ``promptDraft`` is what was in the box when the
// navigation started, so it is restored when moving past the newest prompt.
const promptHistory = [];
const MAX_PROMPT_HISTORY = 100;
let historyIndex = null;
let promptDraft = "";
let settingHistoryText = false;
// Characters the active agent adds to the conversation (system prompt, template
// and retrieved context), learned from the last `prompt` event.
let agentOverheadChars = null;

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

  const agent = agentsUI.active();
  if (!agent) {
    emptyStateText.textContent = EMPTY_STATE_TEXT;
  } else {
    const count = Number(agent.document_count);
    if (Number.isInteger(count) && count > 0) {
      emptyStateText.textContent =
        `Chatting with ${agent.name}. Ask a question about its ` +
        `${count === 1 ? "document" : `${count} documents`}.`;
    } else {
      emptyStateText.textContent =
        `Chatting with ${agent.name}. It has no documents yet: add some in Manage agents.`;
    }
  }
}

function appendMessage(kind, text, images = []) {
  const item = document.createElement("li");
  item.className = `message message--${kind}`;

  const role = document.createElement("span");
  role.className = "message__role";
  role.textContent = ROLE_LABELS[kind] ?? "";

  // textContent only for plain messages: text is never interpreted as HTML.
  const body = document.createElement("div");
  body.className = "message__text";
  body.textContent = text;

  item.append(role, body);

  images.forEach((src) => {
    const image = document.createElement("img");
    image.className = "message__image";
    image.src = src;
    image.alt = "Attached image";
    item.append(image);
  });

  messageList.append(item);
  updateEmptyState();
  if (autoScroll) {
    scrollToBottom();
  }
  return item;
}

function rememberPrompt(text) {
  if (promptHistory[promptHistory.length - 1] !== text) {
    promptHistory.push(text);
    if (promptHistory.length > MAX_PROMPT_HISTORY) {
      promptHistory.shift();
    }
  }
  historyIndex = null;
  promptDraft = "";
}

function setHistoryText(text) {
  settingHistoryText = true;
  input.value = text;
  input.setSelectionRange(text.length, text.length);
  settingHistoryText = false;
  updateSendButton();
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
  if (data && Array.isArray(data.detail) && data.detail.length > 0) {
    // FastAPI validation errors: [{loc: [...], msg: "Value error, ..."}].
    return data.detail
      .map((entry) => String(entry.msg ?? "Invalid value").replace(/^Value error, /, ""))
      .join(" ");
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

  const size = JSON.stringify(messages).length;

  if (agentsUI.active() && agentOverheadChars !== null) {
    // The real prompt also carries the system prompt and the retrieved context.
    const count = messages.length + 1;
    contextSummary.textContent =
      `Sending ${count} messages · ${formatSize(size + agentOverheadChars)}` +
      " · includes retrieved context";
    return;
  }

  const noun = messages.length === 1 ? "message" : "messages";
  const summary = trimmed
    ? `Sending the last ${messages.length} of ${conversation.length} messages`
    : `Sending all ${messages.length} ${noun}`;
  contextSummary.textContent = `${summary} · ${formatSize(size)}`;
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

function renderQueryBlock(label, value, className) {
  const block = document.createElement("div");
  block.className = `query-item__block ${className}`;

  const heading = document.createElement("span");
  heading.className = "query-item__block-label";
  heading.textContent = label;
  block.append(heading);

  if (value) {
    const pre = document.createElement("pre");
    pre.className = "query-item__json";
    pre.innerHTML = highlightJson(value);
    block.append(pre);
  } else {
    const waiting = document.createElement("p");
    waiting.className = "query-item__waiting";
    waiting.textContent = "Waiting for response…";
    block.append(waiting);
  }

  return block;
}

function renderQueries() {
  queriesEmpty.hidden = queries.length > 0;
  queryList.replaceChildren();

  // Newest first; the most recent query starts fully expanded unless the user
  // has toggled it.
  [...queries].reverse().forEach((query, index) => {
    const item = document.createElement("details");
    item.className = "query-item";
    item.open = query.open ?? index === 0;

    const summary = document.createElement("summary");
    summary.className = "query-item__summary";
    summary.addEventListener("click", () => {
      query.open = !item.open;
    });

    const title = document.createElement("span");
    title.textContent = `POST /api/chat/stream · ${query.at.toLocaleTimeString()}`;
    summary.append(title);

    if (query.body.agent_id) {
      const chip = promptInspector.tokenChip(query.response);
      if (chip) {
        summary.append(chip);
      }
    }

    // Agent chats show the prompt actually sent; plain chats show the request.
    const requestBlock = query.prompt
      ? promptInspector.renderBlock(query)
      : renderQueryBlock(
          "Request",
          redactForLog(query.body),
          "query-item__block--request",
        );

    item.append(
      summary,
      requestBlock,
      renderQueryBlock(
        "Response",
        query.response,
        "query-item__block--response",
      ),
    );
    queryList.append(item);
  });
}

function logQuery(body) {
  const entry = { at: new Date(), body, prompt: null, response: null };
  queries.push(entry);
  renderQueries();
  sidebarQueries.scrollTop = 0;
  return entry;
}

function buildResponsePayload(
  outcome,
  model,
  partial,
  usage,
  estimatedInputTokens,
  started,
  elapsedMs,
  errorDetail,
) {
  const payload = {
    status: outcome,
    model: model || null,
    message: { role: "assistant", content: partial },
    duration_ms: Math.round(elapsedMs),
  };

  if (usage) {
    payload.usage = {
      prompt_tokens: usage.inputTokens,
      completion_tokens: usage.outputTokens,
    };
  } else if (started || partial) {
    payload.usage = {
      prompt_tokens: estimatedInputTokens,
      completion_tokens: estimateTokens(partial),
      estimated: true,
    };
  }

  if (errorDetail) {
    payload.error = errorDetail;
  }
  return payload;
}

function showResponseMetrics(
  bubble,
  inputTokens,
  outputTokens,
  estimated,
  elapsedMs,
  model,
) {
  if (!bubble.isConnected) {
    return;
  }
  const prefix = estimated ? "~" : "";
  const modelLabel = model ? ` · ${model}` : "";
  const meta = document.createElement("p");
  meta.className = "message__meta";
  meta.textContent =
    `In ${prefix}${inputTokens} · Out ${prefix}${outputTokens} tokens · ` +
    `${(elapsedMs / 1000).toFixed(1)} s${modelLabel}`;
  if (estimated) {
    meta.title = "Estimated from text length; the server did not report usage.";
  }
  bubble.append(meta);
}

function messageText(message) {
  if (typeof message.content === "string") {
    return message.content;
  }
  return message.content
    .filter((part) => part.type === "text")
    .map((part) => part.text)
    .join("\n");
}

function formatSize(characters) {
  if (characters < 1000) {
    return `${characters} chars`;
  }
  if (characters < 1_000_000) {
    return `${(characters / 1000).toFixed(1)} kB`;
  }
  return `${(characters / 1_000_000).toFixed(1)} MB`;
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () =>
      reject(reader.error ?? new Error("Could not read the file."));
    reader.readAsDataURL(file);
  });
}

function loadImageElement(src) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("Could not decode the image."));
    image.src = src;
  });
}

async function prepareImage(file) {
  const dataUrl = await readFileAsDataUrl(file);
  try {
    const image = await loadImageElement(dataUrl);
    const longest = Math.max(image.width, image.height);
    if (longest <= MAX_IMAGE_SIDE && dataUrl.length <= 1_500_000) {
      return dataUrl;
    }

    const scale = Math.min(1, MAX_IMAGE_SIDE / longest);
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.width * scale));
    canvas.height = Math.max(1, Math.round(image.height * scale));
    const context = canvas.getContext("2d");
    if (!context) {
      return dataUrl;
    }
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.85);
  } catch {
    return dataUrl;
  }
}

function renderAttachments() {
  attachmentsEl.replaceChildren();
  attachmentsEl.hidden = attachments.length === 0;

  attachments.forEach((attachment) => {
    const item = document.createElement("div");
    item.className = "attachment";

    const image = document.createElement("img");
    image.className = "attachment__image";
    image.src = attachment.dataUrl;
    image.alt = attachment.name;

    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "attachment__remove";
    remove.setAttribute("aria-label", `Remove ${attachment.name}`);
    remove.textContent = "×";
    remove.addEventListener("click", () => {
      attachments = attachments.filter((entry) => entry.id !== attachment.id);
      renderAttachments();
      input.focus();
    });

    item.append(image, remove);
    attachmentsEl.append(item);
  });
}

function clearAttachments() {
  attachments = [];
  renderAttachments();
}

async function addImageFiles(files) {
  if (imageButton.disabled) {
    appendMessage("error", `${imageDisabledReason() ?? "Images are not available"}.`);
    return;
  }

  const images = Array.from(files).filter((file) =>
    file.type.startsWith("image/"),
  );
  if (images.length === 0) {
    return;
  }

  for (const file of images) {
    if (attachments.length >= MAX_ATTACHMENTS) {
      appendMessage(
        "error",
        `At most ${MAX_ATTACHMENTS} images can be attached to one message.`,
      );
      break;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      appendMessage("error", `"${file.name}" is too large (max 10 MB).`);
      continue;
    }
    try {
      const dataUrl = await prepareImage(file);
      attachments.push({
        id: `${Date.now()}-${Math.random()}`,
        name: file.name,
        dataUrl,
      });
    } catch {
      appendMessage("error", `Could not read "${file.name}".`);
    }
  }

  renderAttachments();
}

function imageDisabledReason() {
  if (agentsUI.active()) {
    return "Images are not supported with agents yet";
  }
  const model = availableModels.find((entry) => entry.id === selectedModel);
  if (model && model.supports_images === false) {
    return "The selected model does not support images";
  }
  return null;
}

function updateImageSupport() {
  const reason = imageDisabledReason();
  const label = reason ?? "Attach image";

  imageButton.disabled = reason !== null;
  imageButton.title = label;
  imageButton.setAttribute("aria-label", label);

  if (reason !== null && attachments.length > 0) {
    clearAttachments();
  }
}

function redactForLog(body) {
  if (!body || !Array.isArray(body.messages)) {
    return body;
  }
  return {
    ...body,
    messages: body.messages.map((message) => {
      if (!Array.isArray(message.content)) {
        return message;
      }
      return {
        ...message,
        content: message.content.map((part) => {
          if (
            part.type === "image_url" &&
            part.image_url &&
            typeof part.image_url.url === "string" &&
            part.image_url.url.startsWith("data:")
          ) {
            const comma = part.image_url.url.indexOf(",");
            const header =
              comma === -1 ? "data:image" : part.image_url.url.slice(0, comma + 1);
            return { ...part, image_url: { url: `${header}…` } };
          }
          return part;
        }),
      };
    }),
  };
}

function readLastModel() {
  try {
    return localStorage.getItem(LAST_MODEL_KEY) || null;
  } catch {
    // Storage can be unavailable (private mode, blocked cookies).
    return null;
  }
}

function saveLastModel(id) {
  try {
    localStorage.setItem(LAST_MODEL_KEY, id);
  } catch {
    // Not being able to remember the model is not an error.
  }
}

function isUnknownModel(id) {
  // Only trust the catalogue when it was loaded and is not empty.
  return (
    modelsLoaded &&
    !modelsError &&
    availableModels.length > 0 &&
    !availableModels.some((model) => model.id === id)
  );
}

/**
 * The model a new conversation starts with: the last one used, if it still
 * exists, otherwise DEFAULT_MODEL, otherwise the first available model.
 */
function preferredModel() {
  const last = readLastModel();
  if (last && !isUnknownModel(last)) {
    return last;
  }
  return defaultModel || availableModels[0]?.id || null;
}

function renderModelPicker() {
  modelValue.textContent = selectedModel || "Select model";
  modelButton.title = selectedModel ? `Model: ${selectedModel}` : "Select model";
  modelButton.setAttribute(
    "aria-label",
    selectedModel ? `Model: ${selectedModel}` : "Select model",
  );

  modelOptions.replaceChildren();
  availableModels.forEach((model) => {
    const option = document.createElement("button");
    option.type = "button";
    option.className = "model-option";
    option.setAttribute("role", "option");
    option.setAttribute("aria-selected", String(model.id === selectedModel));
    option.setAttribute(
      "aria-label",
      model.running ? `${model.id}, running` : model.id,
    );

    const dot = document.createElement("span");
    dot.className = `model-option__dot${model.running ? " is-running" : ""}`;
    dot.setAttribute("aria-hidden", "true");

    const label = document.createElement("span");
    label.className = "model-option__label";
    label.textContent = model.id;

    option.append(dot, label);
    option.addEventListener("click", () => selectModel(model.id));
    modelOptions.append(option);
  });

  modelStatus.hidden = availableModels.length > 0;
  if (!modelsLoaded) {
    modelStatus.textContent = "Loading models…";
  } else if (modelsError) {
    modelStatus.textContent = "Could not load models.";
  } else if (availableModels.length === 0) {
    modelStatus.textContent = "No models available.";
  }

  updateImageSupport();
}

function setModelMenuOpen(open) {
  modelMenu.hidden = !open;
  modelButton.setAttribute("aria-expanded", String(open));
  if (open) {
    const current = modelOptions.querySelector('[aria-selected="true"]');
    (current || modelOptions.firstElementChild)?.focus();
  }
}

function selectModel(id) {
  selectedModel = id;
  renderModelPicker();
  setModelMenuOpen(false);
  modelButton.focus();
}

async function loadModels() {
  if (modelsLoading) {
    return;
  }
  modelsLoading = true;
  try {
    const response = await fetch("/api/models");
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new Error(errorMessage(data, response.status));
    }
    const data = await response.json();
    availableModels = Array.isArray(data.models)
      ? data.models.filter(
          (model) => model && typeof model.id === "string" && model.id,
        )
      : [];
    modelsError = false;
  } catch {
    // On a refresh keep the last known list instead of wiping it.
    modelsError = availableModels.length === 0;
  } finally {
    modelsLoading = false;
  }

  modelsLoaded = true;
  if (
    conversation.length === 0 &&
    (!selectedModel || isUnknownModel(selectedModel))
  ) {
    selectedModel = preferredModel();
  }
  renderModelPicker();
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
    const chunking = config.chunking_defaults;
    if (chunking) {
      if (chunking.strategy === "chars" || chunking.strategy === "sections") {
        ragDefaults.chunkStrategy = chunking.strategy;
      }
      if (Number.isInteger(chunking.size)) {
        ragDefaults.chunkSize = chunking.size;
      }
      if (Number.isInteger(chunking.overlap)) {
        ragDefaults.chunkOverlap = chunking.overlap;
      }
      if (Number.isInteger(chunking.heading_level)) {
        ragDefaults.chunkHeadingLevel = chunking.heading_level;
      }
    }
    const retrieval = config.retrieval_defaults;
    if (retrieval) {
      if (Number.isInteger(retrieval.top_k)) {
        ragDefaults.topK = retrieval.top_k;
      }
      if (Number.isFinite(retrieval.threshold)) {
        ragDefaults.threshold = retrieval.threshold;
      }
    }
    documentsUI.configure({
      allowedExtensions: config.allowed_extensions,
      maxUploadMb: config.max_upload_mb,
    });
    if (typeof config.default_prompt_template === "string") {
      defaultPromptTemplate = config.default_prompt_template;
    }
    defaultModel =
      typeof config.default_model === "string" && config.default_model
        ? config.default_model
        : null;
    if (conversation.length === 0) {
      selectedModel = preferredModel() || selectedModel;
    }
    renderModelPicker();
    renderContext();
  } catch {
    // Keep the defaults; the server enforces the limits anyway.
  }
}

let markdownFrame = null;

function scheduleMarkdownRender(element, text) {
  if (markdownFrame !== null) {
    cancelAnimationFrame(markdownFrame);
  }
  markdownFrame = requestAnimationFrame(() => {
    markdownFrame = null;
    element.innerHTML = renderMarkdown(text);
    if (autoScroll) {
      scrollToBottom();
    }
  });
}

function fallbackCopy(text) {
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.append(textarea);
  textarea.select();
  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch {
    copied = false;
  }
  textarea.remove();
  return copied;
}

async function copyToClipboard(text) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Some contexts deny the async API; try the legacy path below.
    }
  }
  try {
    return fallbackCopy(text);
  } catch {
    return false;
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

  const imageDataUrls = attachments.map((attachment) => attachment.dataUrl);
  const content = imageDataUrls.length
    ? [
        { type: "text", text },
        ...imageDataUrls.map((url) => ({
          type: "image_url",
          image_url: { url },
        })),
      ]
    : text;

  rememberPrompt(text);
  input.value = "";
  sendButton.classList.remove("composer__send--sent");
  void sendButton.offsetWidth;
  sendButton.classList.add("composer__send--sent");

  appendMessage("user", text, imageDataUrls);
  autoScroll = true;
  scrollToBottom();

  const userEntry = conversation.addUser(content);
  clearAttachments();
  const version = conversation.version;
  const { messages, trimmed } = conversation.context(maxMessages);
  let estimatedInputTokens = estimateTokens(
    messages.map((message) => messageText(message)).join(""),
  );
  const requestModel = selectedModel || defaultModel;
  const requestBody = { messages };
  if (selectedModel) {
    requestBody.model = selectedModel;
  }
  const agent = agentsUI.active();
  if (agent) {
    // The server builds the real prompt from the agent; the client only sends
    // the raw conversation.
    requestBody.agent_id = agent.id;
  }
  contextNotice.hidden = !trimmed;
  renderContext();
  const queryEntry = logQuery(requestBody);

  const bubble = appendMessage("assistant", "Thinking...");
  bubble.classList.add("message--thinking");
  const textNode = bubble.querySelector(".message__text");

  let started = false;
  let refused = false;
  let partial = "";
  let outcome = "error";
  let usage = null;
  let errorDetail = null;

  const current = new AbortController();
  controller = current;
  setStreaming(true);
  const startedAt = performance.now();

  try {
    const response = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // The whole history of the current chat is sent with every request.
      body: JSON.stringify(requestBody),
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
              if (requestModel && !refused) {
                // The model really answered: remember it for the next visit.
                saveLastModel(requestModel);
              }
              bubble.classList.remove("message--thinking");
              textNode.classList.add("message__text--markdown");
              textNode.textContent = "";
            }
            partial += payload.content;
            scheduleMarkdownRender(textNode, partial);
          } else if (payload && payload.type === "sources") {
            // Agent chat: provenance of the chunks used to build the prompt.
            queryEntry.sources = payload;
            refused = payload.refused === true;
            sourcesUI.render(bubble, payload);
            renderQueries();
          } else if (
            payload &&
            payload.type === "prompt" &&
            Array.isArray(payload.messages)
          ) {
            // Agent chat: the exact messages the server sent to the model.
            queryEntry.prompt = payload;
            agentOverheadChars =
              JSON.stringify(payload.messages).length -
              JSON.stringify(messages).length;
            estimatedInputTokens = estimateTokens(
              promptInspector.toPlainText(payload),
            );
            renderQueries();
            renderContext();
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
      errorDetail =
        error instanceof Error ? error.message : "Something went wrong.";
      if (!started) {
        bubble.remove();
      }
      appendMessage("error", errorDetail);
    }
  } finally {
    const elapsedMs = performance.now() - startedAt;

    if (markdownFrame !== null) {
      cancelAnimationFrame(markdownFrame);
      markdownFrame = null;
    }
    if (started) {
      textNode.innerHTML = renderMarkdown(partial);
    }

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

      if (!refused && (started || usage)) {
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
          requestModel,
        );
      }
    }

    if (queries.includes(queryEntry)) {
      queryEntry.response = buildResponsePayload(
        outcome,
        requestModel,
        partial,
        usage,
        estimatedInputTokens,
        started,
        elapsedMs,
        errorDetail,
      );
      if (refused) {
        // A refusal is not an answer: no token counts in the log either.
        delete queryEntry.response.usage;
      }
      renderQueries();
    }

    if (!started) {
      bubble.remove();
    }
    renderContext();
    input.focus();

    // Refresh the catalogue so the running dots reflect the model just used.
    if (modelMenu.hidden) {
      loadModels();
    }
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
  agentOverheadChars = null;
  historyIndex = null;
  promptDraft = "";
  clearAttachments();

  metrics.inputTokens = 0;
  metrics.outputTokens = 0;
  metrics.estimated = false;
  renderMetrics();

  queries.length = 0;
  renderQueries();
  renderContext();

  selectedModel = preferredModel();
  renderModelPicker();

  setStreaming(false);
  updateEmptyState();
  input.focus();
}

function handleAgentSelected() {
  // Another agent means another context, so the conversation starts over.
  startNewChat();
  updateImageSupport();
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

messageList.addEventListener("click", async (event) => {
  const button = event.target.closest(".code-block__copy");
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

modelButton.addEventListener("click", () => {
  setModelMenuOpen(modelMenu.hidden);
});

modelMenu.addEventListener("keydown", (event) => {
  const options = Array.from(modelOptions.querySelectorAll(".model-option"));
  if (options.length === 0) {
    return;
  }

  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    const index = options.indexOf(document.activeElement);
    const step = event.key === "ArrowDown" ? 1 : -1;
    const next = options[(index + step + options.length) % options.length];
    next.focus();
  } else if (event.key === "Escape") {
    event.preventDefault();
    setModelMenuOpen(false);
    modelButton.focus();
  }
});

document.addEventListener("click", (event) => {
  if (!modelMenu.hidden && !modelPicker.contains(event.target)) {
    setModelMenuOpen(false);
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !modelMenu.hidden) {
    setModelMenuOpen(false);
    modelButton.focus();
  }
});

imageButton.addEventListener("click", () => {
  imageInput.click();
});

imageInput.addEventListener("change", async () => {
  await addImageFiles(imageInput.files);
  imageInput.value = "";
});

let dragDepth = 0;

function hasFileDrag(event) {
  return Array.from(event.dataTransfer?.types ?? []).includes("Files");
}

chatElement.addEventListener("dragenter", (event) => {
  if (!hasFileDrag(event)) {
    return;
  }
  event.preventDefault();
  dragDepth += 1;
  chatElement.classList.add("chat--dragover");
});

chatElement.addEventListener("dragover", (event) => {
  if (!hasFileDrag(event)) {
    return;
  }
  event.preventDefault();
});

chatElement.addEventListener("dragleave", (event) => {
  if (!hasFileDrag(event)) {
    return;
  }
  dragDepth = Math.max(0, dragDepth - 1);
  if (dragDepth === 0) {
    chatElement.classList.remove("chat--dragover");
  }
});

chatElement.addEventListener("drop", async (event) => {
  if (!hasFileDrag(event)) {
    return;
  }
  event.preventDefault();
  dragDepth = 0;
  chatElement.classList.remove("chat--dragover");
  await addImageFiles(event.dataTransfer.files);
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
    return;
  }

  if (
    (event.key !== "ArrowUp" && event.key !== "ArrowDown") ||
    event.shiftKey ||
    event.ctrlKey ||
    event.altKey ||
    event.metaKey ||
    event.isComposing ||
    promptHistory.length === 0
  ) {
    return;
  }

  if (event.key === "ArrowUp") {
    event.preventDefault();
    if (historyIndex === null) {
      // Start navigating: keep whatever was in the box as the draft.
      promptDraft = input.value;
      historyIndex = promptHistory.length - 1;
    } else if (historyIndex > 0) {
      historyIndex -= 1;
    }
    setHistoryText(promptHistory[historyIndex]);
    return;
  }

  // Down moves towards newer prompts, and past the newest one to the draft.
  if (historyIndex === null) {
    return;
  }
  event.preventDefault();
  if (historyIndex < promptHistory.length - 1) {
    historyIndex += 1;
    setHistoryText(promptHistory[historyIndex]);
    return;
  }
  const draft = promptDraft;
  historyIndex = null;
  promptDraft = "";
  setHistoryText(draft);
});

input.addEventListener("input", () => {
  if (!settingHistoryText && historyIndex !== null) {
    // Editing a recalled prompt turns it into the new draft.
    historyIndex = null;
    promptDraft = input.value;
  }
  updateSendButton();
});

sendButton.addEventListener("animationend", () => {
  sendButton.classList.remove("composer__send--sent");
});

renderMetrics();
renderQueries();
renderContext();
setSidebarOpen(true);
renderModelPicker();
renderAttachments();
agentsUI.init({
  getDefaultTemplate: () => defaultPromptTemplate,
  getRagDefaults: () => ragDefaults,
  hasConversation: () => conversation.length > 0 || controller !== null,
  onSelect: handleAgentSelected,
  onRefresh: () => {
    updateEmptyState();
    updateImageSupport();
  },
});
loadConfig();
loadModels();
updateEmptyState();
updateSendButton();
input.focus();