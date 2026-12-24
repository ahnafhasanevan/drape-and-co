// Finds the person in a photo, dresses them in the chosen lungi and paints the result.
// The photo is only ever handled here, inside the shopper's own browser.
const here = self.location.href;
const mediaPipe = new URL("../vendor/mediapipe/", here);
const models = new URL("../models/", here);

importScripts(...["try-on-body.js", "try-on-cloth.js", "try-on-paint.js"].map(name => new URL(name, here).href));
const {CLASSES, HEAD, poseFromClothes, thighsDown, readBody, readDrapes, partsWindow, resample} = self.LungiBody;
const {agreement, fitPerson, fitGuides, guidesOf} = self.LungiCloth;
const {prepareFabric, paint} = self.LungiPaint;

const PARTS_WIDTH = 192, PARTS_HEIGHT = 288;    // the size the parts model was trained on
const DRAFT = 560;                              // longest side while a guide is being dragged
// How well clothes and body points must agree. Standing people reach .67 and more, a wall or a cat .66 at most.
// A body read from the clothes alone needs a little more.
const CLEAR = .6, CLEAR_CLOTHES = .75;
const SMALLEST = 45;                            // pixels to a metre: anyone smaller is not even 80 pixels tall

let photo, draft, automatic;
const fabrics = new Map();
const loaded = new Map();

/** Loads something once. After a failed download the next request tries again. */
function once(load) {
  if (!loaded.has(load)) loaded.set(load, load().catch(error => { loaded.delete(load); throw error; }));
  return loaded.get(load);
}

/** MediaPipe and both models load on the first automatic fit. Manual fit does not need them. */
async function loadVision() {
  if (!self.exports) {
    // The classic worker is the SDK's CommonJS host and can load the WASM glue with importScripts.
    self.exports = {};
    importScripts(new URL("vision_bundle.js", mediaPipe).href);
  }
  const {FilesetResolver, ImageSegmenter, PoseLandmarker} = self.exports;
  const files = await FilesetResolver.forVisionTasks(new URL("wasm", mediaPipe).href);
  const pose = await PoseLandmarker.createFromOptions(files, {
    baseOptions: {modelAssetPath: new URL("pose_landmarker_full.task", mediaPipe).href, delegate: "CPU"},
    runningMode: "IMAGE", numPoses: 3, minPoseDetectionConfidence: .4, minPosePresenceConfidence: .4,
  });
  const parts = await ImageSegmenter.createFromOptions(files, {
    baseOptions: {modelAssetPath: new URL("lungi-parts.tflite", models).href, delegate: "CPU"},
    runningMode: "IMAGE", outputConfidenceMasks: true, outputCategoryMask: false,
  });
  return {pose, parts};
}

async function loadDrapes() {
  const response = await fetch(new URL("lungi-drapes.bin", models));
  if (!response.ok) throw new Error("The cloth shapes could not be loaded.");
  return readDrapes(await response.arrayBuffer());
}

const image = ({data, width, height}) => new ImageData(data, width, height);

/** People found in one part of the photo, with positions as a share of the whole photo. */
function findPeople(pose, area) {
  const whole = area.width === photo.width && area.height === photo.height;
  const view = whole ? photo : resample(photo, area, Math.round(area.width), Math.round(area.height));
  const {landmarks, worldLandmarks} = pose.detect(image(view));
  return landmarks.map((points, index) => ({
    world: worldLandmarks[index],
    points: points.map(point => ({
      ...point, x: (area.x + point.x * area.width) / photo.width, y: (area.y + point.y * area.height) / photo.height,
    })),
  }));
}

/** The person this photo is about: standing, large, near the middle and clearly visible. */
function mainPerson(people) {
  const {width, height} = photo;
  let best, most = 0;
  for (const person of people) {
    const body = readBody(person.points, person.world, width, height);
    if (!body) continue;
    const seen = [11, 12, 23, 24].reduce((sum, index) => sum + person.points[index].visibility, 0) / 4;
    const score = seen < .5 ? 0 : body.torso * (1.15 - Math.abs(body.hip.x / width - .5)) * seen;
    if (score > most) [best, most] = [{...person, body}, score];
  }
  return best;
}

/** Somebody large enough to be meant, but sitting. A closer look would only cut off their legs. */
function sits({points, world}) {
  const torso = (points[23].y + points[24].y - points[11].y - points[12].y) / 2;
  return torso > .1 && thighsDown(world) < .6;
}

/** The detector sees the whole photo at a small size, so look closer when somebody stands far away. */
function lookCloser(pose) {
  const {width, height} = photo, side = Math.min(width, height);
  const starts = (length, size) => {
    const count = Math.max(1, Math.ceil((length - size) / (size * .5)) + 1);
    return Array.from({length: count}, (_, index) => count > 1 ? (length - size) * index / (count - 1) : (length - size) / 2);
  };
  for (const share of [1, .62, .4]) {
    const size = Math.round(side * share);
    if (size < 120 || (share === 1 && Math.max(width, height) < side * 1.15)) continue;
    const people = starts(height, size).flatMap(y => starts(width, size).flatMap(x => findPeople(pose, {x, y, width: size, height: size})));
    const person = mainPerson(people);
    if (person) return person;
  }
  return null;
}

/** What each part of the person's picture shows: shirt, trousers, arms, legs, shoes and so on. */
function readParts(segmenter, window) {
  const view = resample(photo, window, PARTS_WIDTH, PARTS_HEIGHT);
  return {width: PARTS_WIDTH, height: PARTS_HEIGHT, planes: segment(segmenter, view), window, view: view.data};
}

function segment(segmenter, view) {
  const {confidenceMasks} = segmenter.segment(image(view));
  const planes = confidenceMasks.slice(0, CLASSES).map(mask => Float32Array.from(mask.getAsFloat32Array()));
  confidenceMasks.forEach(mask => mask.close());
  return planes;
}

/** Looks once more in the mirror. What the model says both times is more reliable than one look. */
function lookTwice(segmenter, parts) {
  const {width, height, view} = parts, mirrored = new Uint8ClampedArray(view.length);
  const from = new Uint32Array(view.buffer), to = new Uint32Array(mirrored.buffer), other = i => i - i % width + width - 1 - i % width;
  for (let i = 0; i < to.length; i++) to[i] = from[other(i)];
  const second = segment(segmenter, {data: mirrored, width, height});
  return {...parts, planes: parts.planes.map((plane, kind) => plane.map((value, i) => (value + second[kind][other(i)]) / 2))};
}

/**
 * Close photos are often cut off at the neck, and without a face there is no pose. Go by the clothes:
 * try a few guesses of how much of the body the photo shows, and keep the one that fits best.
 */
function readClothes(segmenter) {
  const {width, height} = photo;
  let best;
  for (const [top, tall] of [[-.04, 1.05], [-.04, 1.4], [-.15, 1.9], [-.45, 2.4]]) {
    const wide = tall * height / 1.5;
    for (const side of width > wide * 1.3 ? [.25, .5, .75] : [.5]) {
      let area = {x: width * side - wide / 2, y: top * height, width: wide, height: tall * height};
      // The second look covers exactly the area that the model was trained on.
      for (let look = 0; look < 2 && area; look++) {
        const parts = readParts(segmenter, area), points = poseFromClothes(parts, width, height);
        const body = points && readBody(points, null, width, height);
        area = body && partsWindow(points, width, height);
        if (!body || !look) continue;
        const found = {body, parts, sure: agreement(body, parts, photo)};
        if (found.sure > (best?.sure || 0)) best = found;
      }
    }
  }
  return best;
}

/** The usual window starts just above the shoulders, so look a little higher before deciding. */
function showsHead(segmenter, {body, parts}) {
  const seen = ({planes}) => planes[HEAD].reduce((sum, share) => sum + share, 0) > .004 * planes[HEAD].length;
  return seen(parts) || seen(readParts(segmenter, {...parts.window, y: parts.window.y - .5 * body.torso}));
}

/** Returns the reason when a photo cannot be used, so that the shop can say what to change. */
async function fitAutomatically() {
  const [{pose, parts: segmenter}, shapes] = await Promise.all([once(loadVision), once(loadDrapes)]);
  const {width, height} = photo;
  const people = findPeople(pose, {x: 0, y: 0, width, height});
  let person = mainPerson(people);
  if (!person && people.some(sits)) return {reason: "standing"};
  person ||= lookCloser(pose);
  let found;
  if (person) {
    const parts = lookTwice(segmenter, readParts(segmenter, partsWindow(person.points, width, height)));
    found = {body: person.body, parts, sure: agreement(person.body, parts, photo)};
  }
  if (!found || found.sure < .35 || !showsHead(segmenter, found)) {
    // Without a face the pose model guesses size and place. The clothes are the better measure, but
    // they look alike from both sides, so a back view is taken from the pose. Curtains and animals
    // can look a little like clothes too, which is why the match must be close.
    const clothes = readClothes(segmenter);
    if (clothes && clothes.sure > Math.max(CLEAR_CLOTHES, found?.sure > CLEAR ? 0 : (found?.sure || 0) + .1)) {
      if (found && Math.abs(found.body.turn) > 2) clothes.body.turn = Math.PI;
      found = {...clothes, parts: lookTwice(segmenter, clothes.parts)};
    }
  }
  if (!found) return {reason: "person"};
  if (found.sure < CLEAR || found.body.scale < SMALLEST) return {reason: found.body.hip.y > .9 * height ? "waist" : "unclear"};
  automatic = fitPerson(photo, found.body, found.parts, shapes);
  return {guides: guidesOf(automatic, photo)};
}

/** A smaller copy keeps the preview quick while a guide is moving. */
function draftPhoto() {
  if (draft) return draft;
  const scale = Math.min(1, DRAFT / Math.max(photo.width, photo.height));
  draft = scale === 1 ? photo : resample(photo, {x: 0, y: 0, width: photo.width, height: photo.height},
    Math.round(photo.width * scale), Math.round(photo.height * scale));
  return draft;
}

async function paintLungi({mode, guides, quick, fabric}) {
  const cloth = fabrics.get(fabric);
  if (mode === "automatic") return paint(photo, automatic, cloth);
  const shapes = await once(loadDrapes), base = quick ? draftPhoto() : photo;
  // Hands and shirt stay in front in a manual fit too, once the photo has been read.
  const seen = automatic && base === photo ? automatic : undefined;
  return paint(base, fitGuides(base, guides, shapes, seen), cloth);
}

const actions = {
  photo({data, width, height}) {
    photo = {data: new Uint8ClampedArray(data), width, height};
    draft = automatic = undefined;
    return {};
  },
  fabric({key, pixels, width, height, colour}) {
    fabrics.delete(key);
    if (fabrics.size > 7) fabrics.delete(fabrics.keys().next().value);
    fabrics.set(key, prepareFabric(pixels && {data: new Uint8ClampedArray(pixels), width, height}, colour));
    return {};
  },
  fit: fitAutomatically,
  async paint(request) {
    const {data, width, height} = await paintLungi(request);
    return {data: data.buffer, width, height};
  },
};

// Requests run one after another, so a photo is never replaced while it is being read.
let queue = Promise.resolve();
self.addEventListener("message", ({data: {id, action, ...request}}) => {
  queue = queue.then(async () => {
    try {
      const result = await actions[action](request);
      self.postMessage({id, ...result}, result.data ? [result.data] : []);
    } catch (error) {
      self.postMessage({id, failed: String(error?.message || error)});
    }
  });
});
