/* Follow / unfollow toggle with 0ms optimistic UI */
async function toggleFollow(userId, btn) {
  const wasFollowing = btn ? btn.classList.contains("following") : false;
  const nextFollowing = !wasFollowing;
  const countEl = document.getElementById("followers-count");
  const prevCount = countEl ? parseInt(countEl.innerText, 10) || 0 : null;

  // 0ms optimistic UI update
  updateFollowUI(userId, nextFollowing);
  if (countEl && prevCount !== null) {
    countEl.innerText = nextFollowing ? prevCount + 1 : Math.max(0, prevCount - 1);
  }

  try {
    const data = await window.apiFetch(`/follow/${userId}`, { method: "POST" });
    if (data.error) {
      throw new Error(data.error);
    }
    if (countEl && data.followers !== undefined) {
      countEl.innerText = data.followers;
    }
    updateFollowUI(userId, Boolean(data.following));
    if (typeof window.refreshDiscoverySidebar === "function") {
      window.refreshDiscoverySidebar();
    }
  } catch (err) {
    // Rollback on failure
    updateFollowUI(userId, wasFollowing);
    if (countEl && prevCount !== null) {
      countEl.innerText = prevCount;
    }
    if (window.showToast) window.showToast(err.message || "Could not update follow state.", "error");
    else alert(err.message || "Could not update follow state.");
  }
}

function updateFollowUI(userId, following) {
  const buttons = document.querySelectorAll(`[data-user-id="${userId}"]`);
  buttons.forEach((btn) => {
    const textEl = btn.querySelector(".follow-text") || btn;
    const followsMe = btn.dataset.followsMe === "1";

    if (following) {
      btn.classList.add("following");
      btn.classList.remove("follow-back");
      textEl.innerText = "Following";
    } else {
      btn.classList.remove("following");
      if (followsMe) {
        btn.classList.add("follow-back");
        textEl.innerText = "Follow Back";
      } else {
        btn.classList.remove("follow-back");
        textEl.innerText = "Follow";
      }
    }
  });
}

window.toggleFollow = toggleFollow;
window.updateFollowUI = updateFollowUI;
