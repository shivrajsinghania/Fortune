/* Vanilla JS SPA Router with SWR Cache, Instant Skeletons, Prefetching, AbortController & Centralized History */
(function () {
  const PRIMARY_TABS = new Set(["/feed", "/network", "/create-post", "/growth", "/profile"]);
  const SWR_TABS = new Set(["/feed", "/growth", "/network", "/profile"]);

  const scrollPositions = {};
  const pageRegistry = {};
  const modalRegistry = {};
  const openModals = new Set();
  const swrCache = new Map();
  const prefetchInFlight = new Set();

  let currentPath = window.location.pathname + window.location.search;
  let activePageName = null;
  let activeRequestId = 0;
  let activeController = null;

  const SKELETON_HTML = `
    <div class="spa-skeleton-shell" aria-busy="true">
      <div class="spa-skeleton-card">
        <div class="spa-skeleton-row">
          <div class="spa-skel-avatar spa-skel-shimmer"></div>
          <div style="flex:1; display:flex; flex-direction:column; gap:8px;">
            <div class="spa-skel-line spa-skel-shimmer" style="width:45%;"></div>
            <div class="spa-skel-line spa-skel-shimmer" style="width:28%;"></div>
          </div>
        </div>
        <div class="spa-skel-media spa-skel-shimmer"></div>
      </div>
      <div class="spa-skeleton-card">
        <div class="spa-skeleton-row">
          <div class="spa-skel-avatar spa-skel-shimmer"></div>
          <div style="flex:1; display:flex; flex-direction:column; gap:8px;">
            <div class="spa-skel-line spa-skel-shimmer" style="width:38%;"></div>
          </div>
        </div>
        <div class="spa-skel-media spa-skel-shimmer" style="height:160px;"></div>
      </div>
    </div>
  `;

  function getProgressBar() {
    return document.getElementById("spaProgress");
  }

  function startProgress() {
    const bar = getProgressBar();
    if (!bar) return;
    bar.classList.remove("done");
    bar.style.width = "";
    bar.classList.add("active");
  }

  function finishProgress() {
    const bar = getProgressBar();
    if (!bar) return;
    bar.classList.remove("active");
    bar.classList.add("done");
    setTimeout(() => {
      bar.classList.remove("done");
      bar.style.width = "0%";
    }, 220);
  }

  function registerPage(name, handlers) {
    pageRegistry[name] = handlers || {};
  }

  function registerModal(modalId, closeFn) {
    modalRegistry[modalId] = closeFn;
  }

  function openModal(modalId) {
    if (openModals.has(modalId)) return false;
    openModals.add(modalId);
    history.pushState({ spaUrl: currentPath, modalId }, "", currentPath);
    return true;
  }

  function closeModal(modalId) {
    if (!openModals.has(modalId)) return;
    if (history.state && history.state.modalId === modalId) {
      history.back();
    } else {
      openModals.delete(modalId);
      const fn = modalRegistry[modalId];
      if (fn) fn(true);
    }
  }

  function closeAllModalsSilently() {
    const hadModal = openModals.size > 0;
    Array.from(openModals).forEach((modalId) => {
      openModals.delete(modalId);
      const fn = modalRegistry[modalId];
      if (fn) fn(true);
    });
    return hadModal;
  }

  function invalidateCache(path) {
    if (path) {
      swrCache.delete(path);
      const prefix = path + "?";
      for (const key of Array.from(swrCache.keys())) {
        if (key === path || key.startsWith(prefix)) {
          swrCache.delete(key);
        }
      }
    } else {
      swrCache.clear();
    }
  }

  function parseMetaFromFragment(fragmentOrRoot) {
    const metaEl = fragmentOrRoot.querySelector("#spa-meta");
    if (!metaEl) return null;
    return {
      page: metaEl.dataset.page || "",
      title: metaEl.dataset.title || "Fortune",
      navbar: metaEl.dataset.navbar || "1",
      bottomNav: metaEl.dataset.bottomNav || "1",
      userId: metaEl.dataset.userId || "",
      profilePic: metaEl.dataset.profilePic || "",
    };
  }

  function updateNavState(meta) {
    const navbar = document.getElementById("appNavbar");
    const bottomNav = document.getElementById("appBottomNav");
    const showNavbar = meta.navbar !== "0";
    const showBottomNav = meta.bottomNav !== "0";

    if (navbar) navbar.classList.toggle("is-hidden", !showNavbar);
    if (bottomNav) bottomNav.classList.toggle("is-hidden", !showBottomNav);
    document.body.classList.toggle("has-bottom-nav", showBottomNav);

    if (meta.profilePic) {
      window.currentProfilePic = meta.profilePic;
      const navAvatar = document.getElementById("navbarAvatar");
      if (navAvatar) navAvatar.src = meta.profilePic;
      const sideAvatar = document.getElementById("sidebarAvatar");
      if (sideAvatar) sideAvatar.src = meta.profilePic;
    }

    if (meta.userId) {
      window.currentUserId = Number(meta.userId);
    }

    const page = meta.page || "";
    [bottomNav, document.getElementById("desktopSidebar")].forEach((container) => {
      if (!container) return;
      container.querySelectorAll("a[data-nav-tab]").forEach((link) => {
        link.classList.toggle("active", link.dataset.navTab === page);
      });
    });
  }

  function updateNavHintForSkeleton(targetPath) {
    const pathname = new URL(targetPath, window.location.origin).pathname;
    const bottomNav = document.getElementById("appBottomNav");
    const desktopSidebar = document.getElementById("desktopSidebar");

    const tabMap = {
      "/feed": "feed",
      "/growth": "growth",
      "/create-post": "create_post",
      "/network": "network",
      "/notifications": "notifications",
      "/profile": "profile",
    };
    const tabName = tabMap[pathname] || "";
    [bottomNav, desktopSidebar].forEach((container) => {
      if (!container) return;
      container.querySelectorAll("a[data-nav-tab]").forEach((link) => {
        link.classList.toggle("active", link.dataset.navTab === tabName);
      });
    });

    const hideShell = pathname === "/create-post" || pathname.startsWith("/chat/");
    const navbar = document.getElementById("appNavbar");
    if (navbar) navbar.classList.toggle("is-hidden", hideShell);
    if (bottomNav) bottomNav.classList.toggle("is-hidden", hideShell);
    document.body.classList.toggle("has-bottom-nav", !hideShell);
  }

  function runCleanup() {
    if (activePageName && pageRegistry[activePageName] && pageRegistry[activePageName].cleanup) {
      try {
        pageRegistry[activePageName].cleanup();
      } catch (err) {
        console.error("Page cleanup error:", err);
      }
    }
  }

  function runInit(pageName) {
    activePageName = pageName || null;
    if (activePageName && pageRegistry[activePageName] && pageRegistry[activePageName].init) {
      try {
        pageRegistry[activePageName].init();
      } catch (err) {
        console.error("Page init error:", err);
      }
    }
  }

  async function renderFragmentHtml(targetPath, html, opts = {}) {
    const tpl = document.createElement("template");
    tpl.innerHTML = html.trim();
    const meta = parseMetaFromFragment(tpl.content);
    if (!meta) return false;

    const appContent = document.getElementById("app-content");
    const applySwap = () => {
      runCleanup();
      appContent.replaceChildren(tpl.content);
      document.title = meta.title;
      currentPath = targetPath;
      updateNavState(meta);
      runInit(meta.page);
    };

    applySwap();
    return meta;
  }

  function restoreScrollFor(targetPath) {
    const targetPathname = new URL(targetPath, window.location.origin).pathname;
    if (targetPathname === "/feed" && scrollPositions["/feed"] !== undefined) {
      window.scrollTo(0, scrollPositions["/feed"]);
    } else {
      window.scrollTo(0, 0);
    }
  }

  async function fetchPartial(targetPath, signal) {
    const response = await fetch(targetPath, {
      headers: { "X-Partial": "true" },
      credentials: "same-origin",
      signal,
    });

    if (response.status === 401) {
      window.location.href = "/login-page";
      return null;
    }

    if (response.redirected) {
      const redirectedUrl = new URL(response.url, window.location.origin);
      if (["/login-page", "/signup", "/"].includes(redirectedUrl.pathname)) {
        window.location.href = redirectedUrl.pathname;
        return null;
      }
      const newPath = redirectedUrl.pathname + redirectedUrl.search;
      history.replaceState({ spaUrl: newPath }, "", newPath);
      targetPath = newPath;
    }

    const html = await response.text();
    return { targetPath, html };
  }

  async function prefetchRoute(targetPath) {
    if (!targetPath || targetPath.startsWith("#")) return;
    const urlObj = new URL(targetPath, window.location.origin);
    if (urlObj.origin !== window.location.origin) return;
    if (["/logout", "/login", "/submit"].includes(urlObj.pathname)) return;
    const key = urlObj.pathname + urlObj.search;
    if (swrCache.has(key) || prefetchInFlight.has(key)) return;

    prefetchInFlight.add(key);
    try {
      const res = await fetch(key, {
        headers: { "X-Partial": "true" },
        credentials: "same-origin",
      });
      if (!res.ok || res.redirected) return;
      const html = await res.text();
      if (html.includes('id="spa-meta"')) {
        if (swrCache.size >= 40) {
          const oldestKey = swrCache.keys().next().value;
          if (oldestKey) swrCache.delete(oldestKey);
        }
        swrCache.set(key, { html, ts: Date.now() });
      }
    } catch (_) {
      // Ignore silent prefetch errors
    } finally {
      prefetchInFlight.delete(key);
    }
  }

  function scheduleIdlePrefetch() {
    const run = () => {
      ["/feed", "/feed?tab=following", "/growth", "/network", "/profile", "/profile?tab=saved", "/notifications", "/create-post"].forEach((tabPath) => {
        if (tabPath !== currentPath) prefetchRoute(tabPath);
      });
      const content = document.getElementById("app-content");
      if (content) {
        const links = Array.from(content.querySelectorAll("a[href^='/post/'], a[href^='/user/']"));
        const seen = new Set();
        for (const link of links) {
          const href = link.getAttribute("href");
          if (href && !seen.has(href)) {
            seen.add(href);
            prefetchRoute(href);
            if (seen.size >= 4) break;
          }
        }
      }
    };
    if (typeof window.requestIdleCallback === "function") {
      window.requestIdleCallback(run, { timeout: 1200 });
    } else {
      setTimeout(run, 400);
    }
  }

  async function loadRoute(targetPath, opts = {}) {
    if (activeController) {
      activeController.abort();
    }
    const controller = new AbortController();
    activeController = controller;
    const requestId = ++activeRequestId;

    const cached = !opts.force ? swrCache.get(targetPath) : null;

    if (cached) {
      // Instant 0ms render from SWR cache, then revalidate silently in background
      await renderFragmentHtml(targetPath, cached.html, { skipTransition: true });
      restoreScrollFor(targetPath);

      try {
        const fresh = await fetchPartial(targetPath, controller.signal);
        if (!fresh || requestId !== activeRequestId) return;
        swrCache.set(fresh.targetPath, { html: fresh.html, ts: Date.now() });
      } catch (err) {
        if (err.name !== "AbortError") {
          console.error("SWR revalidation failed:", err);
        }
      }
      return;
    }

    // Uncached route: delay skeleton by 600ms so normal responses never flash a loader
    startProgress();
    const appContent = document.getElementById("app-content");
    let skeletonShown = false;
    const skeletonTimer = setTimeout(() => {
      if (requestId !== activeRequestId || !appContent) return;
      skeletonShown = true;
      runCleanup();
      activePageName = null;
      appContent.innerHTML = SKELETON_HTML;
      updateNavHintForSkeleton(targetPath);
      window.scrollTo(0, 0);
    }, 600);

    try {
      const result = await fetchPartial(targetPath, controller.signal);
      clearTimeout(skeletonTimer);
      if (!result || requestId !== activeRequestId) return;

      if (swrCache.size >= 40) {
        const oldestKey = swrCache.keys().next().value;
        if (oldestKey) swrCache.delete(oldestKey);
      }
      swrCache.set(result.targetPath, { html: result.html, ts: Date.now() });

      const ok = await renderFragmentHtml(result.targetPath, result.html, {
        ...opts,
        skipTransition: opts.skipTransition || skeletonShown,
      });
      if (!ok) {
        window.location.href = result.targetPath;
        return;
      }
      restoreScrollFor(result.targetPath);
    } catch (err) {
      clearTimeout(skeletonTimer);
      if (err.name === "AbortError") return;
      console.error("Navigation failed:", err);
      window.location.href = targetPath;
    } finally {
      clearTimeout(skeletonTimer);
      if (requestId === activeRequestId) {
        finishProgress();
      }
    }
  }

  function navigate(event, url, opts = {}) {
    if (event && typeof event.preventDefault === "function") {
      event.preventDefault();
    }
    if (!url || url === "#") return;

    const urlObj = new URL(url, window.location.origin);
    if (urlObj.origin !== window.location.origin) {
      window.location.href = urlObj.href;
      return;
    }

    const targetPath = urlObj.pathname + urlObj.search;
    if (targetPath === currentPath && !opts.force) {
      if (urlObj.pathname === "/feed") {
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
      return;
    }

    const hadModal = closeAllModalsSilently();
    const curPathname = new URL(currentPath, window.location.origin).pathname;
    if (curPathname === "/feed") {
      scrollPositions["/feed"] = window.scrollY;
    }

    const isTargetPrimary = PRIMARY_TABS.has(urlObj.pathname);
    if (isTargetPrimary) {
      if (curPathname === "/feed" && urlObj.pathname !== "/feed" && !hadModal) {
        history.pushState({ spaUrl: targetPath }, "", targetPath);
      } else {
        history.replaceState({ spaUrl: targetPath }, "", targetPath);
      }
    } else if (hadModal) {
      history.replaceState({ spaUrl: targetPath }, "", targetPath);
    } else {
      history.pushState({ spaUrl: targetPath }, "", targetPath);
    }

    loadRoute(targetPath, opts);
  }

  window.addEventListener("popstate", (e) => {
    const activeModalId = e.state && e.state.modalId ? e.state.modalId : null;

    Array.from(openModals).forEach((modalId) => {
      if (modalId !== activeModalId) {
        openModals.delete(modalId);
        const fn = modalRegistry[modalId];
        if (fn) fn(true);
      }
    });

    const targetPath = window.location.pathname + window.location.search;
    if (targetPath !== currentPath) {
      closeAllModalsSilently();
      loadRoute(targetPath, { fromPopstate: true, skipTransition: true });
    }
  });

  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[href]");
    if (!link) return;
    if (e.defaultPrevented) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    if (link.hasAttribute("data-no-spa") || link.hasAttribute("download")) return;
    if (link.target && link.target !== "_self") return;

    const rawHref = link.getAttribute("href");
    if (!rawHref || rawHref.startsWith("#") || rawHref.startsWith("javascript:")) return;

    const urlObj = new URL(rawHref, window.location.origin);
    if (urlObj.origin !== window.location.origin) return;
    if (["/logout", "/login", "/submit"].includes(urlObj.pathname)) return;

    navigate(e, urlObj.pathname + urlObj.search);
  });

  function bindNavPrefetch() {
    [document.getElementById("appBottomNav"), document.getElementById("desktopSidebar")].forEach((nav) => {
      if (!nav) return;
      nav.querySelectorAll("a[href]").forEach((link) => {
        const href = link.getAttribute("href");
        if (!href) return;
        link.addEventListener("pointerenter", () => prefetchRoute(href), { passive: true });
        link.addEventListener("touchstart", () => prefetchRoute(href), { passive: true });
      });
    });
  }

  /* ── GLOBAL ESCAPE KEY FOR MODALS & DROPDOWNS ───────────── */
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const searchDropdown = document.getElementById("globalSearchResults");
    if (searchDropdown && searchDropdown.classList.contains("open")) {
      searchDropdown.classList.remove("open");
    }
    if (openModals.size > 0) {
      const modalsArr = Array.from(openModals);
      const topModal = modalsArr[modalsArr.length - 1];
      closeModal(topModal);
    }
  });

  /* ── GLOBAL DISCOVERY & SEARCH SIDEBAR ──────────────────── */
  let searchTimer = null;

  async function refreshDiscoverySidebar() {
    const buildersEl = document.getElementById("suggestedBuildersList");
    const tagsEl = document.getElementById("trendingHashtagsList");
    if (!buildersEl && !tagsEl) return;

    try {
      const data = await window.apiFetch("/api/discovery");
      const esc = window.escapeHtml;

      const builders = data.suggested || data.builders || data.users || [];
      if (buildersEl) {
        if (!builders.length) {
          buildersEl.innerHTML = `<p class="search-empty">No suggestions yet.</p>`;
        } else {
          buildersEl.innerHTML = builders
            .slice(0, 5)
            .map((u) => {
              const id = Array.isArray(u) ? u[0] : u.id;
              const username = Array.isArray(u) ? u[1] : u.username;
              const name = Array.isArray(u) ? u[2] || username : u.name || username;
              const pic = (Array.isArray(u) ? u[3] : u.profile_pic) || "/static/default.png";
              const isFollowing = Boolean(Array.isArray(u) ? u[4] : u.is_following);
              const followsMe = Boolean(Array.isArray(u) ? u[5] : u.follows_me);
              const btnClass = `discovery-follow-btn ${isFollowing ? "following" : followsMe ? "follow-back" : ""}`;
              const btnText = isFollowing
                ? '<span class="bolt">⚡</span> Following'
                : followsMe
                  ? "Follow Back"
                  : "Follow";
              return `
                <div class="discovery-builder-row">
                  <a href="/user/${esc(username)}" class="discovery-builder-left">
                    <img src="${esc(pic)}" loading="lazy" alt="${esc(username)}">
                    <div class="discovery-builder-info">
                      <div class="discovery-builder-name">${esc(name)}</div>
                      <div class="discovery-builder-handle">@${esc(username)}</div>
                    </div>
                  </a>
                  <button type="button"
                          class="${btnClass}"
                          data-user-id="${id}"
                          data-follows-me="${followsMe ? 1 : 0}"
                          onclick="toggleFollow(${id}, this)">${btnText}</button>
                </div>`;
            })
            .join("");
        }
      }

      const tags = data.hashtags || data.trending_hashtags || data.tags || [];
      if (tagsEl) {
        if (!tags.length) {
          tagsEl.innerHTML = `<span class="search-empty">No trending tags yet.</span>`;
        } else {
          tagsEl.innerHTML = tags
            .slice(0, 10)
            .map((t) => {
              const tag = typeof t === "string" ? t : Array.isArray(t) ? t[0] : t.tag || t.name;
              const count = typeof t === "string" ? "" : Array.isArray(t) ? t[1] : t.count;
              const cleanTag = String(tag || "").replace(/^#/, "");
              return `
                <a href="/feed?tag=${encodeURIComponent(cleanTag)}" class="hashtag-pill">
                  <span>#${esc(cleanTag)}</span>
                  ${count !== undefined && count !== "" ? `<span class="hashtag-count">${esc(count)}</span>` : ""}
                </a>`;
            })
            .join("");
        }
      }
    } catch (_) {
      if (buildersEl && buildersEl.textContent.includes("Loading")) {
        buildersEl.innerHTML = `<p class="search-empty">Discover builders in Network.</p>`;
      }
      if (tagsEl && tagsEl.textContent.includes("Loading")) {
        tagsEl.innerHTML = `<span class="search-empty">Use #hashtags in posts!</span>`;
      }
    }
  }

  function initGlobalSearch() {
    const input = document.getElementById("globalSearchInput");
    const dropdown = document.getElementById("globalSearchResults");
    if (!input || !dropdown) return;

    input.addEventListener("input", () => {
      const q = input.value.trim();
      clearTimeout(searchTimer);
      if (!q) {
        dropdown.classList.remove("open");
        dropdown.innerHTML = "";
        return;
      }
      searchTimer = setTimeout(async () => {
        try {
          const data = await window.apiFetch(`/api/search?q=${encodeURIComponent(q)}`);
          const esc = window.escapeHtml;
          const users = Array.isArray(data) ? data : data.users || [];
          const posts = Array.isArray(data) ? [] : data.posts || [];
          const tags = Array.isArray(data) ? [] : data.hashtags || [];

          let html = "";
          if (users.length) {
            html += `<div class="search-result-section">Builders</div>`;
            html += users
              .slice(0, 5)
              .map((u) => {
                const uname = u.username || u[1] || "";
                const name = u.name || uname;
                const pic = u.profile_pic || "/static/default.png";
                return `
                  <a href="/user/${esc(uname)}" class="search-result-item">
                    <img src="${esc(pic)}" alt="${esc(uname)}">
                    <span><strong>${esc(name)}</strong> <small style="color:var(--text-muted)">@${esc(uname)}</small></span>
                  </a>`;
              })
              .join("");
          }

          if (tags.length) {
            html += `<div class="search-result-section">Hashtags</div>`;
            html += tags
              .slice(0, 4)
              .map((t) => {
                const tag = typeof t === "string" ? t : t.tag || t.name || "";
                const clean = String(tag).replace(/^#/, "");
                return `<a href="/feed?tag=${encodeURIComponent(clean)}" class="search-result-item">#${esc(clean)}</a>`;
              })
              .join("");
          }

          if (posts.length) {
            html += `<div class="search-result-section">Posts</div>`;
            html += posts
              .slice(0, 4)
              .map((p) => {
                const pid = p.id || p[0];
                const uid = p.user_id || p[1];
                const cap = (p.caption || p[2] || "View post").slice(0, 55);
                return `<a href="/post/${pid}/${uid}" class="search-result-item">${esc(cap)}</a>`;
              })
              .join("");
          }

          dropdown.innerHTML = html || `<div class="search-empty">No results for "${esc(q)}"</div>`;
          dropdown.classList.add("open");
        } catch (_) {
          dropdown.innerHTML = `<div class="search-empty">Search unavailable</div>`;
          dropdown.classList.add("open");
        }
      }, 220);
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest(".discovery-search-wrap")) {
        dropdown.classList.remove("open");
      }
    });
  }

  async function confirmLogout() {
    const ok = window.showConfirm
      ? await window.showConfirm({
          title: "Logout",
          message: "Are you sure you want to logout of Fortune?",
          confirmText: "Logout",
          danger: true,
        })
      : confirm("Are you sure you want to logout?");
    if (!ok) return;
    const overlay = document.getElementById("logoutOverlay");
    if (overlay) overlay.classList.add("visible");
    const form = document.getElementById("logoutForm");
    if (form) form.submit();
  }

  function syncThemeButtons(pref) {
    document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.themeChoice === pref);
    });
  }

  function setAppTheme(pref) {
    const valid = ["dark", "light", "system"].includes(pref) ? pref : "dark";
    localStorage.setItem("fortune_theme", valid);
    const resolved =
      valid === "system"
        ? window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches
          ? "light"
          : "dark"
        : valid;
    document.documentElement.dataset.theme = resolved;
    document.documentElement.dataset.themePref = valid;
    syncThemeButtons(valid);
    if (window.showToast) {
      window.showToast(`Theme set to ${valid}`, "success");
    }
  }

  function openSettingsModal() {
    const modal = document.getElementById("settingsModal");
    if (!modal) return;
    syncThemeButtons(localStorage.getItem("fortune_theme") || "dark");
    modal.classList.add("open");
    document.body.classList.add("modal-open");
    openModal("settingsModal");
  }

  function closeSettingsModal(silent = false) {
    const modal = document.getElementById("settingsModal");
    if (modal) modal.classList.remove("open");
    document.body.classList.remove("modal-open");
    if (!silent) {
      closeModal("settingsModal");
    }
  }

  registerModal("settingsModal", () => closeSettingsModal(true));

  function bootstrapInitialPage() {
    const appContent = document.getElementById("app-content");
    const meta = appContent ? parseMetaFromFragment(appContent) : null;
    if (!meta) return;

    history.replaceState({ spaUrl: currentPath }, "", currentPath);
    updateNavState(meta);

    if (appContent) {
      swrCache.set(currentPath, { html: appContent.innerHTML, ts: Date.now() });
    }

    document.addEventListener("pointerenter", (e) => {
      const link = e.target && e.target.closest ? e.target.closest("a[href]") : null;
      if (link) prefetchRoute(link.getAttribute("href"));
    }, { capture: true, passive: true });

    document.addEventListener("touchstart", (e) => {
      const link = e.target && e.target.closest ? e.target.closest("a[href]") : null;
      if (link) prefetchRoute(link.getAttribute("href"));
    }, { capture: true, passive: true });

    runInit(meta.page);
    bindNavPrefetch();
    scheduleIdlePrefetch();
    initGlobalSearch();
    refreshDiscoverySidebar();
  }

  window.FortuneRouter = {
    navigate,
    loadRoute,
    registerPage,
    registerModal,
    openModal,
    closeModal,
    invalidateCache,
    prefetchRoute,
    refreshDiscoverySidebar,
    getCurrentPath: () => currentPath,
    getOpenModals: () => Array.from(openModals),
  };
  window.navigate = navigate;
  window.refreshDiscoverySidebar = refreshDiscoverySidebar;
  window.confirmLogout = confirmLogout;
  window.openSettingsModal = openSettingsModal;
  window.closeSettingsModal = closeSettingsModal;
  window.setAppTheme = setAppTheme;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrapInitialPage);
  } else {
    bootstrapInitialPage();
  }
})();
