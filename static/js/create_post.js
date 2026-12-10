/* Create Post page controller integrated with FortuneRouter (multi-image, text-only, canvas filters) */
(function () {
  const MAX_IMAGES = 5;
  const FILTER_CSS = {
    original: "none",
    bw: "grayscale(100%) contrast(1.08)",
    warm: "sepia(0.28) saturate(1.25) brightness(1.04)",
    cool: "hue-rotate(185deg) saturate(0.95) brightness(1.02)",
    vivid: "saturate(1.48) contrast(1.12)",
    fade: "contrast(0.84) brightness(1.08) saturate(0.82)",
  };

  let selectedFiles = [];
  let previewUrls = [];
  let activeIndex = 0;
  let activeFilter = "original";

  function showLoader(title, text) {
    const loader = document.getElementById("postLoader");
    const titleEl = document.getElementById("postLoaderTitle");
    const textEl = document.getElementById("postLoaderText");
    if (titleEl) titleEl.textContent = title || "Creating Post";
    if (textEl) textEl.textContent = text || "Publishing your post...";
    if (loader) loader.classList.add("show");
  }

  function hideLoader() {
    const loader = document.getElementById("postLoader");
    if (loader) loader.classList.remove("show");
  }

  function resetState() {
    previewUrls.forEach((u) => URL.revokeObjectURL(u));
    selectedFiles = [];
    previewUrls = [];
    activeIndex = 0;
    activeFilter = "original";
  }

  function compressAndFilterImage(file, filterKey) {
    return new Promise((resolve) => {
      const img = new Image();
      const objUrl = URL.createObjectURL(file);
      img.src = objUrl;
      img.onload = () => {
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d");
        const maxWidth = 1080;
        let width = img.width;
        let height = img.height;

        if (width > maxWidth) {
          height = Math.round((height * maxWidth) / width);
          width = maxWidth;
        }

        canvas.width = width;
        canvas.height = height;
        if (ctx) {
          ctx.filter = FILTER_CSS[filterKey] || "none";
          ctx.drawImage(img, 0, 0, width, height);
        }

        canvas.toBlob(
          (blob) => {
            URL.revokeObjectURL(objUrl);
            if (!blob) {
              resolve(file);
              return;
            }
            const safeName = (file.name || "post.jpg").replace(/\.[^.]+$/, "") + ".jpg";
            resolve(new File([blob], safeName, { type: "image/jpeg" }));
          },
          "image/jpeg",
          0.8
        );
      };
      img.onerror = () => {
        URL.revokeObjectURL(objUrl);
        resolve(file);
      };
    });
  }

  function renderPreviews() {
    const uploadPlaceholder = document.getElementById("uploadPlaceholder");
    const previewWrap = document.getElementById("previewWrap");
    const previewImg = document.getElementById("postPreviewImg");
    const thumbStrip = document.getElementById("thumbStrip");
    const fitRow = document.getElementById("fitRow");
    const filterRow = document.getElementById("filterRow");

    if (!selectedFiles.length) {
      if (uploadPlaceholder) uploadPlaceholder.style.display = "flex";
      if (previewWrap) previewWrap.style.display = "none";
      if (thumbStrip) {
        thumbStrip.classList.remove("has-items");
        thumbStrip.innerHTML = "";
      }
      if (fitRow) fitRow.style.display = "none";
      if (filterRow) filterRow.classList.remove("visible");
      return;
    }

    if (activeIndex >= selectedFiles.length) activeIndex = selectedFiles.length - 1;
    if (uploadPlaceholder) uploadPlaceholder.style.display = "none";
    if (previewWrap) previewWrap.style.display = "block";
    if (fitRow) fitRow.style.display = "flex";
    if (filterRow) filterRow.classList.add("visible");

    if (previewImg) {
      previewImg.src = previewUrls[activeIndex];
      previewImg.style.filter = FILTER_CSS[activeFilter] || "none";
    }

    if (thumbStrip) {
      thumbStrip.classList.add("has-items");
      thumbStrip.innerHTML = previewUrls
        .map(
          (url, idx) => `
          <div class="thumb-item ${idx === activeIndex ? "active" : ""}" onclick="selectPreviewIndex(${idx})">
            <img src="${url}" style="filter:${FILTER_CSS[activeFilter] || "none"}" alt="Thumb ${idx + 1}">
            <button type="button" class="thumb-remove" onclick="removeSelectedImage(${idx}); event.stopPropagation();" aria-label="Remove image">✕</button>
          </div>`
        )
        .join("");
    }
  }

  function handleImageSelect(event) {
    const files = Array.from((event.target && event.target.files) || []);
    if (!files.length) return;

    const remaining = MAX_IMAGES - selectedFiles.length;
    if (remaining <= 0) {
      if (window.showToast) window.showToast(`Maximum ${MAX_IMAGES} images per post`, "warning");
      return;
    }

    const toAdd = files.slice(0, remaining);
    if (files.length > remaining && window.showToast) {
      window.showToast(`Only ${MAX_IMAGES} images allowed; extra files skipped`, "info");
    }

    toAdd.forEach((f) => {
      selectedFiles.push(f);
      previewUrls.push(URL.createObjectURL(f));
    });

    activeIndex = selectedFiles.length - toAdd.length;
    event.target.value = "";
    renderPreviews();
  }

  function selectPreviewIndex(idx) {
    activeIndex = idx;
    renderPreviews();
  }

  function removeSelectedImage(idx) {
    if (idx < 0 || idx >= selectedFiles.length) return;
    URL.revokeObjectURL(previewUrls[idx]);
    selectedFiles.splice(idx, 1);
    previewUrls.splice(idx, 1);
    if (activeIndex >= selectedFiles.length) {
      activeIndex = Math.max(0, selectedFiles.length - 1);
    }
    renderPreviews();
  }

  function setImageFilter(filterKey, btn) {
    activeFilter = FILTER_CSS[filterKey] ? filterKey : "original";
    document.querySelectorAll(".filter-chip").forEach((c) => c.classList.remove("active"));
    if (btn) btn.classList.add("active");
    renderPreviews();
  }

  function setFit(type, btn) {
    document.querySelectorAll(".fit-btn").forEach((b) => b.classList.remove("active"));
    if (btn) btn.classList.add("active");
    const fitInput = document.getElementById("fitType");
    if (fitInput) fitInput.value = type;

    const previewWrap = document.getElementById("previewWrap");
    const previewImg = document.getElementById("postPreviewImg");
    if (!previewWrap || !previewImg) return;

    if (type === "cover") {
      previewWrap.classList.remove("contain-mode");
      previewImg.style.objectFit = "cover";
      previewImg.style.height = "100%";
    } else {
      previewWrap.classList.add("contain-mode");
      previewImg.style.objectFit = "contain";
      previewImg.style.height = "auto";
    }
  }

  async function submitPost() {
    const caption = ((document.getElementById("caption") || {}).value || "").trim();
    if (!selectedFiles.length && !caption) {
      if (window.showToast) window.showToast("Add an image or write a caption first.", "warning");
      else alert("Add an image or write a caption first.");
      return;
    }

    const postBtn = document.querySelector(".create-post-page .post-btn");
    const prevBtnText = postBtn ? postBtn.textContent : "Post";
    if (postBtn) {
      postBtn.disabled = true;
      postBtn.textContent = selectedFiles.length ? "Uploading..." : "Posting...";
    }

    const formData = new FormData();
    formData.append("caption", caption);
    formData.append("fit_type", (document.getElementById("fitType") || {}).value || "cover");

    if (selectedFiles.length) {
      const processed = await Promise.all(selectedFiles.map((f) => compressAndFilterImage(f, activeFilter)));
      formData.append("image", processed[0]);
      processed.forEach((file) => formData.append("images", file));
    }

    try {
      const data = await window.apiFetch("/create-post", {
        method: "POST",
        body: formData,
      });

      if (data.success) {
        resetState();
        if (window.FortuneRouter) {
          window.FortuneRouter.invalidateCache("/feed");
          window.FortuneRouter.invalidateCache("/profile");
          window.FortuneRouter.invalidateCache("/growth");
        }
        if (window.showToast) window.showToast("Post published!", "success", "create-post");
        hideLoader();
        if (window.FortuneRouter) {
          window.FortuneRouter.navigate(null, "/feed", { force: true });
        } else {
          window.location.replace("/feed");
        }
      } else {
        hideLoader();
        if (postBtn) {
          postBtn.disabled = false;
          postBtn.textContent = prevBtnText;
        }
        if (window.showToast) window.showToast(data.message || "Upload failed.", "error");
        else alert(data.message || "Upload failed.");
      }
    } catch (err) {
      hideLoader();
      if (postBtn) {
        postBtn.disabled = false;
        postBtn.textContent = prevBtnText;
      }
      if (window.showToast) window.showToast(err.message || "Something went wrong.", "error");
      else alert(err.message || "Something went wrong.");
    }
  }

  async function goBackCreatePost() {
    const caption = ((document.getElementById("caption") || {}).value || "").trim();
    if (selectedFiles.length || caption) {
      const ok = window.showConfirm
        ? await window.showConfirm({
            title: "Discard Post",
            message: "Discard this post? Your changes will be lost.",
            confirmText: "Discard",
            danger: true,
          })
        : confirm("Discard this post? Your changes will be lost.");
      if (!ok) return;
    }
    resetState();
    const sameOriginRef =
      document.referrer && document.referrer.startsWith(window.location.origin);
    if (window.history.length > 1 && (sameOriginRef || window.FortuneRouter)) {
      window.history.back();
    } else if (window.FortuneRouter) {
      window.FortuneRouter.navigate(null, "/feed");
    } else {
      window.location.href = "/feed";
    }
  }

  if (window.FortuneRouter) {
    window.FortuneRouter.registerPage("create_post", {
      init() {
        resetState();
      },
      cleanup() {
        hideLoader();
        resetState();
      },
    });
  }

  window.handleImageSelect = handleImageSelect;
  window.selectPreviewIndex = selectPreviewIndex;
  window.removeSelectedImage = removeSelectedImage;
  window.setImageFilter = setImageFilter;
  window.setFit = setFit;
  window.submitPost = submitPost;
  window.goBackCreatePost = goBackCreatePost;
})();
