/* Curators Manager page controller integrated with FortuneRouter */
(function () {
  const MODAL_ID = "curatorFormModal";

  function reloadCuratorsPage() {
    if (window.FortuneRouter) {
      window.FortuneRouter.invalidateCache("/curators");
      window.FortuneRouter.invalidateCache("/feed");
      window.FortuneRouter.navigate(null, "/curators", { force: true });
    } else {
      window.location.reload();
    }
  }

  function _closeModalDom() {
    const modal = document.getElementById(MODAL_ID);
    if (modal) {
      modal.classList.remove("open");
    }
    document.body.classList.remove("modal-open");
  }

  function closeCuratorModal(fromHistory = false) {
    const modal = document.getElementById(MODAL_ID);
    if (!modal || !modal.classList.contains("open")) return;
    if (!fromHistory && window.FortuneRouter && window.FortuneRouter.closeModal) {
      window.FortuneRouter.closeModal(MODAL_ID);
      return;
    }
    _closeModalDom();
  }

  function openCuratorModal(curatorData = null) {
    const modal = document.getElementById(MODAL_ID);
    if (!modal) return;

    const titleEl = document.getElementById("curatorModalTitle");
    const idEl = document.getElementById("curatorEditId");
    const emojiEl = document.getElementById("curatorEmojiInput");
    const nameEl = document.getElementById("curatorNameInput");
    const handleEl = document.getElementById("curatorHandleInput");
    const modeEl = document.getElementById("curatorModeSelect");
    const vibeEl = document.getElementById("curatorVibeInput");

    if (curatorData) {
      if (titleEl) titleEl.textContent = "Edit Curator";
      if (idEl) idEl.value = String(curatorData.id || "");
      if (emojiEl) emojiEl.value = curatorData.emoji || "✦";
      if (nameEl) nameEl.value = curatorData.displayName || "";
      if (handleEl) handleEl.value = curatorData.handle || "";
      if (modeEl) modeEl.value = curatorData.mode || "signal";
      if (vibeEl) vibeEl.value = curatorData.vibe || "";
    } else {
      if (titleEl) titleEl.textContent = "New Curator";
      if (idEl) idEl.value = "";
      if (emojiEl) emojiEl.value = "✦";
      if (nameEl) nameEl.value = "";
      if (handleEl) handleEl.value = "";
      if (modeEl) modeEl.value = "signal";
      if (vibeEl) vibeEl.value = "";
    }

    modal.classList.add("open");
    document.body.classList.add("modal-open");
    if (window.FortuneRouter && window.FortuneRouter.openModal) {
      window.FortuneRouter.openModal(MODAL_ID);
    }
  }

  function editCuratorFromCard(curatorId) {
    const card = document.getElementById(`curator-card-${curatorId}`);
    if (!card) return;
    openCuratorModal({
      id: curatorId,
      handle: card.dataset.handle || "",
      displayName: card.dataset.displayName || "",
      emoji: card.dataset.emoji || "✦",
      vibe: card.dataset.vibe || "",
      mode: card.dataset.mode || "signal",
    });
  }

  async function submitCuratorForm(event) {
    event.preventDefault();
    const saveBtn = document.getElementById("curatorSaveBtn");
    const editId = (document.getElementById("curatorEditId")?.value || "").trim();
    const payload = {
      avatar_emoji: (document.getElementById("curatorEmojiInput")?.value || "✦").trim() || "✦",
      display_name: (document.getElementById("curatorNameInput")?.value || "").trim(),
      handle: (document.getElementById("curatorHandleInput")?.value || "").trim().replace(/^@/, ""),
      feed_mode: document.getElementById("curatorModeSelect")?.value || "signal",
      vibe_prompt: (document.getElementById("curatorVibeInput")?.value || "").trim(),
    };

    if (!payload.display_name || !payload.handle) {
      if (window.showToast) window.showToast("Display name and handle are required", "warning");
      return;
    }

    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = "Saving...";
    }

    try {
      if (editId) {
        await window.apiFetch(`/api/curators/${encodeURIComponent(editId)}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        if (window.showToast) window.showToast("Curator updated", "success", "curator-save");
      } else {
        await window.apiFetch("/api/curators", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        if (window.showToast) window.showToast("Curator created", "success", "curator-save");
      }
      _closeModalDom();
      reloadCuratorsPage();
    } catch (err) {
      if (window.showToast) window.showToast(err.message || "Failed to save curator", "error");
    } finally {
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = "Save Curator";
      }
    }
  }

  async function toggleCuratorActive(curatorId, nextActive, button) {
    if (button) button.disabled = true;
    try {
      await window.apiFetch(`/api/curators/${encodeURIComponent(curatorId)}`, {
        method: "PUT",
        body: JSON.stringify({ is_active: Boolean(nextActive) }),
      });
      if (window.showToast) {
        window.showToast(nextActive ? "Curator resumed" : "Curator paused", "success", `curator-toggle-${curatorId}`);
      }
      reloadCuratorsPage();
    } catch (err) {
      if (button) button.disabled = false;
      if (window.showToast) window.showToast(err.message || "Could not update curator", "error");
    }
  }

  async function deleteCurator(curatorId) {
    const ok = window.showConfirm
      ? await window.showConfirm({
          title: "Delete Curator",
          message: "Delete this curator and all attached sources? This cannot be undone.",
          confirmText: "Delete",
          danger: true,
        })
      : confirm("Delete this curator?");
    if (!ok) return;

    try {
      await window.apiFetch(`/api/curators/${encodeURIComponent(curatorId)}`, {
        method: "DELETE",
      });
      const card = document.getElementById(`curator-card-${curatorId}`);
      if (card) card.remove();
      if (window.FortuneRouter) {
        window.FortuneRouter.invalidateCache("/curators");
        window.FortuneRouter.invalidateCache("/feed");
      }
      if (window.showToast) window.showToast("Curator deleted", "success", "curator-delete");
    } catch (err) {
      if (window.showToast) window.showToast(err.message || "Could not delete curator", "error");
    }
  }

  async function addCuratorSource(event, curatorId) {
    event.preventDefault();
    const form = event.target;
    const submitBtn = form.querySelector('button[type="submit"]');
    const sourceType = form.elements.source_type?.value || "rss";
    const sourceValue = (form.elements.source_value?.value || "").trim();
    const label = (form.elements.label?.value || "").trim();

    if (!sourceValue) return;
    if (submitBtn) submitBtn.disabled = true;

    try {
      const data = await window.apiFetch(`/api/curators/${encodeURIComponent(curatorId)}/sources`, {
        method: "POST",
        body: JSON.stringify({ source_type: sourceType, source_value: sourceValue, label }),
      });
      const listEl = document.getElementById(`curatorSources-${curatorId}`);
      if (listEl) {
        const emptyMsg = listEl.querySelector(".curator-sources-empty");
        if (emptyMsg) emptyMsg.remove();
        const srcId = (data && (data.id || (data.source && data.source.id))) || Date.now();
        const displayLabel = window.escapeHtml(label || sourceValue);
        const safeType = window.escapeHtml(sourceType);
        listEl.insertAdjacentHTML(
          "beforeend",
          `<div class="curator-source-chip" id="source-chip-${srcId}">
            <span class="source-type-tag">${safeType}</span>
            <span class="source-val-text">${displayLabel}</span>
            <button type="button" class="source-remove-btn" onclick="removeCuratorSource(${curatorId}, ${srcId}, this)" aria-label="Remove source">✕</button>
          </div>`
        );
      }
      form.reset();
      if (window.FortuneRouter) {
        window.FortuneRouter.invalidateCache("/curators");
      }
      if (window.showToast) window.showToast("Source added", "success", "curator-source");
    } catch (err) {
      if (window.showToast) window.showToast(err.message || "Could not add source", "error");
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  }

  async function removeCuratorSource(curatorId, sourceId, button) {
    if (button) button.disabled = true;
    try {
      await window.apiFetch(
        `/api/curators/${encodeURIComponent(curatorId)}/sources/${encodeURIComponent(sourceId)}`,
        { method: "DELETE" }
      );
      const chip = document.getElementById(`source-chip-${sourceId}`);
      if (chip) chip.remove();
      const listEl = document.getElementById(`curatorSources-${curatorId}`);
      if (listEl && !listEl.querySelector(".curator-source-chip")) {
        listEl.innerHTML = `<p class="curator-sources-empty">No sources attached yet.</p>`;
      }
      if (window.FortuneRouter) {
        window.FortuneRouter.invalidateCache("/curators");
      }
      if (window.showToast) window.showToast("Source removed", "success", "curator-source");
    } catch (err) {
      if (button) button.disabled = false;
      if (window.showToast) window.showToast(err.message || "Could not remove source", "error");
    }
  }

  async function importStarterCurators(button) {
    if (button) {
      button.disabled = true;
      button.dataset.origText = button.textContent;
      button.textContent = "Importing...";
    }
    try {
      await window.apiFetch("/api/curators/import-starter", {
        method: "POST",
        body: JSON.stringify({ run_drop: false }),
      });
      if (window.showToast) window.showToast("Starter curators imported!", "success", "import-starter");
      reloadCuratorsPage();
    } catch (err) {
      if (button) {
        button.disabled = false;
        button.textContent = button.dataset.origText || "Import Starter Curators";
      }
      if (window.showToast) window.showToast(err.message || "Could not import starter curators", "error");
    }
  }

  async function runDropNow(button) {
    if (button) {
      button.disabled = true;
      button.dataset.origText = button.textContent;
      button.textContent = "Running Drop...";
    }
    try {
      const data = await window.apiFetch("/api/drops/refresh", {
        method: "POST",
        body: JSON.stringify({}),
      });
      const statsBanner = document.getElementById("dropStatsBanner");
      if (statsBanner) {
        statsBanner.classList.remove("is-hidden");
        const setVal = (id, val) => {
          const el = document.getElementById(id);
          if (el) el.textContent = String(val ?? 0);
        };
        setVal("statFetched", data.items_fetched ?? data.fetched ?? data.fetched_count ?? 0);
        setVal("statBlocked", data.items_blocked_safety ?? data.blocked_by_safety ?? data.blocked ?? data.blocked_count ?? 0);
        setVal("statPublished", data.items_published ?? data.published ?? data.published_count ?? 0);
        setVal("statAiCalls", data.ai_calls_used ?? data.ai_calls ?? 0);
      }
      if (window.FortuneRouter) {
        window.FortuneRouter.invalidateCache("/feed");
        window.FortuneRouter.invalidateCache("/curators");
      }
      if (window.showToast) {
        const pub = data.items_published ?? data.published ?? data.published_count ?? 0;
        window.showToast(`Drop complete: ${pub} posts published`, "success", "run-drop");
      }
    } catch (err) {
      if (window.showToast) window.showToast(err.message || "Drop failed", "error");
    } finally {
      if (button) {
        button.disabled = false;
        button.textContent = button.dataset.origText || "↻ Run Drop Now";
      }
    }
  }

  async function addBlockedSourcePattern(event) {
    event.preventDefault();
    const input = document.getElementById("blockPatternInput");
    const pattern = (input?.value || "").trim();
    if (!pattern) return;

    try {
      await window.apiFetch("/api/sources/block", {
        method: "POST",
        body: JSON.stringify({ pattern }),
      });
      const listEl = document.getElementById("blockedSourcesList");
      if (listEl) {
        const empty = document.getElementById("blockedSourcesEmpty");
        if (empty) empty.remove();
        listEl.insertAdjacentHTML(
          "beforeend",
          `<span class="blocked-source-pill">${window.escapeHtml(pattern)}</span>`
        );
      }
      if (input) input.value = "";
      if (window.FortuneRouter) {
        window.FortuneRouter.invalidateCache("/curators");
        window.FortuneRouter.invalidateCache("/feed");
      }
      if (window.showToast) window.showToast(`Blocked "${pattern}"`, "success", "block-source");
    } catch (err) {
      if (window.showToast) window.showToast(err.message || "Could not block pattern", "error");
    }
  }

  if (window.FortuneRouter) {
    if (window.FortuneRouter.registerModal) {
      window.FortuneRouter.registerModal(MODAL_ID, () => closeCuratorModal(true));
    }
    window.FortuneRouter.registerPage("curators", {
      init() {},
      cleanup() {
        _closeModalDom();
      },
    });
  }

  let _activeCreatorCategory = "all";

  function setQuickCreatorCategory(category, btn) {
    _activeCreatorCategory = category || "all";
    document.querySelectorAll(".quick-cat-pill").forEach((el) => {
      el.classList.toggle("active", el === btn);
    });
    filterQuickCreators();
  }

  function filterQuickCreators() {
    const query = (document.getElementById("quickCreatorSearch")?.value || "").trim().toLowerCase();
    document.querySelectorAll("#quickCreatorsGrid .quick-creator-card").forEach((card) => {
      const cat = card.dataset.category || "";
      const label = card.dataset.label || "";
      const catMatch = _activeCreatorCategory === "all" || cat === _activeCreatorCategory;
      const textMatch = !query || label.includes(query) || cat.toLowerCase().includes(query);
      card.style.display = catMatch && textMatch ? "" : "none";
    });
  }

  async function quickAddCreator(sourceType, sourceUrl, label, button) {
    const selectEl = document.getElementById("quickCreatorTargetSelect");
    const curatorId = selectEl ? selectEl.value : "";
    if (!curatorId) {
      if (window.showToast) window.showToast("Create or import a curator first", "warning");
      return;
    }
    if (button) {
      button.disabled = true;
      button.textContent = "Adding...";
    }
    try {
      const data = await window.apiFetch(
        `/api/curators/${encodeURIComponent(curatorId)}/sources`,
        {
          method: "POST",
          body: JSON.stringify({
            source_type: sourceType,
            source_url: sourceUrl,
            label: label,
          }),
        }
      );
      const listEl = document.getElementById(`curatorSources-${curatorId}`);
      if (listEl) {
        const empty = listEl.querySelector(".curator-sources-empty");
        if (empty) empty.remove();
        const srcId = data.id || data.source?.id;
        listEl.insertAdjacentHTML(
          "beforeend",
          `<div class="curator-source-chip" id="source-chip-${srcId}">
            <span class="source-type-tag">${window.escapeHtml(sourceType)}</span>
            <span class="source-val-text">${window.escapeHtml(label)}</span>
            <button type="button" class="source-remove-btn" onclick="removeCuratorSource(${curatorId}, ${srcId}, this)" aria-label="Remove source">✕</button>
          </div>`
        );
      }
      if (button) {
        button.textContent = "✓ Added";
      }
      if (window.FortuneRouter) {
        window.FortuneRouter.invalidateCache("/curators");
      }
      if (window.showToast) window.showToast(`Attached ${label}`, "success", "quick-add-creator");
    } catch (err) {
      if (button) {
        button.disabled = false;
        button.textContent = "+ Attach";
      }
      if (window.showToast) window.showToast(err.message || "Could not attach creator", "error");
    }
  }

  window.openCuratorModal = openCuratorModal;
  window.closeCuratorModal = closeCuratorModal;
  window.editCuratorFromCard = editCuratorFromCard;
  window.submitCuratorForm = submitCuratorForm;
  window.toggleCuratorActive = toggleCuratorActive;
  window.deleteCurator = deleteCurator;
  window.addCuratorSource = addCuratorSource;
  window.removeCuratorSource = removeCuratorSource;
  window.importStarterCurators = importStarterCurators;
  window.runDropNow = runDropNow;
  window.addBlockedSourcePattern = addBlockedSourcePattern;
  window.setQuickCreatorCategory = setQuickCreatorCategory;
  window.filterQuickCreators = filterQuickCreators;
  window.quickAddCreator = quickAddCreator;
})();
