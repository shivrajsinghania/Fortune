/* Post interactions (like, delete, image skeleton, feed pagination) */
window.currentPostId = null;

function showDeleteLoader() {
  const deleteLoader = document.getElementById("deleteLoader");
  if (deleteLoader) deleteLoader.classList.add("show");
}

function hideDeleteLoader() {
  const deleteLoader = document.getElementById("deleteLoader");
  if (deleteLoader) deleteLoader.classList.remove("show");
}

async function likePost(postId, button) {
  const countElement = button.parentElement.querySelector(".like-count");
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
    const data = await window.apiFetch(`/like/${postId}`, { method: "POST" });
    countElement.innerText = data.likes;
  } catch (err) {
    console.error(err);
    if (isLiked) button.classList.add("liked");
    else button.classList.remove("liked");
    countElement.innerText = currentCount;
  }
}

function imageLoaded(img) {
  if (!img) return;
  const wrapper = img.closest(".image-wrapper");
  if (wrapper) wrapper.classList.add("loaded");
}

function imageError(img) {
  if (!img) return;
  const wrapper = img.closest(".image-wrapper");
  const slide = img.closest(".carousel-slide");
  if (slide) {
    slide.innerHTML = `<div class="broken-media-fallback">Image unavailable</div>`;
    if (wrapper) wrapper.classList.add("loaded");
    return;
  }
  if (wrapper) {
    wrapper.classList.add("loaded", "media-broken");
    img.style.display = "none";
    if (!wrapper.querySelector(".broken-media-fallback")) {
      wrapper.insertAdjacentHTML("beforeend", `<div class="broken-media-fallback">Image unavailable</div>`);
    }
  }
}

function doubleTapLike(postId, wrapper) {
  if (!wrapper) return;
  const heart = wrapper.querySelector(".double-tap-heart");
  if (heart) {
    heart.classList.remove("animate");
    void heart.offsetWidth;
    heart.classList.add("animate");
  }
  const postCard = wrapper.closest(".feed, .total-post") || document.getElementById(`post-${postId}`);
  const likeBtn = postCard ? postCard.querySelector(".like-btn") : null;
  if (likeBtn && !likeBtn.classList.contains("liked")) {
    likePost(postId, likeBtn);
  }
}

function updateCarousel(carousel, nextIndex) {
  const total = Number(carousel.dataset.total || 1);
  const clamped = ((nextIndex % total) + total) % total;
  carousel.dataset.index = String(clamped);
  const track = carousel.querySelector(".carousel-track");
  if (track) {
    track.style.transform = `translateX(-${clamped * 100}%)`;
  }
  carousel.querySelectorAll(".carousel-dot").forEach((dot, idx) => {
    dot.classList.toggle("active", idx === clamped);
  });
}

function slideCarousel(btn, dir) {
  const carousel = btn && btn.closest(".post-carousel");
  if (!carousel) return;
  const current = Number(carousel.dataset.index || 0);
  updateCarousel(carousel, current + dir);
}

function goToSlide(dot, idx) {
  const carousel = dot && dot.closest(".post-carousel");
  if (!carousel) return;
  updateCarousel(carousel, idx);
}

async function repostPost(postId, button) {
  if (!button) return;
  const countEl = button.nextElementSibling;
  const prevCount = countEl ? parseInt(countEl.innerText, 10) || 0 : 0;
  const wasReposted = button.classList.contains("reposted");
  const nextReposted = !wasReposted;

  button.classList.toggle("reposted", nextReposted);
  if (countEl) countEl.innerText = wasReposted ? Math.max(0, prevCount - 1) : prevCount + 1;
  if (window.showToast) {
    window.showToast(nextReposted ? "Reposted" : "Repost removed", "success", `repost-${postId}`);
  }

  try {
    const data = await window.apiFetch(`/repost/${postId}`, { method: "POST" });
    if (countEl && data.reposts !== undefined) countEl.innerText = data.reposts;
    const isNow = data.reposted !== undefined ? Boolean(data.reposted) : nextReposted;
    button.classList.toggle("reposted", isNow);
  } catch (err) {
    button.classList.toggle("reposted", wasReposted);
    if (countEl) countEl.innerText = prevCount;
    if (window.showToast) window.showToast(err.message || "Could not repost", "error");
  }
}

async function bookmarkPost(postId, button) {
  if (!button) return;
  const wasBookmarked = button.classList.contains("bookmarked");
  const nextBookmarked = !wasBookmarked;
  button.classList.toggle("bookmarked", nextBookmarked);
  if (window.showToast) {
    window.showToast(nextBookmarked ? "Saved" : "Removed from saved", "success", `bookmark-${postId}`);
  }

  try {
    const data = await window.apiFetch(`/bookmark/${postId}`, { method: "POST" });
    const isNow = data.bookmarked !== undefined ? Boolean(data.bookmarked) : nextBookmarked;
    button.classList.toggle("bookmarked", isNow);
  } catch (err) {
    button.classList.toggle("bookmarked", wasBookmarked);
    if (window.showToast) window.showToast(err.message || "Could not save post", "error");
  }
}

function handlePostCardClick(event, url) {
  if (!url) return;
  if (event.target.closest("a, button, input, textarea, .image-wrapper, .youtube-facade")) return;
  if (window.FortuneRouter) {
    window.FortuneRouter.navigate(event, url);
  } else {
    window.location.href = url;
  }
}

function activateVideoFacade(facade) {
  if (!facade || facade.dataset.activated === "1") return;
  const rawUrl = (facade.dataset.embedUrl || "").trim();
  if (!rawUrl || (!rawUrl.startsWith("https://") && !rawUrl.startsWith("http://"))) return;

  facade.dataset.activated = "1";
  const sep = rawUrl.includes("?") ? "&" : "?";
  const src = rawUrl.includes("autoplay=") ? rawUrl : `${rawUrl}${sep}autoplay=1`;

  const iframe = document.createElement("iframe");
  iframe.src = src;
  iframe.title = "Embedded video";
  iframe.setAttribute("allow", "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture");
  iframe.setAttribute("allowfullscreen", "");
  iframe.setAttribute("loading", "lazy");
  iframe.className = "youtube-embed-iframe";

  facade.innerHTML = "";
  facade.classList.add("is-playing");
  facade.appendChild(iframe);
}

async function blockPostSource(button) {
  if (!button) return;
  const pattern = (button.dataset.pattern || "").trim();
  const postId = Number(button.dataset.postId || 0);
  if (!pattern) return;

  const ok = window.showConfirm
    ? await window.showConfirm({
        title: "Block Source",
        message: `Block future posts from "${pattern}"?`,
        confirmText: "Block Source",
        danger: true,
      })
    : confirm(`Block future posts from "${pattern}"?`);
  if (!ok) return;

  button.disabled = true;
  try {
    await window.apiFetch("/api/sources/block", {
      method: "POST",
      body: JSON.stringify({ pattern, post_id: postId }),
    });
    const postCard = button.closest(".feed, .total-post") || document.getElementById(`post-${postId}`);
    if (postCard) {
      postCard.remove();
    }
    if (window.FortuneRouter) {
      window.FortuneRouter.invalidateCache("/feed");
      window.FortuneRouter.invalidateCache("/curators");
    }
    if (window.showToast) {
      window.showToast(`Blocked ${pattern}`, "success", "block-source");
    }
  } catch (err) {
    button.disabled = false;
    if (window.showToast) {
      window.showToast(err.message || "Could not block source", "error");
    }
  }
}

async function importStarterAndRunDrop(button, tab) {
  if (button) {
    button.disabled = true;
    button.dataset.origText = button.textContent;
    button.textContent = "Importing & Running Drop...";
  }
  try {
    await window.apiFetch("/api/curators/import-starter", {
      method: "POST",
      body: JSON.stringify({ run_drop: true }),
    });
    if (window.FortuneRouter) {
      window.FortuneRouter.invalidateCache("/feed");
      window.FortuneRouter.invalidateCache("/curators");
    }
    if (window.showToast) {
      window.showToast("Starter curators imported & first drop ready!", "success", "import-starter");
    }
    const targetUrl = `/feed?tab=${encodeURIComponent(tab || "signal")}`;
    if (window.FortuneRouter) {
      window.FortuneRouter.navigate(null, targetUrl, { force: true });
    } else {
      window.location.href = targetUrl;
    }
  } catch (err) {
    if (button) {
      button.disabled = false;
      button.textContent = button.dataset.origText || "Import Starter Curators & Run First Drop";
    }
    if (window.showToast) {
      window.showToast(err.message || "Failed to import starter curators", "error");
    }
  }
}

async function refreshFeedDrop(button, tab) {
  if (button) {
    button.disabled = true;
    button.dataset.origText = button.textContent;
    button.textContent = "Running Drop...";
  }
  try {
    const data = await window.apiFetch("/api/drops/refresh", {
      method: "POST",
      body: JSON.stringify({ mode: tab || "signal" }),
    });
    if (window.FortuneRouter) {
      window.FortuneRouter.invalidateCache("/feed");
    }
    const published = data && (data.published ?? data.published_count);
    const msg = published !== undefined ? `Drop complete: ${published} published` : "Drop refreshed";
    if (window.showToast) {
      window.showToast(msg, "success", "refresh-drop");
    }
    const targetUrl = `/feed?tab=${encodeURIComponent(tab || "signal")}`;
    if (window.FortuneRouter) {
      window.FortuneRouter.navigate(null, targetUrl, { force: true });
    } else {
      window.location.href = targetUrl;
    }
  } catch (err) {
    if (button) {
      button.disabled = false;
      button.textContent = button.dataset.origText || "↻ Refresh Drop";
    }
    if (window.showToast) {
      window.showToast(err.message || "Could not refresh drop", "error");
    }
  }
}

async function sharePost(postId, ownerId) {
  const url = `${window.location.origin}/post/${postId}/${ownerId}`;
  if (navigator.share) {
    try {
      await navigator.share({ title: "Fortune Post", url });
      return;
    } catch (_) {}
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(url);
      if (window.showToast) window.showToast("Link copied", "success");
      return;
    } catch (_) {}
  }
  if (window.showToast) window.showToast(url, "info");
  else alert(url);
}

async function confirmDeletePost(postId) {
  const ok = window.showConfirm
    ? await window.showConfirm({
        title: "Delete Post",
        message: "Are you sure you want to delete this post? This cannot be undone.",
        confirmText: "Delete",
        danger: true,
      })
    : confirm("Are you sure you want to delete this post?");
  if (!ok) return;

  const postElement = document.getElementById(`post-${postId}`);
  if (postElement) {
    postElement.style.transition = "opacity 0.18s ease, transform 0.18s ease";
    postElement.style.opacity = "0";
    postElement.style.transform = "scale(0.97)";
  }

  try {
    const data = await window.apiFetch(`/delete-post/${postId}`, { method: "POST" });
    if (data.success) {
      if (window.FortuneRouter) {
        window.FortuneRouter.invalidateCache("/feed");
        window.FortuneRouter.invalidateCache("/profile");
      }
      if (postElement) {
        setTimeout(() => postElement.remove(), 180);
      }
      if (window.showToast) window.showToast("Post deleted", "success", "delete-post");
    } else {
      if (postElement) {
        postElement.style.opacity = "";
        postElement.style.transform = "";
      }
      if (window.showToast) window.showToast(data.error || "Delete failed", "error");
    }
  } catch (err) {
    console.error(err);
    if (postElement) {
      postElement.style.opacity = "";
      postElement.style.transform = "";
    }
    if (window.showToast) window.showToast(err.message || "Delete failed", "error");
  }
}

function initPostImages() {
  document.querySelectorAll(".image-wrapper img").forEach((img) => {
    if (img.complete) {
      imageLoaded(img);
    }
  });
}

let feedObserver = null;
let feedLoadingMore = false;

async function loadMoreFeedPosts() {
  const wrap = document.getElementById("feedLoadMoreWrap");
  const btn = document.getElementById("feedLoadMoreBtn");
  const feedList = document.getElementById("feedList");
  if (!wrap || !feedList || feedLoadingMore) return;

  const offset = Number(wrap.dataset.nextOffset || 0);
  feedLoadingMore = true;
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Loading...";
  }

  try {
    const tab = encodeURIComponent(feedList.dataset.tab || "for_you");
    const tag = feedList.dataset.tag ? `&tag=${encodeURIComponent(feedList.dataset.tag)}` : "";
    const data = await window.apiFetch(`/feed/more?offset=${offset}&tab=${tab}${tag}`);
    if (data.html) {
      feedList.insertAdjacentHTML("beforeend", data.html);
      initPostImages();
    }
    if (data.has_more) {
      wrap.dataset.nextOffset = data.next_offset;
      if (btn) {
        btn.disabled = false;
        btn.textContent = "Load more posts";
      }
    } else {
      if (feedObserver) {
        feedObserver.disconnect();
        feedObserver = null;
      }
      wrap.remove();
    }
  } catch (err) {
    console.error("Failed to load more posts:", err);
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Load more posts";
    }
  } finally {
    feedLoadingMore = false;
  }
}

function initFeedPagination() {
  const wrap = document.getElementById("feedLoadMoreWrap");
  if (!wrap || typeof IntersectionObserver !== "function") return;

  if (feedObserver) feedObserver.disconnect();
  feedObserver = new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        loadMoreFeedPosts();
      }
    },
    { rootMargin: "250px" }
  );
  feedObserver.observe(wrap);
}

function cleanupFeedPagination() {
  if (feedObserver) {
    feedObserver.disconnect();
    feedObserver = null;
  }
  feedLoadingMore = false;
}

let sessionTimerInterval = null;
let sessionLastTickMs = null;

function getTodayStorageKey() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `fortune_session_seconds_${y}-${m}-${d}`;
}

function readTodaySessionSeconds() {
  try {
    return Math.max(0, parseInt(localStorage.getItem(getTodayStorageKey()) || "0", 10) || 0);
  } catch (_) {
    return 0;
  }
}

function writeTodaySessionSeconds(seconds) {
  try {
    localStorage.setItem(getTodayStorageKey(), String(Math.max(0, Math.floor(seconds))));
  } catch (_) {}
}

function formatSessionDuration(totalSeconds) {
  const mins = Math.floor(totalSeconds / 60);
  if (mins >= 60) {
    const hrs = Math.floor(mins / 60);
    const rem = mins % 60;
    return `${hrs}h ${rem}m today`;
  }
  return `${mins}m today`;
}

function renderSessionTimer() {
  const text = formatSessionDuration(readTodaySessionSeconds());
  document.querySelectorAll(".js-session-time-value").forEach((el) => {
    el.textContent = text;
  });
}

function tickSessionTimer() {
  if (document.hidden) {
    sessionLastTickMs = Date.now();
    return;
  }
  const now = Date.now();
  const deltaSec = sessionLastTickMs ? Math.min(60, Math.max(1, Math.round((now - sessionLastTickMs) / 1000))) : 30;
  sessionLastTickMs = now;
  const next = readTodaySessionSeconds() + deltaSec;
  writeTodaySessionSeconds(next);
  renderSessionTimer();
}

function initSessionTimer() {
  cleanupSessionTimer();
  sessionLastTickMs = Date.now();
  renderSessionTimer();
  sessionTimerInterval = setInterval(tickSessionTimer, 30000);
}

function cleanupSessionTimer() {
  if (sessionTimerInterval) {
    clearInterval(sessionTimerInterval);
    sessionTimerInterval = null;
  }
  sessionLastTickMs = null;
}

if (window.FortuneRouter) {
  window.FortuneRouter.registerPage("feed", {
    init() {
      initPostImages();
      initFeedPagination();
      initSessionTimer();
    },
    cleanup() {
      cleanupFeedPagination();
      cleanupSessionTimer();
    },
  });

  window.FortuneRouter.registerPage("view_post", {
    init() {
      initPostImages();
      const activePost = document.querySelector(".total-post.active");
      if (activePost) {
        activePost.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    },
  });
}

window.likePost = likePost;
window.imageLoaded = imageLoaded;
window.imageError = imageError;
window.doubleTapLike = doubleTapLike;
window.slideCarousel = slideCarousel;
window.goToSlide = goToSlide;
window.repostPost = repostPost;
window.bookmarkPost = bookmarkPost;
window.sharePost = sharePost;
window.confirmDeletePost = confirmDeletePost;
window.loadMoreFeedPosts = loadMoreFeedPosts;
window.handlePostCardClick = handlePostCardClick;
window.activateVideoFacade = activateVideoFacade;
window.blockPostSource = blockPostSource;
window.importStarterAndRunDrop = importStarterAndRunDrop;
window.refreshFeedDrop = refreshFeedDrop;
