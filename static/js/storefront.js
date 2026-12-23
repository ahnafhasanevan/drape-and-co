// The admin cookie stays on /admin/. Its login page opens the dashboard
// directly for signed-in staff, even if this optional label update fails.
const adminLink = document.querySelector("[data-admin-status]");
if (adminLink) {
  const updateAdminLink = async () => {
    if (document.hidden) return;
    try {
      const response = await fetch(adminLink.dataset.adminStatus);
      if (!response.ok) return;
      const { signed_in } = await response.json();
      adminLink.textContent = signed_in ? "Admin dashboard" : "Admin sign in";
    } catch {
      // Keep the working link if the status request fails.
    }
  };
  window.addEventListener("pageshow", updateAdminLink);
  document.addEventListener("visibilitychange", updateAdminLink);
}

const collectionMenu = document.querySelector("[data-collection-menu]");

if (collectionMenu) {
  const trigger = collectionMenu.querySelector("summary");
  const links = collectionMenu.querySelector(".collection-menu-links");
  let mouseInside = false;

  collectionMenu.addEventListener("pointerenter", event => {
    if (event.pointerType !== "mouse" || event.buttons) return;
    mouseInside = true;
    collectionMenu.open = true;
  });
  collectionMenu.addEventListener("pointerleave", event => {
    if (event.pointerType !== "mouse") return;
    mouseInside = false;
    if (!links.contains(document.activeElement)) collectionMenu.open = false;
  });
  trigger.addEventListener("click", event => {
    if (mouseInside && event.detail > 0 && event.pointerType !== "touch") {
      event.preventDefault();
      collectionMenu.open = true;
    }
  });
  document.addEventListener("pointerdown", event => {
    if (!collectionMenu.contains(event.target)) collectionMenu.open = false;
  });
  collectionMenu.addEventListener("focusout", event => {
    if (event.relatedTarget && !collectionMenu.contains(event.relatedTarget)) collectionMenu.open = false;
  });
  collectionMenu.addEventListener("keydown", event => {
    if (event.key === "Escape" && collectionMenu.open) {
      collectionMenu.open = false;
      trigger.focus();
    }
  });
}

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

function plainClick(event) {
  return !event.defaultPrevented && event.button === 0
    && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

function setImageLoading(container, indicator, loading) {
  if (!indicator) return;
  container.setAttribute("aria-busy", String(loading));
  indicator.hidden = !loading;
}

for (const welcome of document.querySelectorAll("[data-welcome]")) {
  const slides = [...welcome.querySelectorAll("[data-welcome-slide]")];
  if (slides.length < 2) continue;
  const controls = welcome.querySelector("[data-slide-controls]");
  const playButton = welcome.querySelector("[data-slide-play]");
  const status = welcome.querySelector("[data-slide-status]");
  const loader = welcome.querySelector("[data-slide-loader]");
  const sceneButtons = [...welcome.querySelectorAll("[data-slide-index]")];
  let current = 0;
  let requested = 0;
  let requestNumber = 0;
  let paused = false;
  let hovered = false;
  let timer;

  function schedule() {
    clearTimeout(timer);
    if (current === requested && !paused && !reducedMotion.matches && !hovered
        && !welcome.contains(document.activeElement) && !document.hidden) {
      timer = setTimeout(() => advance(1), 7500);
    }
  }

  async function show(index, announce) {
    requested = index;
    const request = ++requestNumber;
    clearTimeout(timer);
    if (index === current) {
      setImageLoading(welcome, loader, false);
      schedule();
      return;
    }

    const slide = slides[index];
    const photo = slide.querySelector("img");
    photo.loading = "eager";
    if (!photo.complete) setImageLoading(welcome, loader, true);
    try {
      await photo.decode();
    } catch {
      if (request !== requestNumber) return;
      requested = current;
      setImageLoading(welcome, loader, false);
      if (announce) status.textContent = "This scene could not load. Choose another scene or try again.";
      schedule();
      return;
    }
    if (request !== requestNumber) return;

    setImageLoading(welcome, loader, false);
    slides[current].hidden = true;
    current = index;
    slide.hidden = false;
    sceneButtons.forEach((button, buttonIndex) => {
      if (buttonIndex === current) button.setAttribute("aria-current", "true");
      else button.removeAttribute("aria-current");
    });
    if (announce) status.textContent = slide.dataset.slideTitle || slide.querySelector("h2").innerText.replace(/\s+/g, " ");
    schedule();
  }

  function advance(direction, announce = false) {
    show((requested + direction + slides.length) % slides.length, announce);
  }

  function updatePlayback() {
    playButton.hidden = reducedMotion.matches;
    if (playButton.getAttribute("role") === "switch") {
      playButton.setAttribute("aria-checked", String(!paused));
    } else {
      playButton.textContent = paused ? "Play" : "Pause";
      playButton.setAttribute("aria-label", paused ? "Play welcome slides" : "Pause welcome slides");
    }
    schedule();
  }

  controls.hidden = false;
  welcome.querySelector("[data-slide-previous]")?.addEventListener("click", () => advance(-1, true));
  welcome.querySelector("[data-slide-next]")?.addEventListener("click", () => advance(1, true));
  sceneButtons.forEach((button, index) => button.addEventListener("click", () => show(index, true)));
  playButton.addEventListener("click", () => {
    paused = !paused;
    updatePlayback();
  });
  welcome.addEventListener("pointerenter", event => {
    hovered = event.pointerType !== "touch";
    schedule();
  });
  welcome.addEventListener("pointerleave", () => {
    hovered = false;
    schedule();
  });
  welcome.addEventListener("focusin", schedule);
  welcome.addEventListener("focusout", () => queueMicrotask(schedule));
  document.addEventListener("visibilitychange", schedule);
  reducedMotion.addEventListener("change", updatePlayback);
  updatePlayback();
}

const gallery = document.querySelector("[data-product-gallery]");
if (gallery) {
  const stage = gallery.querySelector("[data-gallery-stage]");
  const image = gallery.querySelector("[data-gallery-image]");
  const loader = gallery.querySelector("[data-gallery-loader]");
  const status = gallery.querySelector("[data-gallery-status]");
  const choices = [...gallery.querySelectorAll("[data-gallery-choice]")];
  const arrows = [...gallery.querySelectorAll("[data-gallery-direction]")];
  let selected = choices.findIndex(choice => choice.hasAttribute("aria-current"));
  let requested = selected;
  let requestNumber = 0;

  function adjacentPhoto(index, direction) {
    return (index + Number(direction) + choices.length) % choices.length;
  }

  async function showPhoto(index) {
    requested = index;
    const request = ++requestNumber;
    status.textContent = "";
    if (index === selected) {
      setImageLoading(stage, loader, false);
      return;
    }

    const choice = choices[index];
    setImageLoading(stage, loader, true);
    const next = new Image();
    next.src = choice.querySelector("img").src;
    try {
      await next.decode();
    } catch {
      if (request !== requestNumber) return;
      requested = selected;
      setImageLoading(stage, loader, false);
      status.textContent = "This photo could not load. Try again.";
      return;
    }
    if (request !== requestNumber) return;

    image.src = next.src;
    image.alt = choice.dataset.photoAlt;
    choices[selected].removeAttribute("aria-current");
    selected = index;
    choice.setAttribute("aria-current", "true");
    for (const arrow of arrows) {
      arrow.href = choices[adjacentPhoto(selected, arrow.dataset.galleryDirection)].href;
    }
    window.history.replaceState(window.history.state, "", choice.href);
    setImageLoading(stage, loader, false);
    if (!reducedMotion.matches) {
      image.animate([{ opacity: 0.48 }, { opacity: 1 }], { duration: 220, easing: "ease-out" });
    }
  }

  gallery.addEventListener("click", event => {
    const control = event.target.closest("[data-gallery-choice], [data-gallery-direction]");
    if (!control || !plainClick(event)) return;
    event.preventDefault();
    const direction = control.dataset.galleryDirection;
    showPhoto(direction ? adjacentPhoto(requested, direction) : choices.indexOf(control));
  });

  gallery.addEventListener("keydown", event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    showPhoto(adjacentPhoto(requested, event.key === "ArrowLeft" ? -1 : 1));
  });
}

const routeProgress = document.querySelector(".route-progress");
if (routeProgress) {
  let showProgress;
  let hideProgress;

  function resetProgress() {
    clearTimeout(showProgress);
    clearTimeout(hideProgress);
    routeProgress.hidden = true;
  }

  document.addEventListener("click", event => {
    const link = event.target.closest("a[href]");
    if (!link || !plainClick(event) || link.hasAttribute("download") || (link.target && link.target !== "_self")) return;
    const target = new URL(link.href);
    if (target.origin !== window.location.origin
        || (target.pathname === window.location.pathname && target.search === window.location.search)) return;

    resetProgress();
    showProgress = setTimeout(() => {
      routeProgress.hidden = false;
      hideProgress = setTimeout(resetProgress, 10000);
    }, 180);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") resetProgress();
  });
  window.addEventListener("pagehide", resetProgress);
  window.addEventListener("pageshow", resetProgress);
}

for (const notice of document.querySelectorAll("[data-seconds-left]")) {
  // The server sends the time left, so a wrong clock on the customer's device does not matter.
  const deadline = performance.now() + Number(notice.dataset.secondsLeft) * 1000;
  const output = notice.querySelector("[data-time-left]");
  const update = () => {
    const seconds = Math.ceil((deadline - performance.now()) / 1000);
    if (seconds <= 0) {
      window.location.reload();
      return;
    }
    output.textContent = seconds > 60 ? `${Math.ceil(seconds / 60)} min left` : `${seconds} sec left`;
    setTimeout(update, 1000);
  };
  update();
}
