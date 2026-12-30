(() => {
  let commands = [];
  const $ = (id) => document.getElementById(id);

  const ACTION_LABELS = {
    instant: "Executar",
    prefill: "Preencher",
    mask: "Máscara",
  };

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function showToast(msg, isError = false) {
    const toast = $("toast");
    toast.textContent = msg;
    toast.style.borderColor = isError ? "#ef4444" : "#3b82f6";
    toast.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => toast.classList.add("hidden"), 2500);
  }

  function scrollFeedBottom() {
    const feed = $("chatFeed");
    feed.scrollTop = feed.scrollHeight;
  }

  async function copyValue(value) {
    const bridge = api();
    if (!bridge) return;
    const res = await bridge.copy_text(String(value));
    if (res && res.success) {
      showToast("Copiado para a área de transferência!");
    } else {
      showToast("Falha ao copiar.", true);
    }
  }

  function appendUserMessage(text) {
    const feed = $("chatFeed");
    const div = document.createElement("div");
    div.className = "msg msg-user";
    div.textContent = text;
    feed.appendChild(div);
    scrollFeedBottom();
  }

  function appendBotMessage(res) {
    const feed = $("chatFeed");
    const card = document.createElement("div");
    card.className = `msg msg-bot ${res.success ? "" : "msg-error"}`;

    const title = document.createElement("div");
    title.className = "msg-title";
    title.textContent = res.title || (res.success ? "Resultado" : "Aviso");
    card.appendChild(title);

    const body = document.createElement("div");
    const isMonoResult = res.success && (res.command_id === "quote_single" || res.command_id === "quote_double");
    body.className = res.success ? (isMonoResult ? "msg-result is-mono" : "msg-result") : "msg-note";
    body.textContent = res.success ? res.result : (res.error || "Não foi possível processar.");
    card.appendChild(body);

    if (res.note) {
      const note = document.createElement("div");
      note.className = "msg-note";
      note.textContent = res.note;
      card.appendChild(note);
    }

    if (res.success && res.copy_value !== undefined) {
      const actions = document.createElement("div");
      actions.className = "msg-actions";

      const btnCopy = document.createElement("button");
      btnCopy.type = "button";
      btnCopy.className = "btn btn-secondary btn-xs";
      btnCopy.innerHTML = `<span data-icon="copy"></span> Copiar`;
      btnCopy.addEventListener("click", () => copyValue(res.copy_value));
      actions.appendChild(btnCopy);

      if (res.secondary_copy_value) {
        const btnSec = document.createElement("button");
        btnSec.type = "button";
        btnSec.className = "btn btn-ghost btn-xs";
        btnSec.innerHTML = `<span data-icon="copy"></span> ${res.secondary_copy_label || "Copiar alternativo"}`;
        btnSec.addEventListener("click", () => copyValue(res.secondary_copy_value));
        actions.appendChild(btnSec);
      }

      card.appendChild(actions);
    }

    feed.appendChild(card);
    if (window.renderIcons) window.renderIcons(card);
    scrollFeedBottom();
  }

  async function submitCommand(rawInput) {
    const bridge = api();
    if (!bridge) return;
    const text = (rawInput || "").trim();
    if (!text) return;

    appendUserMessage(text);
    const res = await bridge.run_command(text);
    appendBotMessage(res);
  }

  function applyDateMask(input) {
    const digits = input.value.replace(/\D/g, "").slice(0, 8);
    let out = digits;
    if (digits.length > 4) {
      out = `${digits.slice(0, 2)}/${digits.slice(2, 4)}/${digits.slice(4)}`;
    } else if (digits.length > 2) {
      out = `${digits.slice(0, 2)}/${digits.slice(2)}`;
    }
    input.value = out;
  }

  function autoResizeChatInput(textarea) {
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 160)}px`;
  }

  function handleCommandClick(cmd) {
    if (cmd.action_type === "instant") {
      submitCommand(cmd.template);
      return;
    }
    if (cmd.action_type === "mask") {
      $("dateMaskBar").classList.remove("hidden");
      $("maskDateStart").focus();
      return;
    }
    const input = $("chatInput");
    input.value = cmd.template;
    autoResizeChatInput(input);
    input.focus();
    const len = input.value.length;
    input.setSelectionRange(len, len);
  }

  function renderCommands(filterText = "") {
    const container = $("commandList");
    container.innerHTML = "";
    const term = filterText.trim().toLowerCase();
    const filtered = commands.filter((cmd) => {
      if (!term) return true;
      return (
        cmd.label.toLowerCase().includes(term)
        || cmd.category.toLowerCase().includes(term)
        || cmd.description.toLowerCase().includes(term)
        || cmd.template.toLowerCase().includes(term)
      );
    });

    if (filtered.length === 0) {
      container.innerHTML = `<p class="muted small">Nenhum comando encontrado.</p>`;
      return;
    }

    const groups = new Map();
    filtered.forEach((cmd) => {
      if (!groups.has(cmd.category)) groups.set(cmd.category, []);
      groups.get(cmd.category).push(cmd);
    });

    groups.forEach((items, category) => {
      const groupDiv = document.createElement("div");
      groupDiv.className = "category-group";

      const label = document.createElement("div");
      label.className = "category-label";
      label.textContent = category;
      groupDiv.appendChild(label);

      items.forEach((cmd) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "command-btn";

        const top = document.createElement("div");
        top.className = "command-btn-top";
        const name = document.createElement("span");
        name.textContent = cmd.label;
        const chip = document.createElement("span");
        chip.className = "action-chip";
        chip.textContent = ACTION_LABELS[cmd.action_type] || cmd.action_type;
        top.appendChild(name);
        top.appendChild(chip);

        const desc = document.createElement("div");
        desc.className = "command-btn-desc";
        desc.textContent = cmd.description;

        const tpl = document.createElement("code");
        tpl.textContent = cmd.template;

        btn.appendChild(top);
        btn.appendChild(desc);
        btn.appendChild(tpl);
        btn.addEventListener("click", () => handleCommandClick(cmd));
        groupDiv.appendChild(btn);
      });

      container.appendChild(groupDiv);
    });
  }

  async function bootstrap() {
    const bridge = api();
    if (!bridge) return;
    commands = await bridge.list_commands();
    renderCommands($("commandFilter").value);
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (window.renderIcons) window.renderIcons();

    $("commandFilter").addEventListener("input", (e) => renderCommands(e.target.value));

    const chatInput = $("chatInput");
    chatInput.addEventListener("input", () => autoResizeChatInput(chatInput));
    chatInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        $("chatForm").requestSubmit();
      }
    });

    $("chatForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = $("chatInput");
      const val = input.value;
      if (!val.trim()) return;
      input.value = "";
      autoResizeChatInput(input);
      await submitCommand(val);
    });

    $("btnClearChat").addEventListener("click", () => {
      $("chatFeed").innerHTML = `
        <div class="welcome-card">
          <p class="welcome-title">Chat limpo</p>
          <p class="muted small">Selecione um comando na lateral ou digite abaixo.</p>
        </div>
      `;
    });

    $("btnCloseMask").addEventListener("click", () => $("dateMaskBar").classList.add("hidden"));
    $("maskDateStart").addEventListener("input", (e) => applyDateMask(e.target));
    $("maskDateEnd").addEventListener("input", (e) => applyDateMask(e.target));
    $("btnSubmitMask").addEventListener("click", async () => {
      const start = $("maskDateStart").value.trim();
      const end = $("maskDateEnd").value.trim();
      if (!start || !end) {
        showToast("Preencha as duas datas (DD/MM/AAAA).", true);
        return;
      }
      $("dateMaskBar").classList.add("hidden");
      await submitCommand(`${start} - ${end}`);
    });

    if (api()) {
      bootstrap();
    } else {
      window.addEventListener("pywebviewready", bootstrap, { once: true });
    }
  });
})();
