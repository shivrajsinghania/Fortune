/* Comment modal integrated with centralized FortuneRouter */
(function () {
  let replyParentId = null;
  let closeTimer = null;
  let activeCommentsReqId = 0;
  const commentsCache = new Map();

  function clearReplyTarget() {
    replyParentId = null;
    const pill = document.getElementById("replyIndicator");
    if (pill) pill.style.display = "none";
  }

  function hideCommentsDOM() {
    document.body.classList.remove("modal-open");
    clearReplyTarget();
    const modal = document.getElementById("commentModal");
    if (!modal) return;
    modal.classList.remove("modal-visible");
    if (closeTimer) clearTimeout(closeTimer);
    closeTimer = setTimeout(() => {
      modal.style.display = "none";
      closeTimer = null;
    }, 190);
  }

  if (window.FortuneRouter) {
    window.FortuneRouter.registerModal("commentModal", hideCommentsDOM);
  }

  function renderCommentHtml(c, isReply = false) {
    const esc = window.escapeHtml;
    const me = parseInt(window.currentUserId || 0, 10);
    const commentId = Array.isArray(c) ? c[0] : c.id;
    const text = esc(Array.isArray(c) ? c[1] : c.text);
    const username = esc(Array.isArray(c) ? c[2] : c.username);
    const authorId = parseInt(Array.isArray(c) ? c[3] : c.user_id, 10);
    const pic = esc((Array.isArray(c) ? c[4] : c.profile_pic) || "/static/default.png");
    const likeCount = Number(Array.isArray(c) ? c[5] : c.like_count) || 0;
    const likedByUser = Boolean(Array.isArray(c) ? c[6] : c.liked_by_user);

    return `
      <div class="comment ${isReply ? "comment-reply" : ""}" data-id="${commentId}">
        <div class="comment-top">
          <img src="${pic}" loading="lazy" class="comment-avatar">
          <a href="/user/${username}" class="username-link">@${username}</a>
        </div>
        <div class="comment-body">
          <span class="text">${text}</span>
          <div class="comment-actions">
            <button class="icon-btn" type="button" onclick="replyToComment(${commentId}, '${username}')" aria-label="Reply">
              <svg viewBox="0 0 24 24" class="icon">
                <path d="M10 9V5l-7 7 7 7v-4c5 0 8 1 11 5-1-7-4-11-11-11z"/>
              </svg>
            </button>
            <button class="icon-btn comment-like-btn ${likedByUser ? "liked" : ""}" type="button" onclick="likeComment(${commentId}, this)">
              <svg viewBox="0 0 24 24" class="icon">
                <path d="M12 21s-7-5.2-9.5-8.3C.5 9.5 2.5 5 6.5 5 9 5 10.5 6.5 12 8 13.5 6.5 15 5 17.5 5 21.5 5 23.5 9.5 21.5 12.7 19 15.8 12 21 12 21z"/>
              </svg>
            </button>
            <span class="comment-like-count">${likeCount}</span>
            ${
              authorId === me
                ? `<button class="icon-btn delete" type="button" onclick="confirmDeleteComment(${commentId})">
                    <svg viewBox="0 0 24 24" class="icon delete-icon">
                      <path d="M6 6l12 12M18 6l-12 12"/>
                    </svg>
                  </button>`
                : ""
            }
          </div>
        </div>
        ${isReply ? "" : `<div class="comment-replies" data-replies-for="${commentId}"></div>`}
      </div>`;
  }

  function renderCommentsList(commentsList, data) {
    if (!Array.isArray(data) || data.length === 0) {
      commentsList.innerHTML = `<div style="padding:20px; text-align:center; color:var(--text-muted);">No comments yet. Be the first!</div>`;
      return;
    }

    const topLevel = [];
    const repliesByParent = new Map();
    data.forEach((c) => {
      const parentId = Array.isArray(c) ? c[7] : c.parent_id;
      if (parentId) {
        if (!repliesByParent.has(parentId)) repliesByParent.set(parentId, []);
        repliesByParent.get(parentId).push(c);
      } else {
        topLevel.push(c);
      }
    });

    commentsList.innerHTML = topLevel.map((c) => renderCommentHtml(c, false)).join("");

    repliesByParent.forEach((replies, parentId) => {
      const container = commentsList.querySelector(`[data-replies-for="${parentId}"]`);
      if (container) {
        container.innerHTML = replies
          .slice()
          .reverse()
          .map((r) => renderCommentHtml(r, true))
          .join("");
      } else {
        commentsList.insertAdjacentHTML(
          "beforeend",
          replies.map((r) => renderCommentHtml(r, true)).join("")
        );
      }
    });
  }

  function openComments(postId) {
    const modal = document.getElementById("commentModal");
    const commentsList = document.getElementById("commentsList");
    if (!modal || !commentsList) return;

    if (closeTimer) {
      clearTimeout(closeTimer);
      closeTimer = null;
    }

    clearReplyTarget();
    document.body.classList.add("modal-open");
    window.currentPostId = postId;
    const reqId = ++activeCommentsReqId;

    if (commentsCache.has(postId)) {
      renderCommentsList(commentsList, commentsCache.get(postId));
    } else {
      commentsList.innerHTML = `<div style="padding:20px; text-align:center; color:var(--text-muted);">Loading comments...</div>`;
    }

    modal.style.display = "flex";
    requestAnimationFrame(() => modal.classList.add("modal-visible"));

    if (window.FortuneRouter) {
      window.FortuneRouter.openModal("commentModal");
    }

    window.apiFetch(`/comments/${postId}`)
      .then((data) => {
        if (reqId !== activeCommentsReqId) return;
        commentsCache.set(postId, data);
        renderCommentsList(commentsList, data);
      })
      .catch(() => {
        if (reqId !== activeCommentsReqId) return;
        if (!commentsCache.has(postId)) {
          commentsList.innerHTML = `<div style="padding:20px; text-align:center; color:var(--accent-like);">Failed to load comments.</div>`;
        }
      });
  }

  function closeComments() {
    clearReplyTarget();
    if (window.FortuneRouter) {
      window.FortuneRouter.closeModal("commentModal");
    } else {
      hideCommentsDOM();
    }
  }

  function replyToComment(commentId, username) {
    // Support both replyToComment(id, username) and legacy replyToComment(username)
    if (typeof commentId === "string" && !username) {
      username = commentId;
      commentId = null;
    }
    replyParentId = commentId || null;
    const pill = document.getElementById("replyIndicator");
    const pillText = document.getElementById("replyIndicatorText");
    if (pill && pillText) {
      pillText.textContent = `Replying to @${username}`;
      pill.style.display = "flex";
    }
    const input = document.getElementById("commentText");
    if (input) {
      if (!input.value.startsWith(`@${username} `)) {
        input.value = `@${username} ` + input.value;
      }
      input.focus();
    }
  }

  function getPostCommentCountEl(postId) {
    const btn = document.querySelector(`.comment-btn[onclick="openComments(${postId})"]`);
    return btn ? btn.nextElementSibling : null;
  }

  function sendComment() {
    const input = document.getElementById("commentText");
    const commentsList = document.getElementById("commentsList");
    if (!input || !commentsList || !window.currentPostId) return;

    const text = input.value.trim();
    if (!text) return;

    input.value = "";
    const tempId = "temp-" + Date.now();
    const esc = window.escapeHtml;
    const pic = esc(window.currentProfilePic || "/static/default.png");

    // Clear empty state placeholder if present
    if (!commentsList.querySelector(".comment")) {
      commentsList.innerHTML = "";
    }

    const parentId = replyParentId;
    clearReplyTarget();

    const newCommentHtml = `
      <div class="comment new-comment ${parentId ? "comment-reply" : ""}" data-id="${tempId}">
        <div class="comment-top">
          <img src="${pic}" loading="lazy" class="comment-avatar">
          <a href="/profile" class="username-link">@You</a>
        </div>
        <div class="comment-body">
          <span class="text">${esc(text)}</span>
          <div class="comment-actions">
            <button class="icon-btn comment-like-btn" type="button" onclick="likeComment('${tempId}', this)">
              <svg viewBox="0 0 24 24" class="icon">
                <path d="M12 21s-7-5.2-9.5-8.3C.5 9.5 2.5 5 6.5 5 9 5 10.5 6.5 12 8 13.5 6.5 15 5 17.5 5 21.5 5 23.5 9.5 21.5 12.7 19 15.8 12 21 12 21z"/>
              </svg>
            </button>
            <span class="comment-like-count">0</span>
            <button class="icon-btn delete" type="button" onclick="confirmDeleteComment('${tempId}')">
              <svg viewBox="0 0 24 24" class="icon delete-icon">
                <path d="M6 6l12 12M18 6l-12 12"/>
              </svg>
            </button>
          </div>
        </div>
        ${parentId ? "" : `<div class="comment-replies" data-replies-for="${tempId}"></div>`}
      </div>`;

    const parentRepliesContainer = parentId
      ? commentsList.querySelector(`[data-replies-for="${parentId}"]`)
      : null;
    if (parentRepliesContainer) {
      parentRepliesContainer.insertAdjacentHTML("beforeend", newCommentHtml);
    } else {
      commentsList.insertAdjacentHTML("afterbegin", newCommentHtml);
    }

    const countElement = getPostCommentCountEl(window.currentPostId);
    if (countElement) {
      countElement.innerText = (parseInt(countElement.innerText, 10) || 0) + 1;
    }

    const payload = parentId ? { text, parent_id: parentId } : { text };
    window
      .apiFetch(`/add-comment/${window.currentPostId}`, {
        method: "POST",
        body: JSON.stringify(payload),
      })
      .then((data) => {
        const tempComment = document.querySelector(`[data-id="${tempId}"]`);
        if (tempComment) {
          tempComment.setAttribute("data-id", data.comment_id);
          const likeBtn = tempComment.querySelector(".comment-like-btn");
          if (likeBtn) likeBtn.setAttribute("onclick", `likeComment(${data.comment_id}, this)`);
          const deleteBtn = tempComment.querySelector(".delete");
          if (deleteBtn) deleteBtn.setAttribute("onclick", `confirmDeleteComment(${data.comment_id})`);
        }
      })
      .catch(() => {
        const tempComment = document.querySelector(`[data-id="${tempId}"]`);
        if (tempComment) tempComment.remove();
        if (countElement) {
          countElement.innerText = Math.max(0, (parseInt(countElement.innerText, 10) || 1) - 1);
        }
        alert("Comment failed!");
      });
  }

  function outsideClick(e) {
    if (e.target && e.target.id === "commentModal") {
      closeComments();
    }
  }

  function deleteComment(commentId) {
    const el = document.querySelector(`.comment[data-id="${commentId}"]`);
    if (!el) return;

    el.classList.add("removing");
    const countElement = getPostCommentCountEl(window.currentPostId);
    if (countElement) {
      countElement.innerText = Math.max(0, (parseInt(countElement.innerText, 10) || 0) - 1);
    }

    setTimeout(() => el.remove(), 250);

    window
      .apiFetch(`/delete-comment/${commentId}`, { method: "POST" })
      .then((data) => {
        if (!data.success) alert("Delete failed!");
      })
      .catch(() => alert("Delete failed!"));
  }

  function confirmDeleteComment(commentId) {
    if (!confirm("Delete this comment?")) return;
    deleteComment(commentId);
  }

  async function likeComment(commentId, button) {
    if (String(commentId).startsWith("temp-")) return;
    if (button.dataset.loading === "true") return;
    button.dataset.loading = "true";

    const countElement = button.nextElementSibling;
    const currentCount = parseInt(countElement.innerText, 10) || 0;
    const isLiked = button.classList.contains("liked");

    if (isLiked) {
      button.classList.remove("liked");
      countElement.innerText = Math.max(0, currentCount - 1);
    } else {
      button.classList.add("liked");
      countElement.innerText = currentCount + 1;
    }

    button.classList.remove("pop");
    void button.offsetWidth;
    button.classList.add("pop");

    try {
      const data = await window.apiFetch(`/like-comment/${commentId}`, { method: "POST" });
      countElement.innerText = data.comment_likes;
    } catch (error) {
      console.error(error);
      if (isLiked) button.classList.add("liked");
      else button.classList.remove("liked");
      countElement.innerText = currentCount;
    } finally {
      setTimeout(() => {
        button.dataset.loading = "false";
      }, 250);
    }
  }

  // Enter key to submit comment
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target && e.target.id === "commentText") {
      e.preventDefault();
      sendComment();
    }
  });

  // ===== SWIPE TO CLOSE =====
  let startY = 0;
  let currentY = 0;
  let isDragging = false;
  let velocityY = 0;
  let lastY = 0;
  let lastTime = 0;
  let swipeSource = null;

  const CLOSE_THRESHOLD = 0.35;
  const VELOCITY_THRESHOLD = 0.5;

  function getModalEls() {
    return {
      modal: document.getElementById("commentModal"),
      content: document.querySelector("#commentModal .modal-content"),
      header: document.querySelector("#commentModal .modal-header"),
      list: document.getElementById("commentsList"),
    };
  }

  function isModalOpen() {
    const m = document.getElementById("commentModal");
    return m && m.style.display === "flex";
  }

  function onDragStart(y, source) {
    const { content } = getModalEls();
    if (!content) return;
    isDragging = true;
    swipeSource = source;
    startY = y;
    currentY = 0;
    lastY = y;
    lastTime = Date.now();
    velocityY = 0;
    content.style.transition = "none";
  }

  function onDragMove(y) {
    if (!isDragging) return;
    const { content, modal, list } = getModalEls();
    if (!content) return;

    if (swipeSource === "list" && list && list.scrollTop > 2) {
      onDragCancel();
      return;
    }

    const delta = y - startY;
    if (delta < 0) {
      content.style.transform = "translateY(0)";
      return;
    }

    currentY = delta;
    const now = Date.now();
    const dt = now - lastTime;
    if (dt > 0) velocityY = (y - lastY) / dt;
    lastY = y;
    lastTime = now;

    content.style.transform = `translateY(${currentY}px)`;
    const progress = Math.min(currentY / (content.offsetHeight * CLOSE_THRESHOLD), 1);
    modal.style.background = `rgba(0,0,0,${0.6 * (1 - progress * 0.7)})`;
  }

  function onDragEnd() {
    if (!isDragging) return;
    isDragging = false;
    swipeSource = null;
    const { content, modal } = getModalEls();
    if (!content) return;

    const modalH = content.offsetHeight;
    const shouldClose = currentY > modalH * CLOSE_THRESHOLD || velocityY > VELOCITY_THRESHOLD;

    if (shouldClose) {
      content.style.transition = "transform 0.3s cubic-bezier(0.22, 1, 0.36, 1)";
      modal.style.transition = "background 0.3s ease";
      content.style.transform = `translateY(${modalH}px)`;
      modal.style.background = "rgba(0,0,0,0)";
      setTimeout(() => {
        content.style.transform = "";
        content.style.transition = "";
        modal.style.background = "";
        modal.style.transition = "";
        closeComments();
      }, 300);
    } else {
      content.style.transition = "transform 0.3s cubic-bezier(0.22, 1, 0.36, 1)";
      modal.style.transition = "background 0.3s ease";
      content.style.transform = "translateY(0)";
      modal.style.background = "rgba(0,0,0,0.6)";
      setTimeout(() => {
        content.style.transition = "";
        modal.style.transition = "";
        modal.style.background = "";
      }, 300);
    }
  }

  function onDragCancel() {
    if (!isDragging) return;
    isDragging = false;
    swipeSource = null;
    const { content, modal } = getModalEls();
    if (!content) return;
    content.style.transition = "transform 0.3s cubic-bezier(0.22, 1, 0.36, 1)";
    content.style.transform = "translateY(0)";
    modal.style.background = "rgba(0,0,0,0.6)";
    setTimeout(() => {
      content.style.transition = "";
    }, 300);
  }

  document.addEventListener("touchstart", (e) => {
    const { header, list } = getModalEls();
    if (!isModalOpen()) return;
    if (header && header.contains(e.target)) onDragStart(e.touches[0].clientY, "header");
    else if (list && list.contains(e.target) && list.scrollTop <= 2) onDragStart(e.touches[0].clientY, "list");
  }, { passive: true });

  document.addEventListener("touchmove", (e) => {
    if (isDragging) onDragMove(e.touches[0].clientY);
  }, { passive: true });

  document.addEventListener("touchend", () => {
    if (isDragging) onDragEnd();
  });

  document.addEventListener("mousedown", (e) => {
    const { header } = getModalEls();
    if (header && header.contains(e.target) && isModalOpen()) {
      onDragStart(e.clientY, "header");
    }
  });

  document.addEventListener("mousemove", (e) => {
    if (isDragging) onDragMove(e.clientY);
  });

  document.addEventListener("mouseup", () => {
    if (isDragging) onDragEnd();
  });

  window.openComments = openComments;
  window.closeComments = closeComments;
  window.sendComment = sendComment;
  window.outsideClick = outsideClick;
  window.confirmDeleteComment = confirmDeleteComment;
  window.likeComment = likeComment;
  window.replyToComment = replyToComment;
  window.clearReplyTarget = clearReplyTarget;
})();
