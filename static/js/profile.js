/* Profile page controller (dropdown, logout overlay, share) */
(function () {
  function onDocumentClick(e) {
    const wrap = document.getElementById("navExploreWrap");
    if (wrap && !wrap.contains(e.target)) {
      wrap.classList.remove("open");
    }
  }

  function toggleSheet() {
    const wrap = document.getElementById("navExploreWrap");
    if (wrap) wrap.classList.toggle("open");
  }

  function closeSheet() {
    const wrap = document.getElementById("navExploreWrap");
    if (wrap) wrap.classList.remove("open");
  }

  async function confirmLogout() {
    closeSheet();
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

  async function shareProfile(username) {
    const url = `${window.location.origin}/user/${username}`;
    if (navigator.share) {
      try {
        await navigator.share({ title: `@${username} on Fortune`, url });
        return;
      } catch (_) {}
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(url);
        if (window.showToast) window.showToast("Profile link copied to clipboard!", "success");
        else alert("Profile link copied to clipboard!");
        return;
      } catch (_) {}
    }
    if (window.showToast) window.showToast(url, "info");
    else alert(url);
  }

  if (window.FortuneRouter) {
    window.FortuneRouter.registerPage("profile", {
      init() {
        document.addEventListener("click", onDocumentClick);
        const params = new URLSearchParams(window.location.search);
        if (params.get("edit") === "1" && typeof window.openEditModal === "function") {
          setTimeout(() => window.openEditModal(), 60);
        }
      },
      cleanup() {
        document.removeEventListener("click", onDocumentClick);
        closeSheet();
      },
    });
  }

  window.toggleSheet = toggleSheet;
  window.closeSheet = closeSheet;
  window.confirmLogout = confirmLogout;
  window.shareProfile = shareProfile;
})();
