/* Notifications overlay & /notifications page integrated with FortuneRouter */
(function () {
  let notificationsOpen = false;
  let cachedNotifications = null;

  function hideNotificationsDOM() {
    notificationsOpen = false;
    const overlay = document.getElementById("notificationsOverlay");
    if (overlay) overlay.style.display = "none";
    document.body.style.overflow = "";
  }

  function resetNotifBadge() {
    if (window.FortuneRealtime && typeof window.FortuneRealtime.setNotifCount === "function") {
      window.FortuneRealtime.setNotifCount(0);
      return;
    }
    const badge = document.getElementById("notifBadge");
    if (badge) {
      badge.textContent = "0";
      badge.style.display = "none";
      badge.classList.remove("has-unread");
    }
  }

  async function markAllNotificationsRead() {
    resetNotifBadge();
    try {
      await window.apiFetch("/notifications/mark-read", { method: "POST" });
    } catch (_) {
      // Non-fatal if offline or transient error
    }
  }

  if (window.FortuneRouter) {
    window.FortuneRouter.registerModal("notificationsOverlay", hideNotificationsDOM);
    window.FortuneRouter.registerPage("notifications", {
      init() {
        loadNotificationsInto("notificationsPageList");
        markAllNotificationsRead();
      },
      cleanup() {},
    });
  }

  function openNotifications() {
    if (notificationsOpen) return;
    const overlay = document.getElementById("notificationsOverlay");
    if (!overlay) return;

    notificationsOpen = true;
    if (window.FortuneRouter) {
      window.FortuneRouter.openModal("notificationsOverlay");
    }

    overlay.style.display = "flex";
    document.body.style.overflow = "hidden";
    loadNotificationsInto("notificationsList");
    markAllNotificationsRead();
  }

  function closeNotifications() {
    if (!notificationsOpen) return;
    if (window.FortuneRouter) {
      window.FortuneRouter.closeModal("notificationsOverlay");
    } else {
      hideNotificationsDOM();
    }
  }

  function formatTime(dateString) {
    if (!dateString) return "";
    let parsed = new Date(dateString);
    if (Number.isNaN(parsed.getTime())) {
      parsed = new Date(String(dateString).replace(" ", "T") + "Z");
    }
    if (Number.isNaN(parsed.getTime())) return "";

    const diff = Math.max(0, Math.floor((Date.now() - parsed.getTime()) / 1000));
    if (diff < 60) return "now";
    if (diff < 3600) return Math.floor(diff / 60) + "m";
    if (diff < 86400) return Math.floor(diff / 3600) + "h";
    if (diff < 604800) return Math.floor(diff / 86400) + "d";
    return Math.floor(diff / 604800) + "w";
  }

  function getNotificationMessage(type) {
    switch (type) {
      case "follow":
        return "followed you";
      case "like":
        return "liked your post";
      case "comment":
        return "commented:";
      case "reply":
        return "replied:";
      case "comment_like":
        return "liked your comment";
      case "repost":
        return "reposted your post";
      case "mention":
        return "mentioned you";
      default:
        return "interacted with you";
    }
  }

  function renderNotificationsHTML(data) {
    if (!Array.isArray(data) || !data.length) {
      return '<p style="padding:20px; text-align:center; color:#94a3b8;">No notifications yet.</p>';
    }

    const esc = window.escapeHtml;
    const postRelatedTypes = new Set(["like", "comment", "reply", "comment_like", "repost", "mention"]);

    return data
      .map((n) => {
        const senderUsername = esc(n[1]);
        const type = n[2];
        const createdAt = n[3];
        const pic = esc(n[4] || "/static/default.png");
        const senderId = Number(n[5]);
        const postId = n[6];
        const commentText = esc(n[7] || "");
        const thumbnail = esc(n[8] || "");
        const postOwnerId = n[9];
        const isFollowingSender = Boolean(n[10]);

        let commentPreview = "";
        if ((type === "comment" || type === "reply" || type === "mention") && commentText) {
          commentPreview = `<div class="notification-comment">${commentText}</div>`;
        }

        let rightSide = "";
        if (postRelatedTypes.has(type) && thumbnail && postId && postOwnerId) {
          rightSide = `
            <a href="/post/${encodeURIComponent(postId)}/${encodeURIComponent(postOwnerId)}">
              <img src="${thumbnail}" class="notification-thumb" alt="Post preview">
            </a>`;
        } else if (type === "follow") {
          rightSide = `
            <button
              class="follow-btn ${isFollowingSender ? "following" : ""}"
              data-user-id="${senderId}"
              data-follows-me="1"
              onclick="event.stopPropagation(); notificationFollow(${senderId}, this)"
            >${isFollowingSender ? '<span class="bolt">⚡</span> Following' : "Follow Back"}</button>`;
        }

        const message = getNotificationMessage(type);

        return `
          <div class="notification-item">
            <img src="${pic}" class="notification-avatar" alt="${senderUsername}">
            <div class="notification-content">
              <div>
                <a href="/user/${senderUsername}" class="notification-user">${senderUsername}</a>
                ${esc(message)}
              </div>
              ${commentPreview}
              <div class="notification-time">${esc(formatTime(createdAt))}</div>
            </div>
            <div class="notification-right">${rightSide}</div>
          </div>`;
      })
      .join("");
  }

  async function loadNotificationsInto(containerId) {
    const list = document.getElementById(containerId);
    if (!list) return;
    if (cachedNotifications) {
      list.innerHTML = renderNotificationsHTML(cachedNotifications);
    } else {
      list.innerHTML = '<p style="padding:20px; text-align:center; color:var(--text-muted);">Loading...</p>';
    }
    try {
      const data = await window.apiFetch("/notifications-data");
      cachedNotifications = data;
      list.innerHTML = renderNotificationsHTML(data);
    } catch (err) {
      if (!cachedNotifications) {
        list.innerHTML = '<p style="padding:20px; text-align:center; color:var(--accent-like);">Failed to load notifications.</p>';
      }
    }
  }

  async function notificationFollow(userId, btn) {
    await window.toggleFollow(userId, btn);
  }

  window.openNotifications = openNotifications;
  window.closeNotifications = closeNotifications;
  window.notificationFollow = notificationFollow;
})();
