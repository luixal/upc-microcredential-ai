/**
 * Documents section of the agent dialog: the multi-file drop area, the upload
 * popup with its queue, and the list of ingested documents. It talks to
 * /api/agents/{id}/documents and renders every server value with textContent.
 *
 * Uploads run one request per file in a modal popup, so the progress list never
 * grows the agent dialog. A Cancel button stops the remaining files and aborts
 * the request in flight.
 *
 * It relies on `errorMessage` (app.js), `uiLinks` (links.js) and `previewUI`
 * (preview.js), which are only called at runtime, after all scripts have loaded.
 */
const documentsUI = (() => {
  const dropArea = document.getElementById("agent-drop");
  const fileInput = document.getElementById("agent-files");
  const dropHint = document.getElementById("agent-drop-hint");
  const uploadNote = document.getElementById("agent-upload-note");
  const documentsList = document.getElementById("agent-documents");
  const documentsEmpty = document.getElementById("agent-documents-empty");

  const uploadDialog = document.getElementById("upload-dialog");
  const uploadList = document.getElementById("upload-dialog-list");
  const uploadSummary = document.getElementById("upload-dialog-summary");
  const uploadCancel = document.getElementById("upload-cancel");
  const uploadClose = document.getElementById("upload-close");

  const DEFAULT_MAX_UPLOAD_MB = 20;

  let allowedExtensions = [];
  let maxUploadMb = DEFAULT_MAX_UPLOAD_MB;
  let maxBytes = DEFAULT_MAX_UPLOAD_MB * 1024 * 1024;
  let agentId = null;
  let queue = [];
  let documents = [];
  let processing = false;
  let cancelled = false;
  let dropDepth = 0;
  let options = {
    onUploaded: () => {},
    onUploadingChange: () => {},
    onDeleted: () => {},
    onDeleteError: () => {},
  };

  function plural(count, one, many) {
    return `${count} ${count === 1 ? one : many}`;
  }

  function formatChunks(count) {
    const value = Number(count);
    if (!Number.isFinite(value) || value < 0) {
      return "? chunks";
    }
    return plural(value, "chunk", "chunks");
  }

  function formatDate(value) {
    if (typeof value !== "string" || !value) {
      return "";
    }
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
  }

  function trashIcon() {
    const namespace = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(namespace, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    [
      "M3 6h18",
      "M8 6V4h8v2",
      "m19 6-1 14H6L5 6",
      "M10 11v5M14 11v5",
    ].forEach((definition) => {
      const path = document.createElementNS(namespace, "path");
      path.setAttribute("d", definition);
      svg.append(path);
    });
    return svg;
  }

  function strategyLabel(record) {
    const strategy = String(record.chunking_strategy ?? "");
    const params = String(record.chunking_params ?? "");
    if (!strategy) {
      return params;
    }
    return params ? `${strategy} (${params})` : strategy;
  }

  function renderQueue() {
    uploadList.replaceChildren();
    uploadList.hidden = queue.length === 0;

    queue.forEach((entry) => {
      const item = document.createElement("li");
      item.className = `agent-queue__item agent-queue__item--${entry.status}`;

      const name = document.createElement("span");
      name.className = "agent-queue__name";
      name.textContent = entry.name;

      const status = document.createElement("span");
      status.className = "agent-queue__status";
      if (entry.status === "queued") {
        status.textContent = "Queued";
      } else if (entry.status === "ingesting") {
        status.textContent = "Ingesting…";
      } else if (entry.status === "done") {
        status.textContent = `Done · ${formatChunks(entry.chunks)}`;
      } else {
        status.textContent = entry.detail || "Failed.";
      }

      item.append(name, status);
      uploadList.append(item);
    });

    const total = queue.length;
    const done = queue.filter((entry) => entry.status === "done").length;
    const failed = queue.filter((entry) => entry.status === "error").length;
    const stopped = queue.filter((entry) => entry.status === "cancelled").length;
    const processed = done + failed + stopped;

    if (processing) {
      uploadSummary.textContent = cancelled
        ? `Cancelling after the current file (${done} of ${total} uploaded)…`
        : `Uploading ${processed} of ${total} files…`;
    } else if (stopped > 0) {
      uploadSummary.textContent =
        `Uploads cancelled. ${done} of ${total} files uploaded.`;
    } else if (failed > 0) {
      uploadSummary.textContent =
        `${done} uploaded, ${failed} failed.`;
    } else if (done > 0) {
      uploadSummary.textContent = `${done} uploaded.`;
    } else if (total > 0) {
      uploadSummary.textContent = `${plural(total, "file", "files")} rejected.`;
    } else {
      uploadSummary.textContent = "";
    }

    const hasQueued = queue.some((entry) => entry.status === "queued");
    uploadCancel.hidden = !processing || !hasQueued;
    uploadCancel.disabled = cancelled;
    uploadCancel.textContent = "Cancel remaining";
    uploadClose.hidden = processing;
  }

  function updateUploadNote() {
    const ready = queue.filter((entry) => entry.status === "queued").length;
    const rejected = queue.filter((entry) => entry.status === "error");
    const parts = [];

    if (processing && queue.length > 0) {
      parts.push(
        cancelled
          ? "Cancelling after the current file…"
          : `Uploading ${plural(queue.length, "file", "files")}…`,
      );
    } else if (ready > 0) {
      parts.push(
        `${plural(ready, "file", "files")} ready. They will be uploaded when you save.`,
      );
    }

    rejected.forEach((entry) => {
      parts.push(`${entry.name}: ${entry.detail}`);
    });

    uploadNote.textContent = parts.join(" ");
    uploadNote.hidden = parts.length === 0;
  }

  function renderDocuments() {
    documentsList.replaceChildren();
    documentsEmpty.hidden = documents.length > 0;

    documents.forEach((record) => {
      const item = document.createElement("li");
      item.className = "agent-document";

      const head = document.createElement("div");
      head.className = "agent-document__head";

      const name = uiLinks.create(
        record.doc_url,
        String(record.filename ?? record.title ?? "Document"),
        "agent-document__name",
      );
      if (record.title) {
        name.title = String(record.title);
      }

      const markdown = document.createElement("button");
      markdown.type = "button";
      markdown.className = "agent-document__link";
      markdown.textContent = "Markdown";
      if (uiLinks.isStatic(record.md_url)) {
        markdown.addEventListener("click", () => {
          previewUI.openUrl({
            title: String(record.title || record.filename || "Document"),
            url: record.md_url,
          });
        });
      } else {
        markdown.disabled = true;
      }

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "agent-document__delete";
      const label = String(record.filename ?? record.title ?? "document");
      remove.title = `Delete ${label}`;
      remove.setAttribute("aria-label", `Delete ${label}`);
      remove.append(trashIcon());
      remove.addEventListener("click", () => {
        void deleteDocument(record, remove);
      });

      head.append(name, markdown, remove);

      const meta = document.createElement("p");
      meta.className = "agent-document__meta";
      const parts = [];
      if (record.title && record.title !== record.filename) {
        parts.push(String(record.title));
      }
      parts.push(formatChunks(record.chunk_count));
      const strategy = strategyLabel(record);
      if (strategy) {
        parts.push(strategy);
      }
      const date = formatDate(record.ingested_at);
      if (date) {
        parts.push(date);
      }
      meta.textContent = parts.join(" · ");

      item.append(head, meta);
      documentsList.append(item);
    });
  }

  async function deleteDocument(record, button) {
    if (!agentId || button.disabled) {
      return;
    }
    const name = String(record.filename ?? record.title ?? "this document");
    const confirmed = await confirmUI.ask({
      title: "Delete document",
      message:
        `"${name}" will be removed with its stored files and chunks. ` +
        "This cannot be undone.",
      acceptLabel: "Delete",
      danger: true,
    });
    if (!confirmed) {
      return;
    }

    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(
        `/api/agents/${encodeURIComponent(agentId)}/documents/` +
          encodeURIComponent(record.id),
        { method: "DELETE" },
      );
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(errorMessage(data, response.status));
      }
      documents = documents.filter((entry) => entry.id !== record.id);
      renderDocuments();
      options.onDeleted(record);
    } catch (error) {
      button.disabled = false;
      button.removeAttribute("aria-busy");
      options.onDeleteError(
        error instanceof Error ? error.message : "The document could not be deleted.",
      );
    }
  }

  async function loadDocuments(target) {
    try {
      const response = await fetch(
        `/api/agents/${encodeURIComponent(target)}/documents`,
      );
      if (!response.ok) {
        return;
      }
      const data = await response.json();
      if (agentId === target) {
        documents = Array.isArray(data) ? data : [];
        renderDocuments();
      }
    } catch {
      // The empty list is a fine fallback; uploads report their own errors.
    }
  }

  /** Show another agent and start from an empty queue. */
  function setAgent(agent) {
    agentId = agent ? agent.id : null;
    queue = [];
    documents = [];
    renderQueue();
    updateUploadNote();
    renderDocuments();
    if (agentId) {
      void loadDocuments(agentId);
    }
  }

  /** Point the queue at a just-saved agent without dropping queued files. */
  function setAgentId(id) {
    if (agentId !== id) {
      agentId = id;
      documents = [];
      renderDocuments();
    }
    updateUploadNote();
  }

  function validate(file) {
    const name = file.name || "Unnamed file";
    if (allowedExtensions.length > 0) {
      const dot = name.lastIndexOf(".");
      const extension = dot === -1 ? "" : name.slice(dot).toLowerCase();
      if (!allowedExtensions.includes(extension)) {
        return {
          problem: `Unsupported file type. Allowed: ${allowedExtensions.join(", ")}.`,
        };
      }
    }
    if (file.size === 0) {
      return { problem: "The file is empty." };
    }
    if (file.size > maxBytes) {
      return { problem: `The file is too large (max ${maxUploadMb} MB).` };
    }
    return null;
  }

  function openUploadDialog() {
    cancelled = false;
    uploadCancel.disabled = false;
    if (!uploadDialog.open) {
      uploadDialog.showModal();
    }
    renderQueue();
    updateUploadNote();
  }

  function addFiles(files) {
    Array.from(files ?? []).forEach((file) => {
      const name = file.name || "Unnamed file";
      const invalid = validate(file);
      queue.push({
        file,
        name,
        status: invalid ? "error" : "queued",
        detail: invalid ? invalid.problem : "",
        chunks: 0,
      });
    });

    renderQueue();
    updateUploadNote();
  }

  async function upload(target, file) {
    const body = new FormData();
    body.append("file", file, file.name);
    const response = await fetch(
      `/api/agents/${encodeURIComponent(target)}/documents`,
      { method: "POST", body },
    );
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(errorMessage(data, response.status));
    }
    return data;
  }

  function collectResult(result) {
    const errors = queue.filter((entry) => entry.status === "error");
    result.failed = errors.length;
    result.errors = errors.map((entry) => ({
      name: entry.name,
      detail: entry.detail,
    }));
    result.cancelled = queue.filter(
      (entry) => entry.status === "cancelled",
    ).length;
    return result;
  }

  async function processQueue() {
    const result = { uploaded: 0, failed: 0, cancelled: 0, errors: [] };
    if (processing) {
      return result;
    }
    if (!queue.some((entry) => entry.status === "queued")) {
      renderQueue();
      updateUploadNote();
      return collectResult(result);
    }

    cancelled = false;
    processing = true;
    openUploadDialog();
    options.onUploadingChange(true);

    try {
      while (!cancelled) {
        const entry = queue.find((item) => item.status === "queued");
        if (!entry) {
          break;
        }
        const target = agentId;
        if (!target) {
          // The agent is not saved yet: the files wait for Save.
          break;
        }

        entry.status = "ingesting";
        renderQueue();
        updateUploadNote();
        try {
          const record = await upload(target, entry.file);
          entry.status = "done";
          entry.chunks = record.chunk_count;
          result.uploaded += 1;
          if (agentId === target) {
            documents = [record, ...documents];
            renderDocuments();
          }
          options.onUploaded(record);
        } catch (error) {
          entry.status = "error";
          entry.detail =
            error instanceof Error ? error.message : "The upload failed.";
        }
        renderQueue();
        updateUploadNote();
      }
    } finally {
      if (cancelled) {
        queue.forEach((entry) => {
          if (entry.status === "queued") {
            entry.status = "cancelled";
            entry.detail = "Cancelled.";
          }
        });
      }
      processing = false;
      options.onUploadingChange(false);
      renderQueue();
      updateUploadNote();
    }
    return collectResult(result);
  }

  /** Upload whatever is queued for the agent; one request per file. */
  async function uploadPending(id) {
    setAgentId(id);
    return processQueue();
  }

  /** Close the progress popup once the save flow is done with it. */
  function closeUploads() {
    if (uploadDialog.open && !processing) {
      uploadDialog.close();
    }
  }

  function cancelUploads() {
    if (!processing) {
      uploadDialog.close();
      return;
    }
    if (cancelled || !queue.some((entry) => entry.status === "queued")) {
      return;
    }
    // The file in flight is allowed to finish (the server may already be
    // ingesting it); only the queued files are cancelled.
    cancelled = true;
    queue.forEach((entry) => {
      if (entry.status === "queued") {
        entry.status = "cancelled";
        entry.detail = "Cancelled.";
      }
    });
    renderQueue();
    updateUploadNote();
  }

  function configure(config) {
    if (Array.isArray(config.allowedExtensions)) {
      allowedExtensions = config.allowedExtensions
        .filter((extension) => typeof extension === "string" && extension)
        .map((extension) => extension.toLowerCase());
    }
    const limit = Number(config.maxUploadMb);
    if (Number.isFinite(limit) && limit > 0) {
      maxUploadMb = limit;
    }
    maxBytes = maxUploadMb * 1024 * 1024;

    fileInput.accept = allowedExtensions.join(",");
    const types = allowedExtensions
      .map((extension) => extension.replace(/^\./, "").toUpperCase())
      .join(", ");
    dropHint.textContent = types
      ? `${types} · up to ${maxUploadMb} MB each`
      : `Up to ${maxUploadMb} MB per file`;
  }

  function openPicker() {
    fileInput.value = "";
    fileInput.click();
  }

  function isFileDrag(event) {
    return Array.from(event.dataTransfer?.types ?? []).includes("Files");
  }

  function init(handlers) {
    options = { ...options, ...handlers };

    dropArea.addEventListener("click", openPicker);
    dropArea.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") {
        return;
      }
      event.preventDefault();
      openPicker();
    });

    fileInput.addEventListener("change", () => {
      addFiles(fileInput.files);
      fileInput.value = "";
    });

    dropArea.addEventListener("dragenter", (event) => {
      if (!isFileDrag(event)) {
        return;
      }
      event.preventDefault();
      dropDepth += 1;
      dropArea.classList.add("agent-drop--over");
    });

    dropArea.addEventListener("dragover", (event) => {
      if (!isFileDrag(event)) {
        return;
      }
      event.preventDefault();
    });

    dropArea.addEventListener("dragleave", (event) => {
      if (!isFileDrag(event)) {
        return;
      }
      dropDepth = Math.max(0, dropDepth - 1);
      if (dropDepth === 0) {
        dropArea.classList.remove("agent-drop--over");
      }
    });

    dropArea.addEventListener("drop", (event) => {
      if (!isFileDrag(event)) {
        return;
      }
      event.preventDefault();
      dropDepth = 0;
      dropArea.classList.remove("agent-drop--over");
      addFiles(event.dataTransfer.files);
    });

    uploadCancel.addEventListener("click", cancelUploads);
    uploadClose.addEventListener("click", () => uploadDialog.close());
    uploadDialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      cancelUploads();
    });
    uploadDialog.addEventListener("click", (event) => {
      if (event.target === uploadDialog && !processing) {
        uploadDialog.close();
      }
    });
    uploadDialog.addEventListener("close", () => {
      if (processing) {
        return;
      }
      queue = [];
      renderQueue();
      updateUploadNote();
    });

    dropHint.textContent = `Up to ${maxUploadMb} MB per file`;
  }

  return {
    init,
    configure,
    setAgent,
    setAgentId,
    uploadPending,
    closeUploads,
  };
})();
