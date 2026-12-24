(() => {
  const root = document.querySelector("[data-try-on]");
  if (!root) return;

  const get = name => root.querySelector(`[data-try-on-${name}]`);
  const fileInput = get("photo");
  const colourInput = get("colour");
  const canvas = get("canvas");
  const context = canvas.getContext("2d");
  if (!context || !window.Worker) {
    get("unavailable").hidden = false;
    return;
  }

  const stage = get("stage");
  const loader = get("loader");
  const status = get("status");
  const autoStatus = get("auto-status");
  const originalButton = get("original");
  const downloadButton = get("download");
  const guides = [...root.querySelectorAll("[data-try-on-guide]")];
  const modes = [...root.querySelectorAll("[data-try-on-mode]")];
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  const round = value => Math.round(value * 1000) / 10;
  const maxSide = 1600;
  const reasons = {
    person: "Nobody standing was found in this photo. Choose one that shows you from your shoulders to your legs, or choose Manual fit.",
    waist: "Your waist is outside this photo. Choose one that shows your waist and legs, or choose Manual fit.",
    unclear: "The legs are hard to make out in this photo. Choose one that shows your waist and legs clearly, or choose Manual fit.",
    standing: "Automatic fit needs a standing pose. Choose another photo, or choose Manual fit to place the lungi.",
  };
  const unavailable = "Automatic fit is unavailable. Choose Manual fit to place the lungi.";

  let photo;                  // {canvas, id}
  let photoRequest = 0;
  let fitMode = modes.find(input => input.checked).value;
  let automaticFit;           // {pending, guides, message}
  let manualPoints = [];
  let manualMoved = false;
  let fabric;                 // {key, pixels, width, height, colour}
  let fabricRequest = 0;
  let preview;                // the finished picture: {canvas, final}
  let showOriginal = false;
  let openingPhoto = false;
  let loadingFabric = false;
  let savingPreview = false;
  let painting = false;
  let paintAgain = false;
  let paintFailed = false;
  let dragging = false;
  let settle = 0;
  let frame = 0;

  // ---------------------------------------------------------------- the worker

  let worker;                 // {thread, photo, fabrics}
  let requests = 0;
  const waiting = new Map();

  function stopWorker(problem) {
    worker?.thread.terminate();
    worker = undefined;
    for (const {reject, timer} of waiting.values()) {
      clearTimeout(timer);
      reject(problem);
    }
    waiting.clear();
  }

  function getWorker() {
    if (worker) return worker;
    const thread = new Worker(root.dataset.poseWorker, {name: "lungi-try-on"});
    thread.addEventListener("message", ({data}) => {
      const request = waiting.get(data.id);
      if (!request) return;
      waiting.delete(data.id);
      clearTimeout(request.timer);
      if (data.failed) request.reject(new Error(data.failed));
      else request.resolve(data);
    });
    thread.addEventListener("error", () => { if (worker?.thread === thread) stopWorker(new Error("The preview stopped.")); });
    worker = {thread, photo: 0, fabrics: new Set()};
    return worker;
  }

  function ask(action, request = {}, transfer = [], seconds = 30) {
    const {thread} = getWorker();
    const id = ++requests;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => stopWorker(new Error("The preview took too long.")), seconds * 1000);
      waiting.set(id, {resolve, reject, timer});
      thread.postMessage({...request, id, action}, transfer);
    });
  }

  /** Gives the worker the current photo and fabric if it does not have them yet. */
  function supply() {
    const target = getWorker();
    const sent = [];
    if (target.photo !== photo.id) {
      const {width, height} = photo.canvas;
      const {data} = photo.canvas.getContext("2d").getImageData(0, 0, width, height);
      sent.push(ask("photo", {data: data.buffer, width, height}, [data.buffer]));
      target.photo = photo.id;
    }
    if (fabric && !target.fabrics.has(fabric.key)) {
      sent.push(ask("fabric", fabric));
      target.fabrics.add(fabric.key);
      if (target.fabrics.size > 7) target.fabrics.delete(target.fabrics.values().next().value);
    }
    return Promise.all(sent);
  }

  // ---------------------------------------------------------------- state on the page

  function tell(message, error = false) {
    status.textContent = message;
    status.toggleAttribute("data-error", error);
  }

  function currentFit() {
    return fitMode === "manual" ? manualPoints : automaticFit?.guides;
  }

  function updateLoading() {
    const finding = fitMode === "automatic" && Boolean(automaticFit?.pending);
    const unfinished = Boolean(photo && currentFit() && fabric && !preview?.final && !paintFailed);
    const busy = openingPhoto || loadingFabric || finding || (unfinished && !dragging && !settle);
    stage.setAttribute("aria-busy", String(busy));
    loader.hidden = !busy;
    downloadButton.disabled = !photo || !preview?.final || busy || savingPreview;
  }

  function updateFit() {
    const manual = fitMode === "manual";
    get("fit").hidden = !photo || !manual;
    get("guides").hidden = !manual || showOriginal;
    get("fit-actions").hidden = !photo || !currentFit();
    get("reset").hidden = !manual;
    const message = automaticFit?.message || "";
    autoStatus.hidden = manual || !message;
    if (autoStatus.textContent !== message) autoStatus.textContent = message;
    updateLoading();
    draw();
  }

  function draw() {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (!photo) return;
      const {width, height} = canvas;
      const picture = !showOriginal && currentFit() && preview ? preview.canvas : photo.canvas;
      context.clearRect(0, 0, width, height);
      context.drawImage(picture, 0, 0, width, height);
      if (fitMode !== "manual") return;
      manualPoints.forEach((point, index) => {
        guides[index].style.left = `${round(point.x)}%`;
        guides[index].style.top = `${round(point.y)}%`;
      });
    });
  }

  /** Asks for a new picture. While one is on its way, only the latest change is painted next. */
  async function repaint() {
    if (!photo || !fabric || !currentFit()) return;
    if (painting) {
      paintAgain = true;
      return;
    }
    painting = true;
    paintAgain = false;
    paintFailed = false;
    const quick = dragging;
    const id = photo.id;
    const request = {mode: fitMode, guides: currentFit(), quick, fabric: fabric.key};
    updateLoading();
    try {
      await supply();
      // A worker that had to restart has not read this photo yet.
      if (request.mode === "automatic" && worker.read !== id) {
        await ask("fit", {}, [], 90);
        if (worker) worker.read = id;
      }
      const {data, width, height} = await ask("paint", request);
      if (photo?.id === id && !(paintAgain && request.mode !== fitMode)) {
        const picture = document.createElement("canvas");
        picture.width = width;
        picture.height = height;
        picture.getContext("2d").putImageData(new ImageData(new Uint8ClampedArray(data), width, height), 0, 0);
        preview = {canvas: picture, final: !quick && !paintAgain};
      }
    } catch {
      if (photo?.id === id) {
        paintFailed = true;
        tell("The preview could not be drawn. Try again, or choose another photo.", true);
      }
    }
    painting = false;
    // Only a picture that can be seen is ready.
    if (photo?.id === id && request.mode === "automatic" && automaticFit?.guides) automaticFit.message = paintFailed ? "" : "Automatic fit ready.";
    updateFit();
    if (paintAgain) repaint();
  }

  /** The current picture no longer matches the choices, but stays on screen until the next one is ready. */
  function change() {
    if (preview) preview.final = false;
    updateFit();
    repaint();
  }

  // ---------------------------------------------------------------- automatic fit

  async function fitAutomatically() {
    if (!photo || fitMode !== "automatic" || automaticFit) return;
    const {id} = photo;
    const fit = {pending: true, message: "Finding your waist and legs…"};
    automaticFit = fit;
    updateFit();
    let result;
    try {
      await supply();
      result = await ask("fit", {}, [], 90);
      if (worker) worker.read = id;
    } catch {
      result = null;
    }
    if (automaticFit !== fit) return;
    fit.pending = false;
    fit.guides = result?.guides;
    fit.message = result ? (result.guides ? "Putting the lungi on your photo…" : reasons[result.reason]) : unavailable;
    if (fit.guides && !manualMoved) manualPoints = fit.guides.map(point => ({...point}));
    change();
  }

  // ---------------------------------------------------------------- photo and fabric

  function getImage(url, sameOrigin = false) {
    const image = new Image();
    if (sameOrigin) image.crossOrigin = "anonymous";
    image.src = url;
    return image.decode().then(() => image);
  }

  function toCanvas(image, scale = 1) {
    const copy = document.createElement("canvas");
    copy.width = Math.max(1, Math.round(image.naturalWidth * scale));
    copy.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const pen = copy.getContext("2d", {willReadFrequently: true});
    pen.imageSmoothingQuality = "high";
    // The lungi can be wider than a person cut out of their photo, so transparent areas become white.
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, copy.width, copy.height);
    pen.drawImage(image, 0, 0, copy.width, copy.height);
    return copy;
  }

  function defaultFit() {
    if (automaticFit?.guides) return automaticFit.guides.map(point => ({...point}));
    const waist = clamp(.085 * photo.canvas.height / photo.canvas.width, .08, .24);
    const hem = waist * 1.2;
    return [
      {x: .5 - waist, y: .49}, {x: .5 + waist, y: .49},
      {x: .5 - hem, y: .89}, {x: .5 + hem, y: .89},
    ];
  }

  function compare(original) {
    showOriginal = original;
    originalButton.setAttribute("aria-pressed", String(original));
    updateFit();
  }

  function revealPhoto(visible) {
    get("reference").hidden = visible;
    get("image").hidden = !visible;
    get("output").hidden = !visible;
    get("photo-label").textContent = visible ? "Choose another photo" : "Choose a photo";
  }

  async function loadFabric() {
    const request = ++fabricRequest;
    const option = colourInput.selectedOptions[0];
    const swatch = option.dataset.swatch;
    const next = {key: option.value, colour: /^#[0-9a-f]{6}$/i.test(swatch) ? swatch : "#2a3630"};
    loadingFabric = Boolean(option.dataset.texture);
    updateLoading();
    if (loadingFabric) {
      tell("Loading fabric…");
      try {
        const url = new URL(option.dataset.texture, window.location.href);
        if (url.origin === window.location.origin) {
          const {width, height, data} = readPixels(toCanvas(await getImage(url.href, true)));
          Object.assign(next, {width, height, pixels: data.buffer});
        }
      } catch {
        // Preserve the selected colour if the fabric image is unavailable.
      }
      if (request !== fabricRequest) return;
      tell(next.pixels ? "" : "Showing the colour swatch because the fabric image is unavailable.");
      if (!next.pixels) next.key += "-colour";
    } else {
      tell("This colour has a swatch preview.");
    }
    loadingFabric = false;
    fabric = next;
    change();
  }

  function readPixels(source) {
    return source.getContext("2d").getImageData(0, 0, source.width, source.height);
  }

  async function openPhoto(file) {
    const request = ++photoRequest;
    openingPhoto = false;
    const maxFileSize = 20 * 1024 * 1024;
    const supported = /^image\/(jpeg|png|webp)$/i.test(file.type)
      || (!file.type && /\.(jpe?g|png|webp)$/i.test(file.name));
    if (!supported || file.size > maxFileSize) {
      updateLoading();
      tell("Choose a JPG, PNG or WebP photo up to 20 MB.", true);
      return;
    }
    openingPhoto = true;
    updateLoading();
    tell("Opening your photo…");
    const url = URL.createObjectURL(file);
    try {
      const image = await getImage(url);
      if (request !== photoRequest) return;
      const {naturalWidth, naturalHeight} = image;
      if (naturalWidth * naturalHeight > 50_000_000) {
        tell("Choose a photo under 50 megapixels.", true);
        return;
      }
      photo = {id: request, canvas: toCanvas(image, Math.min(1, maxSide / Math.max(naturalWidth, naturalHeight)))};
      preview = undefined;
      automaticFit = undefined;
      manualMoved = false;
      canvas.width = photo.canvas.width;
      canvas.height = photo.canvas.height;
      manualPoints = defaultFit();
      revealPhoto(true);
      compare(false);
      loadFabric();
      fitAutomatically();
    } catch {
      if (request === photoRequest) tell("This photo could not be opened. Choose another image and try again.", true);
    } finally {
      URL.revokeObjectURL(url);
      if (request === photoRequest) {
        openingPhoto = false;
        updateLoading();
      }
    }
  }

  // ---------------------------------------------------------------- manual fit

  function moveGuide(index, x, y) {
    const partner = manualPoints[index ^ 1];
    const waist = index < 2;
    const left = index % 2 === 0;
    const minY = waist ? .025 : Math.max(manualPoints[0].y, manualPoints[1].y) + .07;
    const maxY = waist ? Math.min(manualPoints[2].y, manualPoints[3].y) - .07 : .975;
    manualPoints[index] = {
      x: left ? clamp(x, .02, partner.x - .045) : clamp(x, partner.x + .045, .98),
      y: clamp(y, Math.max(minY, partner.y - .16), Math.min(maxY, partner.y + .16)),
    };
    manualMoved = true;
    change();
  }

  /** Paint quickly while a guide moves, then once more in full quality. */
  function finishMoving() {
    clearTimeout(settle);
    settle = setTimeout(() => {
      settle = 0;
      dragging = false;
      change();
    }, 220);
  }

  guides.forEach((guide, index) => {
    let drag;
    guide.addEventListener("pointerdown", event => {
      if (!event.isPrimary || event.button !== 0 || !photo) return;
      const {width, height} = canvas.getBoundingClientRect();
      drag = {point: manualPoints[index], x: event.clientX, y: event.clientY, width, height};
      guide.setPointerCapture(event.pointerId);
    });
    guide.addEventListener("pointermove", event => {
      if (!drag || !guide.hasPointerCapture(event.pointerId)) return;
      clearTimeout(settle);
      settle = 0;
      dragging = true;
      moveGuide(index, drag.point.x + (event.clientX - drag.x) / drag.width,
        drag.point.y + (event.clientY - drag.y) / drag.height);
    });
    guide.addEventListener("lostpointercapture", () => {
      drag = null;
      if (dragging) finishMoving();
    });
    guide.addEventListener("keydown", event => {
      const directions = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
      const direction = directions[event.key];
      if (!direction || !photo) return;
      event.preventDefault();
      const step = event.shiftKey ? .035 : .008;
      dragging = true;
      moveGuide(index, manualPoints[index].x + step * direction[0], manualPoints[index].y + step * direction[1]);
      finishMoving();
    });
  });

  // ---------------------------------------------------------------- controls

  fileInput.addEventListener("change", () => {
    const file = fileInput.files[0];
    fileInput.value = "";
    if (file) openPhoto(file);
  });
  modes.forEach(input => input.addEventListener("change", () => {
    if (!input.checked) return;
    fitMode = input.value;
    preview = undefined;
    compare(false);
    fitAutomatically();
    change();
  }));
  colourInput.addEventListener("change", () => { if (photo) loadFabric(); });
  originalButton.addEventListener("click", () => compare(!showOriginal));
  get("reset").addEventListener("click", () => {
    manualMoved = false;
    manualPoints = defaultFit();
    compare(false);
    change();
  });
  get("remove").addEventListener("click", () => {
    photoRequest++;
    fabricRequest++;
    photo = preview = automaticFit = undefined;
    openingPhoto = false;
    loadingFabric = false;
    canvas.width = canvas.height = 1;
    // Stopping the worker also clears its copy of the photo.
    stopWorker(new Error("The photo was removed."));
    tell("Photo removed.");
    revealPhoto(false);
    updateFit();
    fileInput.focus({preventScroll: true});
  });
  downloadButton.addEventListener("click", () => {
    if (!photo || downloadButton.disabled) return;
    const request = photoRequest;
    const sku = colourInput.value;
    savingPreview = true;
    updateLoading();
    preview.canvas.toBlob(blob => {
      savingPreview = false;
      updateLoading();
      if (request !== photoRequest) return;
      if (!blob) {
        tell("The preview could not be saved. Try again.", true);
        return;
      }
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `drape-try-on-${sku}.png`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    });
  });
  updateFit();
  get("interface").hidden = false;
})();
