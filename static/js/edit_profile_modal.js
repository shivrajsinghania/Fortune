/* Edit Profile modal integrated with centralized FortuneRouter */
(function () {
  const appState = {
    modalOpen: false,
    compressedProfileImage: null,
  };

  function getEls() {
    const modal = document.getElementById("editModal");
    return {
      modal,
      modalContent: modal ? modal.querySelector(".modal-content") : null,
      modalBody: modal ? modal.querySelector(".modal-body") : null,
      uploadLoader: document.getElementById("uploadLoader"),
      form: document.getElementById("editForm"),
    };
  }

  function renderModal() {
    const { modal, modalContent } = getEls();
    if (!modal) return;
    if (appState.modalOpen) {
      modal.style.display = "flex";
      document.body.classList.add("modal-open");
      if (modalContent) modalContent.style.transform = "translateY(0)";
    } else {
      modal.style.display = "none";
      document.body.classList.remove("modal-open");
    }
  }

  function hideEditModalDOM() {
    appState.modalOpen = false;
    appState.compressedProfileImage = null;
    renderModal();
  }

  if (window.FortuneRouter) {
    window.FortuneRouter.registerModal("editModal", hideEditModalDOM);
  }

  function showLoader() {
    const { uploadLoader } = getEls();
    if (uploadLoader) uploadLoader.classList.add("show");
  }

  function hideLoader() {
    const { uploadLoader } = getEls();
    if (uploadLoader) uploadLoader.classList.remove("show");
  }

  function updatePreviewShape(shape) {
    const previewImg = document.getElementById("previewImg");
    if (previewImg) previewImg.className = shape || "circle";
  }

  function syncFormFromProfile() {
    const { form } = getEls();
    const root = document.getElementById("profilePageRoot");
    if (!form) return;

    if (root) {
      form.name.value = root.dataset.name || "";
      form.bio.value = root.dataset.bio || "";
      form.links.value = root.dataset.links || "";
      form.shape.value = root.dataset.shape || "circle";
      form.fit_type.value = root.dataset.fitType || "cover";

      const previewImg = document.getElementById("previewImg");
      if (previewImg) {
        previewImg.src = root.dataset.profilePic || "/static/default.png";
        previewImg.className = form.shape.value;
      }
    }
    const fileInput = form.querySelector('input[type="file"]');
    if (fileInput) fileInput.value = "";
    appState.compressedProfileImage = null;
  }

  function openEditModal() {
    if (appState.modalOpen) return;
    syncFormFromProfile();
    appState.modalOpen = true;
    if (window.FortuneRouter) {
      window.FortuneRouter.openModal("editModal");
    }
    renderModal();
  }

  function closeEditModal() {
    if (!appState.modalOpen) return;
    appState.compressedProfileImage = null;
    if (window.FortuneRouter) {
      window.FortuneRouter.closeModal("editModal");
    } else {
      hideEditModalDOM();
    }
  }

  function compressImage(file) {
    return new Promise((resolve) => {
      const img = new Image();
      const objUrl = URL.createObjectURL(file);
      img.src = objUrl;
      img.onload = () => {
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d");
        const maxWidth = 600;
        let width = img.width;
        let height = img.height;

        if (width > maxWidth) {
          height = Math.round((height * maxWidth) / width);
          width = maxWidth;
        }

        canvas.width = width;
        canvas.height = height;
        ctx.drawImage(img, 0, 0, width, height);

        canvas.toBlob(
          (blob) => {
            URL.revokeObjectURL(objUrl);
            if (!blob) {
              resolve(file);
              return;
            }
            const safeName = (file.name || "avatar.jpg").replace(/\.[^.]+$/, "") + ".jpg";
            resolve(new File([blob], safeName, { type: "image/jpeg" }));
          },
          "image/jpeg",
          0.75
        );
      };
      img.onerror = () => {
        URL.revokeObjectURL(objUrl);
        resolve(file);
      };
    });
  }

  function preloadImage(src) {
    return new Promise((resolve) => {
      if (!src) {
        resolve();
        return;
      }
      const img = new Image();
      img.src = src;
      img.onload = () => resolve();
      img.onerror = () => resolve();
    });
  }

  function updateProfileUI(data) {
    const root = document.getElementById("profilePageRoot");
    if (root) {
      root.dataset.name = data.name || "";
      root.dataset.bio = data.bio || "";
      root.dataset.links = data.links || "";
      root.dataset.shape = data.shape || "circle";
      root.dataset.fitType = data.fit_type || "cover";
      root.dataset.profilePic = data.profile_pic || "/static/default.png";
    }

    if (data.profile_pic) {
      window.currentProfilePic = data.profile_pic;
      const navAvatar = document.getElementById("navbarAvatar");
      if (navAvatar) navAvatar.src = data.profile_pic;
      const sideAvatar = document.getElementById("sidebarAvatar");
      if (sideAvatar) sideAvatar.src = data.profile_pic;
    }

    const nameEl = document.querySelector("#profilePageRoot .name");
    const bioEl = document.querySelector("#profilePageRoot .bio");
    const img = document.querySelector("#profilePageRoot .profile-card img");

    // If the user previously had "No profile yet!", reload /profile partial to show full profile layout
    if (!nameEl && window.FortuneRouter) {
      window.FortuneRouter.loadRoute("/profile", { force: true, skipTransition: true });
      return;
    }

    if (nameEl) nameEl.textContent = data.name || "";
    if (bioEl) bioEl.textContent = data.bio || "";
    if (img) {
      img.src = data.profile_pic || "/static/default.png";
      img.className = data.shape || "circle";
      img.style.objectFit = data.fit_type || "cover";
    }

    const previewImg = document.getElementById("previewImg");
    if (previewImg) previewImg.className = data.shape || "circle";

    let linkEl = document.querySelector("#profilePageRoot .website");
    if (data.links && data.links.trim() !== "") {
      if (!linkEl) {
        linkEl = document.createElement("a");
        linkEl.className = "website";
        linkEl.target = "_blank";
        const mid = document.querySelector("#profilePageRoot .profile-mid");
        if (mid && mid.parentElement) {
          mid.parentElement.insertBefore(linkEl, mid);
        }
      }
      const cleanLink = data.links.trim();
      linkEl.href = cleanLink.startsWith("http") ? cleanLink : `https://${cleanLink}`;
      linkEl.textContent = `↗ ${cleanLink}`;
      linkEl.style.display = "inline-block";
    } else if (linkEl) {
      linkEl.remove();
    }
  }

  async function previewImage(event) {
    const file = event.target.files && event.target.files[0];
    if (!file) return;

    appState.compressedProfileImage = await compressImage(file);
    const img = document.getElementById("previewImg");
    if (img) {
      img.src = URL.createObjectURL(appState.compressedProfileImage);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const { form, modalContent, modalBody } = getEls();

    if (form) {
      form.addEventListener("submit", async function (e) {
        e.preventDefault();
        showLoader();
        const titleEl = document.getElementById("loaderTitle");
        const subEl = document.getElementById("loaderSub");
        if (titleEl) titleEl.textContent = "Updating Profile";
        if (subEl) subEl.textContent = "Please wait a moment…";

        try {
          const formData = new FormData();
          formData.append("name", this.name.value);
          formData.append("bio", this.bio.value);
          formData.append("links", this.links.value);
          formData.append("shape", this.shape.value);
          formData.append("fit_type", this.fit_type.value);

          if (appState.compressedProfileImage) {
            formData.append("profile_pic", appState.compressedProfileImage);
          }

          const data = await window.apiFetch("/profile/update", {
            method: "POST",
            body: formData,
          });

          await preloadImage(data.profile_pic);
          if (window.FortuneRouter) {
            window.FortuneRouter.invalidateCache("/profile");
            window.FortuneRouter.invalidateCache("/feed");
          }
          hideLoader();
          closeEditModal();
          updateProfileUI(data);
          if (window.showToast) window.showToast("Profile updated!", "success");
        } catch (error) {
          hideLoader();
          if (window.showToast) window.showToast(error.message || "Upload failed!", "error");
          else alert(error.message || "Upload failed!");
        }
      });
    }

    if (modalContent && modalBody) {
      let startY = 0;
      let currentY = 0;
      let isDragging = false;

      modalContent.addEventListener("touchstart", (e) => {
        if (modalBody.scrollTop > 0) return;
        startY = e.touches[0].clientY;
        currentY = startY;
        isDragging = true;
      }, { passive: true });

      modalContent.addEventListener("touchmove", (e) => {
        if (!isDragging) return;
        currentY = e.touches[0].clientY;
        const diff = currentY - startY;
        if (diff > 0) {
          modalContent.style.transform = `translateY(${diff * 0.9}px)`;
        }
      }, { passive: true });

      modalContent.addEventListener("touchend", () => {
        if (!isDragging) return;
        isDragging = false;
        const diff = currentY - startY;
        if (diff > 120) {
          closeEditModal();
        } else {
          modalContent.style.transform = "translateY(0)";
        }
      });
    }
  });

  window.openEditModal = openEditModal;
  window.closeEditModal = closeEditModal;
  window.updatePreviewShape = updatePreviewShape;
  window.previewImage = previewImage;
})();
