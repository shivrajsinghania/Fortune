/* Real-time Chat page controller integrated with FortuneRouter */
(function () {
  let socket = null;
  let loadedMessageIds = new Set();
  let lastMessageId = 0;
  let activeCurrentUserId = null;
  let activeReceiverId = null;
  let typingTimeout = null;
  let remoteTypingTimeout = null;
  let pollTimer = null;
  let isTyping = false;

  function isPollingMode() {
    return window.FORTUNE_REALTIME_MODE === "polling";
  }

  function getSocket() {
    if (isPollingMode()) return null;
    if (window.FortuneSocket) {
      socket = window.FortuneSocket;
      return socket;
    }
    if (window.FortuneRealtime && typeof window.FortuneRealtime.getSocket === "function") {
      socket = window.FortuneRealtime.getSocket();
      return socket;
    }
    if (!socket && typeof io === "function") {
      socket = io();
      window.FortuneSocket = socket;
    }
    return socket;
  }

  function setTypingStatus(active) {
    const el = document.getElementById("typingIndicator");
    if (!el) return;
    const defaultStatus = el.dataset.defaultStatus || "Active now";
    if (active) {
      el.textContent = "typing...";
      el.classList.add("is-typing");
      el.style.color = "#00ffcc";
    } else {
      el.textContent = defaultStatus;
      el.classList.remove("is-typing");
      el.style.color = "";
    }
  }

  function appendMessage(text, type, messageId = null, isRead = 0) {
    const messages = document.getElementById("messages");
    if (!messages) return;

    const div = document.createElement("div");
    div.classList.add("message", type);
    if (messageId !== null) {
      div.dataset.id = messageId;
    }

    const textSpan = document.createElement("span");
    textSpan.className = "message-text";
    textSpan.textContent = text;
    div.appendChild(textSpan);

    if (type === "sent") {
      const receipt = document.createElement("span");
      receipt.className = "read-receipt";
      receipt.style.marginLeft = "6px";
      receipt.style.fontSize = "11px";
      receipt.style.opacity = isRead ? "0.95" : "0.65";
      if (isRead) {
        receipt.classList.add("is-read");
        receipt.textContent = "✓✓";
      } else {
        receipt.textContent = "✓";
      }
      div.appendChild(receipt);
    }

    messages.appendChild(div);
    messages.scrollTop = messages.scrollHeight;
  }

  function markAllSentAsRead() {
    const messages = document.getElementById("messages");
    if (!messages) return;
    messages.querySelectorAll(".message.sent .read-receipt").forEach((el) => {
      el.textContent = "✓✓";
      el.style.opacity = "0.95";
      el.classList.add("is-read");
    });
  }

  function emitMarkRead() {
    if (!activeCurrentUserId || !activeReceiverId) return;
    const sock = getSocket();
    if (sock && sock.connected) {
      sock.emit("mark_read", {
        sender_id: activeReceiverId,
        reader_id: activeCurrentUserId,
      });
    } else if (window.apiFetch) {
      window.apiFetch(`/chat/${activeReceiverId}/read`, { method: "POST" }).catch(() => {});
    }
  }

  function onReceiveMessage(data) {
    if (!activeCurrentUserId || !activeReceiverId || !data) return;

    const isCurrentChat =
      (Number(data.sender_id) === Number(activeCurrentUserId) &&
        Number(data.receiver_id) === Number(activeReceiverId)) ||
      (Number(data.sender_id) === Number(activeReceiverId) &&
        Number(data.receiver_id) === Number(activeCurrentUserId));

    if (!isCurrentChat) return;
    if (loadedMessageIds.has(data.message_id)) return;

    const isSent = Number(data.sender_id) === Number(activeCurrentUserId);
    const type = isSent ? "sent" : "received";

    if (isSent) {
      const pending = document.querySelector('#messages .message.sent[data-pending="1"]');
      if (pending && pending.querySelector(".message-text")?.textContent === data.message) {
        pending.dataset.id = data.message_id;
        delete pending.dataset.pending;
        loadedMessageIds.add(data.message_id);
        return;
      }
    }

    appendMessage(data.message, type, data.message_id, data.is_read ? 1 : 0);
    loadedMessageIds.add(data.message_id);

    if (!isSent) {
      setTypingStatus(false);
      emitMarkRead();
    }
  }

  function onUserTyping(data) {
    if (!activeReceiverId || !data) return;
    if (Number(data.sender_id) !== Number(activeReceiverId)) return;
    setTypingStatus(true);
    clearTimeout(remoteTypingTimeout);
    remoteTypingTimeout = setTimeout(() => setTypingStatus(false), 3000);
  }

  function onUserStopTyping(data) {
    if (!activeReceiverId || !data) return;
    if (Number(data.sender_id) !== Number(activeReceiverId)) return;
    clearTimeout(remoteTypingTimeout);
    setTypingStatus(false);
  }

  function onMessagesRead(data) {
    if (!activeReceiverId || !data) return;
    if (Number(data.reader_id) === Number(activeReceiverId)) {
      markAllSentAsRead();
    }
  }

  function emitStopTyping() {
    if (!isTyping || !activeCurrentUserId || !activeReceiverId) return;
    isTyping = false;
    clearTimeout(typingTimeout);
    const sock = getSocket();
    if (sock && sock.connected) {
      sock.emit("stop_typing", {
        sender_id: activeCurrentUserId,
        receiver_id: activeReceiverId,
      });
    }
  }

  function onInput(e) {
    if (!e.target || e.target.id !== "messageInput") return;
    if (!activeCurrentUserId || !activeReceiverId) return;

    const sock = getSocket();
    if (sock && sock.connected) {
      if (!isTyping) {
        isTyping = true;
        sock.emit("typing", {
          sender_id: activeCurrentUserId,
          receiver_id: activeReceiverId,
        });
      }
      clearTimeout(typingTimeout);
      typingTimeout = setTimeout(emitStopTyping, 1500);
    }
  }

  function onKeyDown(e) {
    if (e.key === "Enter" && e.target && e.target.id === "messageInput") {
      e.preventDefault();
      sendMessage();
    }
  }

  async function loadMessages() {
    if (!activeReceiverId) return;
    try {
      const data = await window.apiFetch(`/get-messages/${activeReceiverId}`);
      data.forEach((msg) => {
        const senderId = msg[0];
        const text = msg[1];
        const messageId = Number(msg[2]);
        const isRead = Number(msg[3] || 0);
        if (messageId > lastMessageId) lastMessageId = messageId;
        if (loadedMessageIds.has(messageId)) return;
        const type = Number(senderId) === Number(activeCurrentUserId) ? "sent" : "received";
        appendMessage(text, type, messageId, isRead);
        loadedMessageIds.add(messageId);
      });
      emitMarkRead();
      if (window.FortuneRealtime && typeof window.FortuneRealtime.refreshBadges === "function") {
        window.FortuneRealtime.refreshBadges();
      }
    } catch (error) {
      console.error("Failed to load messages:", error);
      if (typeof window.showToast === "function") {
        window.showToast("Failed to load messages", "error");
      }
    }
  }

  async function pollNewMessages() {
    if (!activeReceiverId || document.visibilityState !== "visible") return;
    try {
      const data = await window.apiFetch(`/chat/${activeReceiverId}/messages?after_id=${lastMessageId}`);
      const list = (data && data.messages) || [];
      list.forEach((msg) => {
        const messageId = Number(msg.id);
        if (messageId > lastMessageId) lastMessageId = messageId;
        if (loadedMessageIds.has(messageId)) return;
        const type = Number(msg.sender_id) === Number(activeCurrentUserId) ? "sent" : "received";
        appendMessage(msg.message, type, messageId, Number(msg.is_read || 0));
        loadedMessageIds.add(messageId);
      });
    } catch (_) {
      // Ignore transient polling errors
    }
  }

  function sendMessage() {
    const input = document.getElementById("messageInput");
    if (!input || !activeCurrentUserId || !activeReceiverId) return;

    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    emitStopTyping();

    const tempId = "temp-" + Date.now() + "-" + Math.random().toString(36).slice(2, 6);
    appendMessage(text, "sent", tempId, 0);
    const added = document.querySelector(`#messages .message.sent[data-id="${tempId}"]`);
    if (added) added.dataset.pending = "1";

    const sock = getSocket();
    if (sock && sock.connected) {
      sock.emit("send_message", {
        sender_id: activeCurrentUserId,
        receiver_id: activeReceiverId,
        message: text,
      });
    } else {
      window
        .apiFetch(`/chat/${activeReceiverId}/send`, {
          method: "POST",
          body: JSON.stringify({ message: text }),
        })
        .then((res) => {
          const msgId = Number(res.message_id);
          if (msgId > lastMessageId) lastMessageId = msgId;
          if (res.success && msgId) {
            if (added) {
              added.dataset.id = String(msgId);
              delete added.dataset.pending;
            }
            loadedMessageIds.add(msgId);
          }
        })
        .catch(() => {
          if (added) added.remove();
          if (typeof window.showToast === "function") {
            window.showToast("Message failed to send", "error");
          } else {
            alert("Message failed!");
          }
        });
    }
  }

  function initChatPage() {
    const root = document.getElementById("chatApp");
    if (!root) return;

    activeCurrentUserId = Number(root.dataset.currentUserId);
    activeReceiverId = Number(root.dataset.otherUserId);
    loadedMessageIds = new Set();
    lastMessageId = 0;
    isTyping = false;

    const sock = getSocket();
    if (sock) {
      sock.off("receive_message", onReceiveMessage);
      sock.on("receive_message", onReceiveMessage);

      sock.off("user_typing", onUserTyping);
      sock.on("user_typing", onUserTyping);

      sock.off("user_stop_typing", onUserStopTyping);
      sock.on("user_stop_typing", onUserStopTyping);

      sock.off("messages_read", onMessagesRead);
      sock.on("messages_read", onMessagesRead);
    }

    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("input", onInput);
    loadMessages().then(() => {
      if (isPollingMode() || !sock) {
        if (pollTimer) clearInterval(pollTimer);
        pollTimer = setInterval(pollNewMessages, 3000);
      }
    });
  }

  function cleanupChatPage() {
    emitStopTyping();
    clearTimeout(typingTimeout);
    clearTimeout(remoteTypingTimeout);
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }

    const sock = getSocket();
    if (sock) {
      sock.off("receive_message", onReceiveMessage);
      sock.off("user_typing", onUserTyping);
      sock.off("user_stop_typing", onUserStopTyping);
      sock.off("messages_read", onMessagesRead);
    }

    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("input", onInput);
    loadedMessageIds = new Set();
    lastMessageId = 0;
    activeCurrentUserId = null;
    activeReceiverId = null;
  }

  if (window.FortuneRouter) {
    window.FortuneRouter.registerPage("chat", {
      init: initChatPage,
      cleanup: cleanupChatPage,
    });
  }

  window.sendMessage = sendMessage;
})();
