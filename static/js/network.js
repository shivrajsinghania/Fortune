/* Network page controller (live user filter) */
(function () {
  function onSearchInput(e) {
    const query = (e.target.value || "").trim().toLowerCase();
    document.querySelectorAll(".network-page .chat-card").forEach((card) => {
      const username = (card.dataset.username || "").toLowerCase();
      card.style.display = username.includes(query) ? "flex" : "none";
    });
  }

  if (window.FortuneRouter) {
    window.FortuneRouter.registerPage("network", {
      init() {
        const input = document.getElementById("networkSearchInput");
        if (input) {
          input.addEventListener("input", onSearchInput);
        }
      },
      cleanup() {
        const input = document.getElementById("networkSearchInput");
        if (input) {
          input.removeEventListener("input", onSearchInput);
        }
      },
    });
  }
})();
