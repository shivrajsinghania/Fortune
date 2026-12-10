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
  if (event.target.closest("a, button, input, textarea, .image-wrapper")) return;
  if (window.FortuneRouter) {
    window.FortuneRouter.navigate(event, url);
  } else {
    window.location.href = url;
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

if (window.FortuneRouter) {
  window.FortuneRouter.registerPage("feed", {
    init() {
      initPostImages();
      initFeedPagination();
    },
    cleanup() {
      cleanupFeedPagination();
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
