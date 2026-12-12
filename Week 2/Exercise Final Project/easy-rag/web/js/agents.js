/**
 * Agents UI: the header selector, the active-agent strip and the "Manage
 * agents" dialog. It talks to /api/agents and tells app.js when the active
 * agent changes. All agent data is rendered with textContent.
 *
 * The settings fields and the documents section live in this form; the drop
 * area, upload queue and document list are handled by documentsUI.
 *
 * It relies on `errorMessage` (app.js), which is only called at runtime, after
 * all scripts have loaded.
 */
const agentsUI = (() => {
  const picker = document.getElementById("agent-picker");
  const pickerButton = document.getElementById("agent-button");
  const pickerValue = document.getElementById("agent-value");
  const pickerMenu = document.getElementById("agent-menu");
  const pickerOptions = document.getElementById("agent-options");
  const manageButton = document.getElementById("manage-agents");
  const strip = document.getElementById("agent-strip");
  const badge = document.getElementById("agent-badge");
  const hint = document.getElementById("agent-hint");

  const dialog = document.getElementById("agent-dialog");
  const closeButton = document.getElementById("agent-dialog-close");
  const newButton = document.getElementById("agent-new");
  const list = document.getElementById("agent-list");
  const form = document.getElementById("agent-form");
  const formTitle = document.getElementById("agent-form-title");
  const nameInput = document.getElementById("agent-name");
  const systemPromptInput = document.getElementById("agent-system-prompt");
  const templateInput = document.getElementById("agent-template");
  const topKInput = document.getElementById("agent-top-k");
  const thresholdInput = document.getElementById("agent-threshold");
  const strategyInput = document.getElementById("agent-chunk-strategy");
  const chunkSizeInput = document.getElementById("agent-chunk-size");
  const chunkOverlapInput = document.getElementById("agent-chunk-overlap");
  const headingLevelInput = document.getElementById("agent-heading-level");
  const message = document.getElementById("agent-form-message");
  const saveButton = document.getElementById("agent-save");
  const deleteButton = document.getElementById("agent-delete");

  const savedDialog = document.getElementById("saved-dialog");
  const savedMessage = document.getElementById("saved-message");
  const savedDetail = document.getElementById("saved-detail");
  const savedAccept = document.getElementById("saved-accept");

  const CONTEXT = "{context}";
  const USER_INPUT = "{user_input}";
  const DEFAULT_RAG = {
    chunkStrategy: "chars",
    chunkSize: 800,
    chunkOverlap: 100,
    chunkHeadingLevel: 2,
    topK: 4,
    threshold: 0.55,
  };

  let options = {
    getDefaultTemplate: () => "",
    getRagDefaults: () => DEFAULT_RAG,
    hasConversation: () => false,
    onSelect: () => {},
    onRefresh: () => {},
  };
  let agents = [];
  let activeId = null;
  let listFailed = false;
  let editingId = null;
  let opener = null;
  let saving = false;
  let uploading = false;

  function active() {
    return agents.find((agent) => agent.id === activeId) ?? null;
  }

  function documentCount(agent) {
    const count = Number(agent?.document_count);
    return Number.isInteger(count) && count > 0 ? count : 0;
  }

  function documentLabel(agent) {
    const count = documentCount(agent);
    if (count === 0) {
      return "No documents yet";
    }
    return count === 1 ? "1 document" : `${count} documents`;
  }

  async function request(path, init = {}) {
    const response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
    });
    if (response.status === 204) {
      return null;
    }
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(errorMessage(data, response.status));
    }
    return data;
  }

  function setPickerOpen(open) {
    pickerMenu.hidden = !open;
    pickerButton.setAttribute("aria-expanded", String(open));
    if (open) {
      const selected = pickerOptions.querySelector('[aria-selected="true"]');
      (selected || pickerOptions.firstElementChild)?.focus();
    }
  }

  function renderPicker() {
    const current = active();
    pickerValue.textContent = current ? current.name : "No agent";
    pickerButton.title = current ? `Agent: ${current.name}` : "Agent: No agent";
    pickerButton.setAttribute(
      "aria-label",
      current ? `Agent: ${current.name}` : "Agent: No agent",
    );

    pickerOptions.replaceChildren();
    const entries = [{ id: null, name: "No agent" }, ...agents];
    entries.forEach((agent) => {
      const option = document.createElement("button");
      option.type = "button";
      option.className = "agent-picker__option";
      option.setAttribute("role", "option");
      option.setAttribute(
        "aria-selected",
        String((agent.id ?? null) === activeId),
      );

      const name = document.createElement("span");
      name.className = "agent-picker__option-name";
      name.textContent = agent.name;
      option.append(name);

      if (agent.id) {
        const meta = document.createElement("span");
        meta.className = "agent-picker__option-meta";
        meta.textContent = documentLabel(agent);
        option.append(meta);
      }

      option.addEventListener("click", () => {
        setPickerOpen(false);
        choose(agent.id ?? null);
      });
      pickerOptions.append(option);
    });
  }

  function renderStrip() {
    const agent = active();
    strip.classList.toggle("agent-strip--error", listFailed && !agent);

    if (listFailed && !agent) {
      badge.textContent = "Could not load agents.";
      hint.textContent = "Open Manage agents to retry.";
      strip.hidden = false;
      return;
    }
    if (!agent) {
      strip.hidden = true;
      return;
    }

    badge.textContent = `${agent.name} · ${documentLabel(agent)}`;
    hint.textContent =
      documentCount(agent) === 0
        ? "This agent has no documents yet. Add some in Manage agents."
        : "";
    strip.hidden = false;
  }

  function renderList() {
    list.replaceChildren();
    agents.forEach((agent) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "agent-list__item";
      if (agent.id === editingId) {
        button.setAttribute("aria-current", "true");
      }

      const name = document.createElement("span");
      name.className = "agent-list__name";
      name.textContent = agent.name;

      const meta = document.createElement("span");
      meta.className = "agent-list__meta";
      const parts = [documentLabel(agent)];
      if (agent.id === activeId) {
        parts.push("active");
      }
      meta.textContent = parts.join(" · ");

      button.append(name, meta);
      button.addEventListener("click", () => openAgent(agent.id));
      item.append(button);
      list.append(item);
    });
  }

  function renderAll() {
    renderPicker();
    renderStrip();
    renderList();
  }

  function showMessage(text, kind) {
    message.textContent = text;
    message.hidden = !text;
    message.classList.toggle("agent-form__message--ok", kind === "ok");
    message.setAttribute("role", kind === "ok" ? "status" : "alert");
  }

  function updateControls() {
    const disabled = saving || uploading;
    [saveButton, deleteButton, newButton].forEach((button) => {
      button.disabled = disabled;
    });
  }

  function plural(count, one, many) {
    return `${count} ${count === 1 ? one : many}`;
  }

  function showSaved(name, uploads = {}, uploadError = null) {
    savedMessage.textContent = `Agent "${name}" was saved successfully.`;

    const lines = [];
    if (uploadError) {
      lines.push(`The uploads did not finish: ${uploadError}`);
    } else {
      if (uploads.uploaded > 0) {
        lines.push(
          `${plural(uploads.uploaded, "document", "documents")} ingested.`,
        );
      }
      if (uploads.failed > 0) {
        lines.push(
          `${plural(uploads.failed, "file", "files")} could not be uploaded.`,
        );
        (uploads.errors ?? []).forEach((failure) => {
          lines.push(`${failure.name}: ${failure.detail}`);
        });
      }
      if (uploads.cancelled > 0) {
        lines.push(
          uploads.uploaded > 0
            ? `Uploads cancelled after ${plural(
                uploads.uploaded,
                "document",
                "documents",
              )}.`
            : "Uploads cancelled; no documents were uploaded.",
        );
      }
    }

    const failed = Boolean(uploadError) || (uploads.failed ?? 0) > 0;
    savedDetail.textContent = lines.join("\n");
    savedDetail.hidden = lines.length === 0;
    savedDetail.classList.toggle("saved-dialog__detail--error", failed);

    savedDialog.showModal();
    savedAccept.focus();
  }

  function numberValue(input) {
    return input.value.trim() === "" ? NaN : Number(input.value);
  }

  function updateStrategyFields() {
    const sections = strategyInput.value === "sections";
    headingLevelInput.disabled = !sections;
    headingLevelInput.title = sections
      ? "Headings at this level or shallower start a new chunk."
      : "Only used by the sections strategy.";
  }

  function fillSettings(agent) {
    const defaults = { ...DEFAULT_RAG, ...options.getRagDefaults() };
    const pick = (key, fallback) =>
      agent && agent[key] !== null && agent[key] !== undefined
        ? agent[key]
        : fallback;

    topKInput.value = String(pick("top_k", defaults.topK));
    thresholdInput.value = String(pick("threshold", defaults.threshold));
    strategyInput.value = String(
      pick("chunk_strategy", defaults.chunkStrategy),
    );
    chunkSizeInput.value = String(pick("chunk_size", defaults.chunkSize));
    chunkOverlapInput.value = String(
      pick("chunk_overlap", defaults.chunkOverlap),
    );
    headingLevelInput.value = String(
      pick("chunk_heading_level", defaults.chunkHeadingLevel),
    );
    updateStrategyFields();
  }

  function fillForm(agent, { keepDocuments = false } = {}) {
    editingId = agent ? agent.id : null;
    formTitle.textContent = agent ? "Edit agent" : "New agent";
    nameInput.value = agent ? agent.name : "";
    systemPromptInput.value = agent ? agent.system_prompt : "";
    templateInput.value = agent ? agent.prompt_template : options.getDefaultTemplate();
    fillSettings(agent);
    deleteButton.hidden = !agent;
    showMessage("", "error");
    renderList();
    if (keepDocuments) {
      // The queue and the document list already reflect the uploads; keep the
      // per-file statuses visible instead of reloading the agent from scratch.
      documentsUI.setAgentId(agent ? agent.id : null);
    } else {
      documentsUI.setAgent(agent);
    }
  }

  async function refresh() {
    try {
      agents = await request("/api/agents");
      listFailed = false;
    } catch {
      listFailed = true;
    }

    if (activeId !== null && !agents.some((agent) => agent.id === activeId)) {
      if (!listFailed) {
        activeId = null;
        options.onSelect(null);
      }
    }
    renderAll();
    options.onRefresh();
  }

  async function openAgent(id) {
    showMessage("", "error");
    try {
      fillForm(await request(`/api/agents/${encodeURIComponent(id)}`));
    } catch (error) {
      showMessage(error.message, "error");
    }
  }

  function validate(values) {
    if (!values.name) {
      return "Give the agent a name.";
    }
    if (!values.systemPrompt) {
      return "Write a system prompt.";
    }
    const missing = [CONTEXT, USER_INPUT].filter(
      (placeholder) => !values.template.includes(placeholder),
    );
    if (missing.length > 0) {
      return `The prompt template must contain ${missing.join(" and ")}.`;
    }
    if (!Number.isInteger(values.topK) || values.topK < 1 || values.topK > 20) {
      return "Top K must be a whole number between 1 and 20.";
    }
    if (
      !Number.isFinite(values.threshold) ||
      values.threshold < 0 ||
      values.threshold > 1
    ) {
      return "The similarity threshold must be between 0 and 1.";
    }
    if (values.strategy !== "chars" && values.strategy !== "sections") {
      return "Choose a chunking strategy.";
    }
    if (
      !Number.isInteger(values.chunkSize) ||
      values.chunkSize < 100
    ) {
      return "Chunk size must be a whole number of at least 100 characters.";
    }
    if (!Number.isInteger(values.chunkOverlap) || values.chunkOverlap < 0) {
      return "Chunk overlap must be a whole number of 0 or more.";
    }
    if (values.chunkOverlap >= values.chunkSize) {
      return "Chunk overlap must be smaller than the chunk size.";
    }
    if (
      !Number.isInteger(values.headingLevel) ||
      values.headingLevel < 1 ||
      values.headingLevel > 6
    ) {
      return "Heading level must be a whole number between 1 and 6.";
    }
    return null;
  }

  function readValues() {
    return {
      name: nameInput.value.trim(),
      systemPrompt: systemPromptInput.value.trim(),
      template: templateInput.value,
      topK: numberValue(topKInput),
      threshold: numberValue(thresholdInput),
      strategy: strategyInput.value,
      chunkSize: numberValue(chunkSizeInput),
      chunkOverlap: numberValue(chunkOverlapInput),
      headingLevel: numberValue(headingLevelInput),
    };
  }

  async function save(event) {
    event.preventDefault();
    if (saving || uploading) {
      return;
    }

    const values = readValues();
    const problem = validate(values);
    if (problem) {
      showMessage(problem, "error");
      return;
    }

    saving = true;
    updateControls();
    showMessage("", "error");
    let savedName = values.name;

    try {
      const body = JSON.stringify({
        name: values.name,
        system_prompt: values.systemPrompt,
        prompt_template: values.template,
        top_k: values.topK,
        threshold: values.threshold,
        chunk_strategy: values.strategy,
        chunk_size: values.chunkSize,
        chunk_overlap: values.chunkOverlap,
        chunk_heading_level: values.headingLevel,
      });
      const saved = editingId
        ? await request(`/api/agents/${encodeURIComponent(editingId)}`, {
            method: "PUT",
            body,
          })
        : await request("/api/agents", { method: "POST", body });
      editingId = saved.id;
      savedName = saved.name;

      // The settings are saved: close the form and show progress on its own.
      dialog.close();

      let uploads = { uploaded: 0, failed: 0, cancelled: 0, errors: [] };
      let uploadError = null;
      try {
        // Files dropped before the first save wait here until the agent exists.
        uploads = await documentsUI.uploadPending(saved.id);
      } catch (error) {
        uploadError =
          error instanceof Error ? error.message : "The uploads failed.";
      }
      documentsUI.closeUploads();
      await refresh();
      showSaved(savedName, uploads, uploadError);
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      saving = false;
      updateControls();
    }
  }

  async function deleteAgent() {
    if (!editingId || saving || uploading) {
      return;
    }
    const agent = agents.find((entry) => entry.id === editingId);
    const name = agent ? agent.name : "this agent";
    const count = documentCount(agent);
    const target =
      count > 0
        ? `"${name}" and its ${plural(count, "document", "documents")}`
        : `"${name}"`;
    const confirmed = await confirmUI.ask({
      title: "Delete agent",
      message: `${target} will be deleted. This cannot be undone.`,
      acceptLabel: "Delete",
      danger: true,
    });
    if (!confirmed) {
      return;
    }

    saving = true;
    updateControls();
    const deletedId = editingId;
    try {
      await request(`/api/agents/${encodeURIComponent(deletedId)}`, {
        method: "DELETE",
      });
      if (deletedId === activeId) {
        activeId = null;
        options.onSelect(null);
      }
      await refresh();
      fillForm(null);
      showMessage("Agent deleted.", "ok");
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      saving = false;
      updateControls();
    }
  }

  async function choose(id) {
    const next = id || null;
    if (next === activeId) {
      return;
    }
    if (options.hasConversation()) {
      const confirmed = await confirmUI.ask({
        title: "Start a new chat?",
        message: "Switching agent starts a new chat. Continue?",
        acceptLabel: "Continue",
        danger: false,
      });
      if (!confirmed) {
        renderPicker();
        pickerButton.focus();
        return;
      }
    }
    activeId = next;
    setPickerOpen(false);
    renderAll();
    options.onSelect(active());
  }

  async function openDialog() {
    opener = document.activeElement;
    dialog.showModal();
    await refresh();
    if (editingId && agents.some((agent) => agent.id === editingId)) {
      await openAgent(editingId);
    } else if (activeId) {
      await openAgent(activeId);
    } else {
      fillForm(null);
    }
    nameInput.focus();
  }

  function init(userOptions) {
    options = { ...options, ...userOptions };

    pickerButton.addEventListener("click", () => {
      setPickerOpen(pickerMenu.hidden);
    });
    pickerMenu.addEventListener("keydown", (event) => {
      const options = Array.from(
        pickerOptions.querySelectorAll(".agent-picker__option"),
      );
      if (options.length === 0) {
        return;
      }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const index = options.indexOf(document.activeElement);
        const step = event.key === "ArrowDown" ? 1 : -1;
        options[(index + step + options.length) % options.length].focus();
      } else if (event.key === "Escape") {
        event.preventDefault();
        setPickerOpen(false);
        pickerButton.focus();
      }
    });
    document.addEventListener("click", (event) => {
      if (!pickerMenu.hidden && !picker.contains(event.target)) {
        setPickerOpen(false);
      }
    });
    manageButton.addEventListener("click", openDialog);
    closeButton.addEventListener("click", () => dialog.close());
    newButton.addEventListener("click", () => {
      if (saving || uploading) {
        return;
      }
      fillForm(null);
      nameInput.focus();
    });
    form.addEventListener("submit", save);
    deleteButton.addEventListener("click", deleteAgent);
    strategyInput.addEventListener("change", updateStrategyFields);

    documentsUI.init({
      onUploaded: () => {
        void refresh();
      },
      onUploadingChange: (value) => {
        uploading = value;
        updateControls();
      },
      onDeleted: () => {
        showMessage("Document deleted.", "ok");
        void refresh();
      },
      onDeleteError: (text) => {
        showMessage(text, "error");
      },
    });

    dialog.addEventListener("click", (event) => {
      // A click on the backdrop targets the dialog element itself.
      if (event.target === dialog) {
        dialog.close();
      }
    });
    dialog.addEventListener("close", () => {
      const target = opener && opener.isConnected ? opener : manageButton;
      target.focus();
      opener = null;
    });

    savedAccept.addEventListener("click", () => savedDialog.close());
    savedDialog.addEventListener("click", (event) => {
      if (event.target === savedDialog) {
        savedDialog.close();
      }
    });
    savedDialog.addEventListener("close", () => {
      manageButton.focus();
    });

    updateControls();
    return refresh();
  }

  return { init, active };
})();
