/**
 * Agents UI: the header selector, the active-agent strip and the "Manage
 * agents" dialog. It talks to /api/agents and tells app.js when the active
 * agent changes. All agent data is rendered with textContent.
 *
 * It relies on two helpers defined in app.js, `errorMessage` and `formatSize`,
 * which are only called at runtime, after both scripts have loaded.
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
  const fileInput = document.getElementById("agent-file");
  const documentInfo = document.getElementById("agent-document-info");
  const removeDocumentButton = document.getElementById("agent-document-remove");
  const message = document.getElementById("agent-form-message");
  const saveButton = document.getElementById("agent-save");
  const deleteButton = document.getElementById("agent-delete");

  const CONTEXT = "{context}";
  const USER_INPUT = "{user_input}";
  const TEXT_FILE_NAME = /\.(txt|md|markdown|text)$/i;

  let options = {
    getDefaultTemplate: () => "",
    getMaxDocumentChars: () => 50000,
    hasConversation: () => false,
    onSelect: () => {},
    onRefresh: () => {},
  };
  let agents = [];
  let activeId = null;
  let listFailed = false;
  let editingId = null;
  let editingDocument = null;
  let opener = null;
  let busy = false;

  function active() {
    return agents.find((agent) => agent.id === activeId) ?? null;
  }

  function documentLabel(agent) {
    return agent.document_name
      ? `${agent.document_name} (${formatSize(agent.document_chars)})`
      : null;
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
        meta.textContent = documentLabel(agent) ?? "No document";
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

    const doc = documentLabel(agent);
    badge.textContent = doc ? `${agent.name} · ${doc}` : agent.name;
    hint.textContent = doc
      ? ""
      : "This agent has no document yet. Add one in Manage agents.";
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
      const parts = [documentLabel(agent) ?? "No document"];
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

  function setBusy(value) {
    busy = value;
    [saveButton, deleteButton, removeDocumentButton, newButton].forEach(
      (button) => {
        button.disabled = value;
      },
    );
  }

  function renderDocumentInfo() {
    const label = editingDocument ? documentLabel(editingDocument) : null;
    documentInfo.textContent = label
      ? `Current document: ${label}`
      : "No document yet.";
    removeDocumentButton.hidden = !label;
  }

  function fillForm(agent) {
    editingId = agent ? agent.id : null;
    editingDocument = agent;
    formTitle.textContent = agent ? "Edit agent" : "New agent";
    nameInput.value = agent ? agent.name : "";
    systemPromptInput.value = agent ? agent.system_prompt : "";
    templateInput.value = agent ? agent.prompt_template : options.getDefaultTemplate();
    fileInput.value = "";
    deleteButton.hidden = !agent;
    showMessage("", "error");
    renderDocumentInfo();
    renderList();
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
    return null;
  }

  async function readDocument(file) {
    if (!file) {
      return null;
    }
    if (!file.type.startsWith("text/") && !TEXT_FILE_NAME.test(file.name)) {
      throw new Error("Only plain-text files (.txt, .md) can be used as a document.");
    }
    const text = await file.text();
    const maxChars = options.getMaxDocumentChars();
    if (!text.trim()) {
      throw new Error("The selected file is empty.");
    }
    if (text.includes("\u0000")) {
      throw new Error("The selected file is not plain text.");
    }
    if (text.length > maxChars) {
      throw new Error(
        `The document is too long (${text.length} characters, at most ${maxChars}).`,
      );
    }
    return { name: file.name, text };
  }

  async function save(event) {
    event.preventDefault();
    if (busy) {
      return;
    }

    const values = {
      name: nameInput.value.trim(),
      systemPrompt: systemPromptInput.value.trim(),
      template: templateInput.value,
    };
    const problem = validate(values);
    if (problem) {
      showMessage(problem, "error");
      return;
    }

    setBusy(true);
    showMessage("", "error");
    let savedId = editingId;
    try {
      const documentUpload = await readDocument(fileInput.files[0] ?? null);

      const body = JSON.stringify({
        name: values.name,
        system_prompt: values.systemPrompt,
        prompt_template: values.template,
      });
      const saved = editingId
        ? await request(`/api/agents/${encodeURIComponent(editingId)}`, {
            method: "PUT",
            body,
          })
        : await request("/api/agents", { method: "POST", body });
      savedId = saved.id;
      editingId = saved.id;

      if (documentUpload) {
        await request(`/api/agents/${encodeURIComponent(saved.id)}/document`, {
          method: "PUT",
          body: JSON.stringify(documentUpload),
        });
      }

      await refresh();
      fillForm(await request(`/api/agents/${encodeURIComponent(saved.id)}`));
      showMessage("Saved.", "ok");
    } catch (error) {
      if (savedId) {
        // The agent itself may have been saved even if the document failed.
        await refresh();
        editingId = savedId;
        renderList();
      }
      showMessage(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function removeDocument() {
    if (!editingId || busy || !window.confirm("Remove this agent's document?")) {
      return;
    }
    setBusy(true);
    try {
      await request(`/api/agents/${encodeURIComponent(editingId)}/document`, {
        method: "DELETE",
      });
      await refresh();
      fillForm(await request(`/api/agents/${encodeURIComponent(editingId)}`));
      showMessage("Document removed.", "ok");
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function deleteAgent() {
    if (!editingId || busy) {
      return;
    }
    const agent = agents.find((entry) => entry.id === editingId);
    const name = agent ? agent.name : "this agent";
    if (!window.confirm(`Delete "${name}"? This cannot be undone.`)) {
      return;
    }

    setBusy(true);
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
      setBusy(false);
    }
  }

  function choose(id) {
    const next = id || null;
    if (next === activeId) {
      return;
    }
    if (
      options.hasConversation() &&
      !window.confirm("Switching agent starts a new chat. Continue?")
    ) {
      renderPicker();
      return;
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
      fillForm(null);
      nameInput.focus();
    });
    form.addEventListener("submit", save);
    removeDocumentButton.addEventListener("click", removeDocument);
    deleteButton.addEventListener("click", deleteAgent);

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

    return refresh();
  }

  return { init, active };
})();
