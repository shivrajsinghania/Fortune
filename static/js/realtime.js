/* Global Real-Time Client (Socket.IO + Badge Sync) for Fortune */
(function () {
  let notifCount = 0;
  let dmCount = 0;
  let badgePollTimer = null;

  function isPollingMode() {
    return window.FORTUNE_REALTIME_MODE === "polling";
  }

  function getSocket() {
    if (isPollingMode()) return null;
    if (!window.FortuneSocket && typeof io === "function") {
      window.FortuneSocket = io();
    }
    return window.FortuneSocket || null;
  }

  function updateBadgeElement(id, count) {
    const el = document.getElementById(id);
    if (!el) return;
    const safeCount = Math.max(0, Number(count) || 0);
    if (safeCount > 0) {
      el.textContent = safeCount > 99 ? "99+" : String(safeCount);
      el.style.display = "inline-flex";
      el.classList.add("has-unread");
    } else {
      el.textContent = "0";
      el.style.display = "none";
      el.classList.remove("has-unread");
    }
  }

  function setNotifCount(count) {
    notifCount = Math.max(0, Number(count) || 0);
    updateBadgeElement("notifBadge", notifCount);
    updateBadgeElement("sidebarNotifBadge", notifCount);
  }

  function setDmCount(count) {
    dmCount = Math.max(0, Number(count) || 0);
    updateBadgeElement("dmBadge", dmCount);
    updateBadgeElement("sidebarDmBadge", dmCount);
  }

  function isChattingWith(senderId) {
    const chatApp = document.getElementById("chatApp");
    if (!chatApp) return false;
    return Number(chatApp.dataset.otherUserId) === Number(senderId);
  }

  function formatNotificationToast(data) {
    const who = data && data.sender_username ? `@${data.sender_username}` : "Someone";
    const type = data && data.type ? data.type : "";
    switch (type) {
      case "follow":
        return `${who} started following you`;
      case "like":
        return `${who} liked your post`;
      case "comment":
        return `${who} commented on your post`;
      case "reply":
        return `${who} replied to your comment`;
      case "comment_like":
        return `${who} liked your comment`;
      case "repost":
        return `${who} reposted your post`;
      case "mention":
        return `${who} mentioned you`;
      default:
        return "You have a new notification";
    }
  }

  function onNewNotification(data) {
    setNotifCount(notifCount + 1);
    if (typeof window.showToast === "function") {
      window.showToast(formatNotificationToast(data), "info");
    }
  }

  function onUnreadDmUpdate(data) {
    const senderId = data && data.sender_id;
    if (senderId && isChattingWith(senderId)) {
      return;
    }
    setDmCount(dmCount + 1);
    if (typeof window.showToast === "function") {
      const preview = data && data.message ? String(data.message).slice(0, 60) : "New direct message";
      window.showToast(`New message: ${preview}`, "info");
    }
  }

  async function refreshBadges() {
    if (!window.currentUserId || !window.apiFetch) return;

    try {
      const notifRes = await window.apiFetch("/notifications/unread-count");
      if (notifRes && typeof notifRes.count === "number") {
        setNotifCount(notifRes.count);
      }
    } catch (_) {
      // Ignore transient auth/network errors on badge refresh
    }

    try {
      const discoveryRes = await window.apiFetch("/api/discovery");
      if (discoveryRes) {
        if (typeof discoveryRes.unread_notifications === "number") {
          setNotifCount(discoveryRes.unread_notifications);
        }
        if (typeof discoveryRes.unread_dms === "number") {
          setDmCount(discoveryRes.unread_dms);
        }
      }
    } catch (_) {
      // /api/discovery is optional
    }
  }

  function initRealtime() {
    if (!window.currentUserId) return;
    if (isPollingMode()) {
      refreshBadges();
      if (!badgePollTimer) {
        badgePollTimer = setInterval(() => {
          if (document.visibilityState === "visible") {
            refreshBadges();
          }
        }, 15000);
      }
      return;
    }
    const sock = getSocket();
    if (sock) {
      sock.off("new_notification", onNewNotification);
      sock.on("new_notification", onNewNotification);

      sock.off("unread_dm_update", onUnreadDmUpdate);
      sock.on("unread_dm_update", onUnreadDmUpdate);
    }
    refreshBadges();
  }

  window.FortuneRealtime = {
    getSocket,
    refreshBadges,
    setNotifCount,
    setDmCount,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initRealtime);
  } else {
    initRealtime();
  }
})();
