/* Shared API & DOM utilities for Fortune */

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function apiFetch(url, options = {}) {
  const fetchOptions = {
    credentials: "same-origin",
    ...options,
    headers: {
      ...(options.headers || {}),
    },
  };

  if (fetchOptions.body && !(fetchOptions.body instanceof FormData) && !fetchOptions.headers["Content-Type"]) {
    fetchOptions.headers["Content-Type"] = "application/json";
  }

  const response = await fetch(url, fetchOptions);
  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  } else {
    const text = await response.text();
    data = { message: text };
  }

  if (response.status === 401 && data && data.redirect) {
    window.location.href = data.redirect;
    throw new Error("Authentication required");
  }

  if (!response.ok) {
    const msg = (data && (data.error || data.message)) || `Request failed (${response.status})`;
    throw new Error(msg);
  }

  return data;
}

window.escapeHtml = escapeHtml;
window.apiFetch = apiFetch;

function showToast(message, type = "info", groupKey = null) {
  if (!message) return;
  let container = document.getElementById("toastContainer");
  if (!container) {
    container = document.createElement("div");
    container.id = "toastContainer";
    container.className = "toast-container";
    document.body.appendChild(container);
  }

  // Replace existing toast in the same group (e.g. rapid save/unsave) or cap at 2 visible toasts
  if (groupKey) {
    const prev = container.querySelector(`[data-toast-group="${groupKey}"]`);
    if (prev) prev.remove();
  }
  while (container.children.length >= 2) {
    container.firstElementChild.remove();
  }

  const toast = document.createElement("div");
  toast.className = `fortune-toast toast-${type}`;
  toast.setAttribute("role", "status");
  if (groupKey) toast.dataset.toastGroup = groupKey;

  const icons = {
    success: "✓",
    error: "✕",
    warning: "!",
    info: "✦",
  };
  const icon = icons[type] || icons.info;
  toast.innerHTML = `<span class="toast-icon">${icon}</span><span class="toast-msg">${escapeHtml(message)}</span>`;
  container.appendChild(toast);

  requestAnimationFrame(() => {
    toast.classList.add("show");
  });

  setTimeout(() => {
    toast.classList.remove("show");
    toast.addEventListener("transitionend", () => toast.remove(), { once: true });
    setTimeout(() => {
      if (toast.parentNode) toast.remove();
    }, 250);
  }, 2200);
}

let _confirmResolver = null;
function showConfirm({ title = "Confirm", message = "Are you sure?", confirmText = "Confirm", danger = false } = {}) {
  const modal = document.getElementById("confirmModal");
  if (!modal) {
    return Promise.resolve(window.confirm(message));
  }
  const titleEl = document.getElementById("confirmTitle");
  const msgEl = document.getElementById("confirmMessage");
  const okBtn = document.getElementById("confirmOkBtn");

  if (titleEl) titleEl.textContent = title;
  if (msgEl) msgEl.textContent = message;
  if (okBtn) {
    okBtn.textContent = confirmText;
    okBtn.classList.toggle("danger", Boolean(danger));
  }

  if (_confirmResolver) {
    _confirmResolver(false);
    _confirmResolver = null;
  }

  modal.classList.add("open");
  document.body.classList.add("modal-open");

  return new Promise((resolve) => {
    _confirmResolver = resolve;
    window._resolveConfirm = (result) => {
      modal.classList.remove("open");
      document.body.classList.remove("modal-open");
      const r = _confirmResolver;
      _confirmResolver = null;
      if (r) r(Boolean(result));
    };
  });
}

window.showToast = showToast;
window.showConfirm = showConfirm;
