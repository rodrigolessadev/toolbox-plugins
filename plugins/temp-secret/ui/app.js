(() => {
  const state = {
    mode: "structured",
    hasSecret: false,
    currentFolder: "",
    revealedAll: false,
    clipboardInterval: null,
    clipboardTtl: 20,
    rootDir: "",
    confirmResolver: null,
  };

  const STRUCTURED_IDS = {
    cliente: "fieldCliente",
    ambiente: "fieldAmbiente",
    url: "fieldUrl",
    usuario: "fieldUsuario",
    senha: "fieldSenha",
    notas: "fieldNotas",
  };

  const $ = (id) => document.getElementById(id);

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function showToast(msg, isError = false) {
    const toast = $("toast");
    toast.textContent = msg;
    toast.style.borderColor = isError ? "#ef4444" : "#3b82f6";
    toast.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => toast.classList.add("hidden"), 3200);
  }

  function askConfirm(title, message) {
    return new Promise((resolve) => {
      state.confirmResolver = resolve;
      $("confirmTitle").textContent = title;
      $("confirmMessage").textContent = message;
      $("confirmModal").classList.remove("hidden");
    });
  }

  function closeConfirm(result) {
    $("confirmModal").classList.add("hidden");
    if (state.confirmResolver) {
      const fn = state.confirmResolver;
      state.confirmResolver = null;
      fn(result);
    }
  }

  function setStatus(kind, label) {
    const badge = $("folderStatusBadge");
    badge.className = `status-pill status-${kind}`;
    badge.textContent = label;
  }

  function setMode(mode) {
    state.mode = mode === "free_text" ? "free_text" : "structured";
    document.querySelectorAll(".mode-tab").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.mode === state.mode);
    });
    $("structuredPanel").classList.toggle("hidden", state.mode !== "structured");
    $("freeTextPanel").classList.toggle("hidden", state.mode !== "free_text");
  }

  function clearForm() {
    Object.values(STRUCTURED_IDS).forEach((id) => {
      $(id).value = "";
    });
    $("fieldRawText").value = "";
    maskAllFields();
  }

  function setFieldMasked(el, masked) {
    if (el.tagName === "TEXTAREA") {
      el.classList.toggle("revealed", !masked);
    } else {
      el.type = masked ? "password" : "text";
    }
    const btn = document.querySelector(`.btn-reveal[data-target="${el.id}"]`);
    if (btn) {
      btn.innerHTML = `<span data-icon="${masked ? "eye" : "eye-off"}"></span>`;
      if (window.renderIcons) window.renderIcons(btn);
    }
  }

  function maskAllFields() {
    state.revealedAll = false;
    document.querySelectorAll("[data-secret='true']").forEach((el) => setFieldMasked(el, true));
    const toggleBtn = $("btnToggleAllSecrets");
    toggleBtn.innerHTML = `<span data-icon="eye"></span> Revelar tudo`;
    if (window.renderIcons) window.renderIcons(toggleBtn);
  }

  function buildPayload() {
    if (state.mode === "free_text") {
      return {
        mode: "free_text",
        raw_text: $("fieldRawText").value || "",
      };
    }
    const payload = { mode: "structured" };
    Object.entries(STRUCTURED_IDS).forEach(([key, id]) => {
      payload[key] = $(id).value || "";
    });
    return payload;
  }

  function applyPayload(data) {
    clearForm();
    const mode = data.mode === "free_text" ? "free_text" : "structured";
    setMode(mode);
    if (mode === "free_text") {
      $("fieldRawText").value = data.raw_text || "";
    } else {
      Object.entries(STRUCTURED_IDS).forEach(([key, id]) => {
        $(id).value = data[key] || "";
      });
    }
  }

  function startClipboardCountdown(ttl) {
    clearInterval(state.clipboardInterval);
    let remaining = ttl;
    const label = $("clipboardStatus");
    const render = () => {
      if (remaining <= 0) {
        clearInterval(state.clipboardInterval);
        label.classList.add("hidden");
        return;
      }
      label.textContent = `Clipboard será limpo em ${remaining}s`;
      label.classList.remove("hidden");
      remaining -= 1;
    };
    render();
    state.clipboardInterval = setInterval(render, 1000);
  }

  async function refreshRecentFolders() {
    const bridge = api();
    if (!bridge) return;
    const res = await bridge.list_recent_folders(state.rootDir);
    const list = $("recentFoldersList");
    list.innerHTML = "";
    if (!res.success) {
      list.innerHTML = `<p class="muted small">${res.error || "Erro ao listar pastas."}</p>`;
      return;
    }
    if (!res.folders || res.folders.length === 0) {
      list.innerHTML = `<p class="muted small">Nenhuma subpasta encontrada.</p>`;
      return;
    }
    res.folders.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "folder-item";
      const nameSpan = document.createElement("span");
      nameSpan.className = "folder-item-name";
      nameSpan.textContent = item.name;
      btn.appendChild(nameSpan);
      if (item.has_secret) {
        const iconSpan = document.createElement("span");
        iconSpan.setAttribute("data-icon", "lock");
        iconSpan.style.color = "#86efac";
        btn.appendChild(iconSpan);
      }
      btn.addEventListener("click", () => {
        $("folderInput").value = item.path;
        openFolder(item.path);
      });
      list.appendChild(btn);
    });
    if (window.renderIcons) window.renderIcons(list);
  }

  async function openFolder(folderPath) {
    const bridge = api();
    if (!bridge) return;
    const clean = (folderPath || "").trim();
    if (!clean) {
      showToast("Informe o caminho da pasta de evidências.", true);
      return;
    }
    state.currentFolder = clean;
    const info = await bridge.inspect_folder(clean);
    if (!info.success) {
      setStatus("error", "Erro ao inspecionar pasta");
      showToast(info.error || "Falha ao abrir pasta.", true);
      return;
    }
    if (!info.exists) {
      state.hasSecret = false;
      $("btnDeleteSecret").disabled = true;
      setStatus("error", "Pasta não encontrada");
      clearForm();
      return;
    }
    if (!info.has_secret) {
      state.hasSecret = false;
      $("btnDeleteSecret").disabled = true;
      setStatus("empty", "Sem credenciais");
      clearForm();
      return;
    }

    setStatus("protected", "Protegido (secret.enc)");
    state.hasSecret = true;
    $("btnDeleteSecret").disabled = false;

    const loaded = await bridge.load_secret(clean);
    if (!loaded.success) {
      setStatus("error", "Erro ao descriptografar secret.enc");
      showToast(loaded.error || "Falha ao carregar secret.enc.", true);
      return;
    }
    applyPayload(loaded.payload || {});
    showToast("secret.enc carregado em memória (mtime preservado).");
  }

  async function handleSave() {
    const bridge = api();
    if (!bridge) return;
    const folder = ($("folderInput").value || "").trim();
    if (!folder) {
      showToast("Selecione uma pasta de evidências.", true);
      return;
    }
    if (state.hasSecret && folder === state.currentFolder) {
      const ok = await askConfirm(
        "Sobrescrever secret.enc?",
        "Já existe um secret.enc nesta pasta. Deseja substituir as credenciais salvas?"
      );
      if (!ok) return;
    }
    const res = await bridge.save_secret(folder, buildPayload());
    if (!res.success) {
      showToast(res.error || "Erro ao salvar secret.enc.", true);
      return;
    }
    state.hasSecret = true;
    state.currentFolder = folder;
    $("btnDeleteSecret").disabled = false;
    setStatus("protected", "Protegido (secret.enc)");
    showToast(res.message || "Credenciais salvas em secret.enc.");
    refreshRecentFolders();
  }

  async function handleDelete() {
    const bridge = api();
    if (!bridge) return;
    const folder = ($("folderInput").value || "").trim();
    if (!folder) return;
    const ok = await askConfirm(
      "Apagar secret.enc agora?",
      "O arquivo criptografado será removido permanentemente desta pasta de evidências."
    );
    if (!ok) return;
    const res = await bridge.delete_secret(folder);
    if (!res.success) {
      showToast(res.error || "Erro ao apagar secret.enc.", true);
      return;
    }
    state.hasSecret = false;
    $("btnDeleteSecret").disabled = true;
    setStatus("empty", "Sem credenciais");
    clearForm();
    showToast(res.message || "secret.enc removido.");
    refreshRecentFolders();
  }

  async function bootstrap() {
    const bridge = api();
    if (!bridge) return;
    const status = await bridge.get_platform_status();
    if (!status.dpapi_supported) {
      $("platformBannerText").textContent = status.warning || "Plugin exclusivo para Windows (DPAPI).";
      $("platformBanner").classList.remove("hidden");
      $("btnSaveSecret").disabled = true;
    }
    if (status.preferences) {
      state.rootDir = status.preferences.root_evidences_dir || "";
      state.clipboardTtl = Number(status.preferences.clipboard_ttl_seconds) || 20;
      $("cfgRootDir").value = state.rootDir;
      $("cfgClipboardTtl").value = String(state.clipboardTtl);
    }
    await refreshRecentFolders();
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (window.renderIcons) window.renderIcons();

    document.querySelectorAll(".mode-tab").forEach((btn) => {
      btn.addEventListener("click", () => setMode(btn.dataset.mode));
    });

    document.querySelectorAll(".btn-reveal").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = $(btn.dataset.target);
        const isMasked = target.tagName === "TEXTAREA"
          ? !target.classList.contains("revealed")
          : target.type === "password";
        setFieldMasked(target, !isMasked);
      });
    });

    document.querySelectorAll(".btn-copy").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const bridge = api();
        if (!bridge) return;
        const val = $(btn.dataset.target).value;
        const res = await bridge.copy_secret_field(val, state.clipboardTtl);
        if (!res.success) {
          showToast(res.error || "Falha ao copiar.", true);
          return;
        }
        startClipboardCountdown(res.ttl_seconds || state.clipboardTtl);
        showToast("Valor copiado com limpeza automática.");
      });
    });

    $("btnToggleAllSecrets").addEventListener("click", () => {
      state.revealedAll = !state.revealedAll;
      document.querySelectorAll("[data-secret='true']").forEach((el) => {
        setFieldMasked(el, !state.revealedAll);
      });
      const toggleBtn = $("btnToggleAllSecrets");
      toggleBtn.innerHTML = state.revealedAll
        ? `<span data-icon="eye-off"></span> Ocultar tudo`
        : `<span data-icon="eye"></span> Revelar tudo`;
      if (window.renderIcons) window.renderIcons(toggleBtn);
    });

    $("btnBrowseFolder").addEventListener("click", async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.select_evidence_folder();
      if (res.success && res.folder) {
        $("folderInput").value = res.folder;
        openFolder(res.folder);
      }
    });

    $("btnInspectFolder").addEventListener("click", () => openFolder($("folderInput").value));
    $("btnSaveSecret").addEventListener("click", handleSave);
    $("btnDeleteSecret").addEventListener("click", handleDelete);
    $("btnClearForm").addEventListener("click", clearForm);
    $("btnRefreshFolders").addEventListener("click", refreshRecentFolders);

    $("btnOpenSettings").addEventListener("click", () => $("settingsModal").classList.remove("hidden"));
    $("btnCloseSettings").addEventListener("click", () => $("settingsModal").classList.add("hidden"));
    $("btnCancelSettings").addEventListener("click", () => $("settingsModal").classList.add("hidden"));
    $("btnSaveSettings").addEventListener("click", async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.save_config($("cfgRootDir").value, Number($("cfgClipboardTtl").value));
      if (!res.success) {
        showToast(res.error || "Erro ao salvar preferências.", true);
        return;
      }
      state.rootDir = res.preferences.root_evidences_dir;
      state.clipboardTtl = res.preferences.clipboard_ttl_seconds;
      $("settingsModal").classList.add("hidden");
      showToast("Preferências salvas no banco central.");
      refreshRecentFolders();
    });

    $("btnConfirmCancel").addEventListener("click", () => closeConfirm(false));
    $("btnConfirmOk").addEventListener("click", () => closeConfirm(true));

    if (api()) {
      bootstrap();
    } else {
      window.addEventListener("pywebviewready", bootstrap, { once: true });
    }
  });
})();
