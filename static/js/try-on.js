(() => {
  const root = document.querySelector("[data-try-on]");
  if (!root) return;

  const get = name => root.querySelector(`[data-try-on-${name}]`);
  const fileInput = get("photo");
  const colourInput = get("colour");
  const canvas = get("canvas");
  const context = canvas.getContext("2d");
  if (!context) {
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
  const mix = (a, b, fraction) => a + (b - a) * fraction;
  const round = value => Math.round(value * 1000) / 10;
  const columns = 12;
  const rows = 5;
  let photo;
  let texture;
  let manualPoints = [];
  let fitMode = modes.find(input => input.checked).value;
  let automaticFit;
  let poseWorker;
  let poseTimeout;
  let fitRequest = 0;
  let swatch;
  let showOriginal = false;
  let frame = 0;
  let photoRequest = 0;
  let fabricRequest = 0;
  let openingPhoto = false;
  let loadingFabric = false;
  let savingPreview = false;

  function tell(message, error = false) {
    status.textContent = message;
    status.toggleAttribute("data-error", error);
  }

  function updateLoading() {
    const busy = openingPhoto || loadingFabric || (fitMode === "automatic" && Boolean(automaticFit?.pending));
    stage.setAttribute("aria-busy", String(busy));
    loader.hidden = !busy;
    downloadButton.disabled = !photo || !currentFit() || busy || savingPreview;
  }

  function currentFit() {
    return fitMode === "manual" ? manualPoints : automaticFit?.points;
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
    render();
  }

  function stopPoseWorker() {
    poseWorker?.terminate();
    poseWorker = undefined;
  }

  function clearAutomaticFit() {
    clearTimeout(poseTimeout);
    if (automaticFit?.pending) stopPoseWorker();
    automaticFit = undefined;
  }

  function finishAutomaticFit({id, points, unavailable}) {
    if (!automaticFit?.pending || id !== automaticFit.id) return;
    clearTimeout(poseTimeout);
    let message = "Use a full-length photo of one person standing, or choose Manual fit to place the lungi.";
    if (points) message = "Automatic fit ready.";
    if (unavailable) {
      message = "Automatic fit is unavailable. Choose Manual fit to place the lungi.";
      stopPoseWorker();
    }
    automaticFit = {points, message};
    updateFit();
  }

  function getPoseWorker() {
    if (poseWorker) return poseWorker;
    const worker = new Worker(root.dataset.poseWorker, {name: "lungi-pose"});
    worker.addEventListener("message", event => finishAutomaticFit(event.data));
    worker.addEventListener("error", () => {
      if (poseWorker !== worker) return;
      finishAutomaticFit({id: automaticFit?.id, unavailable: true});
    });
    poseWorker = worker;
    return worker;
  }

  async function fitAutomatically() {
    if (!photo || fitMode !== "automatic" || automaticFit) return;
    const id = ++fitRequest;
    automaticFit = {id, pending: true, message: "Finding the waist and hem…"};
    updateFit();
    const scale = Math.min(1, 960 / Math.max(photo.width, photo.height));
    let bitmap;
    try {
      bitmap = await createImageBitmap(photo, {
        resizeWidth: Math.max(1, Math.round(photo.width * scale)),
        resizeHeight: Math.max(1, Math.round(photo.height * scale)),
      });
      if (automaticFit?.id !== id) {
        bitmap.close();
        return;
      }
      const worker = getPoseWorker();
      poseTimeout = setTimeout(() => finishAutomaticFit({id, unavailable: true}), 45000);
      worker.postMessage({id, bitmap}, [bitmap]);
    } catch {
      bitmap?.close();
      finishAutomaticFit({id, unavailable: true});
    }
  }

  function getImage(url, sameOrigin = false) {
    const image = new Image();
    if (sameOrigin) image.crossOrigin = "anonymous";
    image.src = url;
    return image.decode().then(() => image);
  }

  function defaultFit() {
    const waist = clamp(.085 * photo.height / photo.width, .08, .24);
    const hem = waist * 1.2;
    return [
      {x: .5 - waist, y: .49}, {x: .5 + waist, y: .49},
      {x: .5 - hem, y: .89}, {x: .5 + hem, y: .89},
    ];
  }

  function fabricMesh(points, width, height) {
    return Array.from({length: rows + 1}, (_, row) => {
      const v = row / rows;
      const leftX = mix(points[0].x, points[2].x, v);
      const rightX = mix(points[1].x, points[3].x, v);
      const leftY = mix(points[0].y, points[2].y, v);
      const rightY = mix(points[1].y, points[3].y, v);
      const span = (rightX - leftX) * width;
      return Array.from({length: columns + 1}, (_, column) => {
        const u = column / columns;
        const folded = u + .02 * Math.sin(4 * Math.PI * u) * (1 - v / 2);
        const dip = Math.sin(Math.PI * u) * span * mix(.055, .075, v);
        return {x: mix(leftX, rightX, folded) * width, y: mix(leftY, rightY, folded) * height + dip};
      });
    });
  }

  function paintTriangle(ctx, triangle, tile, reverse) {
    const [origin, right, bottom] = triangle;
    const middle = {x: (origin.x + right.x + bottom.x) / 3, y: (origin.y + right.y + bottom.y) / 3};
    const direction = reverse ? -1 : 1;
    const horizontal = {x: direction * (right.x - origin.x) / tile.width, y: direction * (right.y - origin.y) / tile.width};
    const vertical = {x: direction * (bottom.x - origin.x) / tile.height, y: direction * (bottom.y - origin.y) / tile.height};
    const sourceX = reverse ? tile.x + tile.width : tile.x;
    const sourceY = reverse ? tile.y + tile.height : tile.y;
    ctx.save();
    ctx.beginPath();
    for (const point of triangle) {
      // Overlap neighbouring triangles by a pixel to cover antialiased seams.
      const dx = point.x - middle.x;
      const dy = point.y - middle.y;
      const distance = Math.max(1, Math.hypot(dx, dy));
      ctx.lineTo(point.x + dx / distance, point.y + dy / distance);
    }
    ctx.closePath();
    ctx.clip();
    ctx.setTransform(horizontal.x, horizontal.y, vertical.x, vertical.y,
      origin.x - horizontal.x * sourceX - vertical.x * sourceY,
      origin.y - horizontal.y * sourceX - vertical.y * sourceY);
    const x = Math.max(0, tile.x - 2);
    const y = Math.max(0, tile.y - 2);
    const width = Math.min(texture.naturalWidth, tile.x + tile.width + 2) - x;
    const height = Math.min(texture.naturalHeight, tile.y + tile.height + 2) - y;
    ctx.drawImage(texture, x, y, width, height, x, y, width, height);
    ctx.restore();
  }

  function drawFabric(ctx, points, width, height) {
    const mesh = fabricMesh(points, width, height);
    const outline = [
      ...mesh[0], ...mesh.slice(1).map(row => row[columns]),
      ...mesh[rows].slice(0, -1).reverse(), ...mesh.slice(1, -1).reverse().map(row => row[0]),
    ];
    ctx.save();
    ctx.beginPath();
    for (const point of outline) ctx.lineTo(point.x, point.y);
    ctx.closePath();
    ctx.clip();
    ctx.fillStyle = swatch;
    ctx.fillRect(0, 0, width, height);

    if (texture) {
      const tileWidth = texture.naturalWidth / columns;
      const tileHeight = texture.naturalHeight / rows;
      for (let row = 0; row < rows; row++) {
        for (let column = 0; column < columns; column++) {
          const a = mesh[row][column];
          const b = mesh[row][column + 1];
          const c = mesh[row + 1][column];
          const d = mesh[row + 1][column + 1];
          const tile = {x: column * tileWidth, y: row * tileHeight, width: tileWidth, height: tileHeight};
          paintTriangle(ctx, [a, b, c], tile, false);
          paintTriangle(ctx, [d, c, b], tile, true);
        }
      }
    }

    const left = mesh[Math.floor(rows / 2)][0];
    const right = mesh[Math.floor(rows / 2)][columns];
    const folds = ctx.createLinearGradient(left.x, left.y, right.x, right.y);
    for (const [at, colour] of [
      [0, "#0005"], [.17, "#fff1"], [.28, "#0003"], [.44, "#fff2"],
      [.61, "#0006"], [.71, "#fff1"], [.86, "#0002"], [1, "#0006"],
    ]) folds.addColorStop(at, colour);
    ctx.fillStyle = folds;
    ctx.fillRect(0, 0, width, height);
    ctx.restore();
  }

  function paint(ctx, points) {
    const {width, height} = photo;
    ctx.clearRect(0, 0, width, height);
    ctx.drawImage(photo, 0, 0);
    if (points) drawFabric(ctx, points, width, height);
  }

  function render() {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (!photo) return;
      paint(context, showOriginal ? null : currentFit());
      if (fitMode !== "manual") return;
      manualPoints.forEach((point, index) => {
        guides[index].style.left = `${round(point.x)}%`;
        guides[index].style.top = `${round(point.y)}%`;
      });
    });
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
    const colour = option.dataset.swatch;
    swatch = /^#[0-9a-f]{6}$/i.test(colour) ? colour : "#2a3630";
    texture = null;
    loadingFabric = Boolean(option.dataset.texture);
    updateLoading();
    render();
    if (!loadingFabric) {
      tell("This colour has a swatch preview.");
      return;
    }
    tell("Loading fabric…");

    let fabric;
    try {
      const url = new URL(option.dataset.texture, window.location.href);
      if (url.origin === window.location.origin) fabric = await getImage(url.href, true);
    } catch {
      // Preserve the selected colour if the fabric image is unavailable.
    }
    if (request !== fabricRequest) return;
    texture = fabric;
    loadingFabric = false;
    updateLoading();
    tell(fabric ? "" : "Showing the colour swatch because the fabric image is unavailable.");
    render();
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
      const width = image.naturalWidth;
      const height = image.naturalHeight;
      if (width * height > 50_000_000) {
        tell("Choose a photo under 50 megapixels.", true);
        return;
      }
      const scale = Math.min(1, 1600 / Math.max(width, height));
      const source = document.createElement("canvas");
      source.width = Math.max(1, Math.round(width * scale));
      source.height = Math.max(1, Math.round(height * scale));
      source.getContext("2d").drawImage(image, 0, 0, source.width, source.height);
      clearAutomaticFit();
      photo = source;
      canvas.width = photo.width;
      canvas.height = photo.height;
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
    render();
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
      moveGuide(index, drag.point.x + (event.clientX - drag.x) / drag.width,
        drag.point.y + (event.clientY - drag.y) / drag.height);
    });
    guide.addEventListener("lostpointercapture", () => { drag = null; });
    guide.addEventListener("keydown", event => {
      const directions = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
      const direction = directions[event.key];
      if (!direction) return;
      event.preventDefault();
      const step = event.shiftKey ? .035 : .008;
      moveGuide(index, manualPoints[index].x + step * direction[0], manualPoints[index].y + step * direction[1]);
    });
  });

  fileInput.addEventListener("change", () => {
    const file = fileInput.files[0];
    fileInput.value = "";
    if (file) openPhoto(file);
  });
  modes.forEach(input => input.addEventListener("change", () => {
    if (!input.checked) return;
    fitMode = input.value;
    compare(false);
    fitAutomatically();
  }));
  colourInput.addEventListener("change", () => { if (photo) loadFabric(); });
  originalButton.addEventListener("click", () => compare(!showOriginal));
  get("reset").addEventListener("click", () => {
    manualPoints = defaultFit();
    compare(false);
  });
  get("remove").addEventListener("click", () => {
    photoRequest++;
    fabricRequest++;
    clearAutomaticFit();
    photo = null;
    texture = null;
    openingPhoto = false;
    loadingFabric = false;
    canvas.width = canvas.height = 1;
    tell("Photo removed.");
    revealPhoto(false);
    updateFit();
    fileInput.focus({preventScroll: true});
  });
  downloadButton.addEventListener("click", () => {
    if (!photo || downloadButton.disabled) return;
    const request = photoRequest;
    const sku = colourInput.value;
    const output = document.createElement("canvas");
    output.width = photo.width;
    output.height = photo.height;
    paint(output.getContext("2d"), currentFit());
    savingPreview = true;
    updateLoading();
    output.toBlob(blob => {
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
