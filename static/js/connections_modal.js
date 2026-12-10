/* Connections bottom sheet modal integrated with centralized FortuneRouter */
(function () {
  const connState = {
    open: false,
    activeTab: "followers",
  };
  const connCache = new Map();
  let connRequestId = 0;
  let connCloseTimer = null;

  function renderConnectionsDOM() {
    const modal = document.getElementById("connectionsModal");
    const sheet = document.getElementById("connSheet");
    if (!modal || !sheet) return;

    if (connCloseTimer) {
      clearTimeout(connCloseTimer);
      connCloseTimer = null;
    }

    if (connState.open) {
      modal.style.display = "flex";
      document.body.style.overflow = "hidden";
      sheet.style.transition = "none";
      sheet.style.transform = "translateY(18px)";
      sheet.style.opacity = "0";

      requestAnimationFrame(() => {
        sheet.style.transition = "transform 0.18s ease-out, opacity 0.16s ease-out";
        sheet.style.transform = "translateY(0)";
        sheet.style.opacity = "1";
      });
    } else {
      sheet.style.transition = "transform 0.15s ease-in, opacity 0.15s ease-in";
      sheet.style.transform = "translateY(18px)";
      sheet.style.opacity = "0";
      document.body.style.overflow = "";

      connCloseTimer = setTimeout(() => {
        if (!connState.open) {
          modal.style.display = "none";
          sheet.style.transition = "";
          sheet.style.transform = "";
          sheet.style.opacity = "";
        }
      }, 170);
    }
  }

  function hideConnectionsDOM() {
    if (!connState.open) return;
    connState.open = false;
    renderConnectionsDOM();
  }

  if (window.FortuneRouter) {
    window.FortuneRouter.registerModal("connectionsModal", hideConnectionsDOM);
  }

  function openConnections(tab) {
    if (connState.open) return;
    connState.open = true;
    connState.activeTab = tab || "followers";

    if (window.FortuneRouter) {
      window.FortuneRouter.openModal("connectionsModal");
    }

    _connSetTab(connState.activeTab);
    _connLoad(connState.activeTab);
    renderConnectionsDOM();
  }

  function closeConnections() {
    if (!connState.open) return;
    if (window.FortuneRouter) {
      window.FortuneRouter.closeModal("connectionsModal");
    } else {
      hideConnectionsDOM();
    }
  }

  function switchTab(tab) {
    if (tab === connState.activeTab) return;
    connState.activeTab = tab;
    _connSetTab(tab);
    _connLoad(tab);
  }

  function _connSetTab(tab) {
    const followersTab = document.getElementById("connTabFollowers");
    const followingTab = document.getElementById("connTabFollowing");
    if (followersTab) followersTab.classList.toggle("active", tab === "followers");
    if (followingTab) followingTab.classList.toggle("active", tab === "following");
  }

  function _getTargetProfileUserId() {
    const root = document.getElementById("profilePageRoot");
    if (root && root.dataset.profileUserId) {
      return Number(root.dataset.profileUserId);
    }
    return Number(window.currentUserId || 0);
  }

  async function _connLoad(tab) {
    const list = document.getElementById("connList");
    if (!list) return;
    const targetId = _getTargetProfileUserId();
    const cacheKey = `${targetId}:${tab}`;
    const reqId = ++connRequestId;

    if (connCache.has(cacheKey)) {
      _connRenderUsers(connCache.get(cacheKey));
    } else {
      list.innerHTML = '<p class="conn-loading">Loading…</p>';
    }

    try {
      const users = await window.apiFetch(`/connections/${targetId}/${tab}`);
      if (reqId !== connRequestId) return;
      connCache.set(cacheKey, users);
      _connRenderUsers(users);
    } catch (e) {
      if (reqId !== connRequestId) return;
      if (!connCache.has(cacheKey)) {
        list.innerHTML = '<p class="conn-empty">Failed to load. Try again.</p>';
      }
    }
  }

  function _connRenderUsers(users) {
    const list = document.getElementById("connList");
    if (!list) return;
    if (!Array.isArray(users) || !users.length) {
      list.innerHTML = '<p class="conn-empty">Nothing here yet.</p>';
      return;
    }

    const esc = window.escapeHtml;
    const me = Number(window.currentUserId || 0);

    list.innerHTML = users
      .map((u) => {
        const userId = Number(u[0]);
        const username = esc(u[1]);
        const pic = esc(u[2] || "/static/default.png");
        const isFollowing = Boolean(u[3]);
        const followsMe = Boolean(u[4]);

        if (userId === me) {
          return `
            <div class="conn-user">
              <div class="conn-user-left">
                <img src="${pic}" alt="${username}">
                <a href="/user/${username}" class="conn-username">${username}</a>
              </div>
              <a href="/user/${username}" class="conn-follow-btn">View</a>
            </div>`;
        }

        const isFollowBack = followsMe && !isFollowing;
        let btnClass = "conn-follow-btn";
        if (isFollowing) btnClass += " following";
        if (isFollowBack) btnClass += " follow-back";

        let btnLabel = "Follow";
        if (isFollowing) btnLabel = '<span class="bolt">⚡</span> Following';
        else if (followsMe) btnLabel = "Follow Back";

        return `
          <div class="conn-user">
            <div class="conn-user-left">
              <img src="${pic}" alt="${username}">
              <a href="/user/${username}" class="conn-username">${username}</a>
            </div>
            <button
              class="${btnClass}"
              data-user-id="${userId}"
              data-follows-me="${followsMe ? 1 : 0}"
              onclick="toggleFollow(${userId}, this)"
            >${btnLabel}</button>
          </div>`;
      })
      .join("");
  }

  // Swipe to close & backdrop click
  document.addEventListener("DOMContentLoaded", () => {
    const modal = document.getElementById("connectionsModal");
    const sheet = document.getElementById("connSheet");
    const list = document.getElementById("connList");
    if (!modal || !sheet || !list) return;

    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeConnections();
    });

    let startY = 0;
    let startX = 0;
    let lastY = 0;
    let dragging = false;
    let lockAxis = null;

    sheet.addEventListener(
      "touchstart",
      (e) => {
        startY = e.touches[0].clientY;
        startX = e.touches[0].clientX;
        lastY = startY;
        dragging = false;
        lockAxis = null;
        sheet.style.transition = "none";
      },
      { passive: true }
    );

    sheet.addEventListener(
      "touchmove",
      (e) => {
        const dy = e.touches[0].clientY - startY;
        const dx = e.touches[0].clientX - startX;
        lastY = e.touches[0].clientY;

        if (!lockAxis) {
          if (Math.abs(dy) < 6 && Math.abs(dx) < 6) return;
          lockAxis = Math.abs(dy) > Math.abs(dx) ? "vertical" : "horizontal";
        }
        if (lockAxis !== "vertical") return;

        if (dy > 0 && list.scrollTop <= 0) {
          dragging = true;
          sheet.style.transform = `translateY(${Math.max(0, dy)}px)`;
        } else {
          dragging = false;
        }
      },
      { passive: true }
    );

    sheet.addEventListener("touchend", () => {
      sheet.style.transition = "transform 0.3s cubic-bezier(0.32, 0.72, 0, 1)";
      if (dragging && lastY - startY > 100) {
        closeConnections();
      } else {
        sheet.style.transform = "translateY(0)";
      }
      dragging = false;
    });
  });

  window.openConnections = openConnections;
  window.closeConnections = closeConnections;
  window.switchTab = switchTab;
})();
