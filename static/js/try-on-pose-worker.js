const mediaPipe = new URL("../vendor/mediapipe/", self.location.href);

// The classic worker is the SDK's CommonJS host and can load the WASM glue with importScripts.
self.exports = {};
importScripts(new URL("vision_bundle.js", mediaPipe).href);
const {FilesetResolver, PoseLandmarker} = self.exports;
delete self.exports;

let landmarker;

async function loadLandmarker() {
  const files = await FilesetResolver.forVisionTasks(new URL("wasm", mediaPipe).href);
  return PoseLandmarker.createFromOptions(files, {
    baseOptions: {
      modelAssetPath: new URL("pose_landmarker_lite.task", mediaPipe).href,
      delegate: "CPU",
    },
    runningMode: "IMAGE",
    numPoses: 2,
    minPoseDetectionConfidence: .55,
    minPosePresenceConfidence: .55,
  });
}

const shoulders = [11, 12];
const hips = [23, 24];
const knees = [25, 26];
const ankles = [27, 28];

function center([left, right]) {
  return {x: (left.x + right.x) / 2, y: (left.y + right.y) / 2};
}

function span([left, right]) {
  return Math.abs(right.x - left.x);
}

function visible(point) {
  return point && point.visibility >= .55
    && point.x >= 0 && point.x <= 1 && point.y >= 0 && point.y <= 1;
}

function fitLungi(poses, aspectRatio) {
  if (poses.length !== 1) return null;
  const [pose] = poses;
  const [shoulderPair, hipPair, kneePair, anklePair] = [shoulders, hips, knees, ankles]
    .map(indices => indices.map(index => pose[index]));
  if (![...shoulderPair, ...hipPair, ...kneePair, ...anklePair].every(visible)) return null;

  const shoulder = center(shoulderPair);
  const hip = center(hipPair);
  const knee = center(kneePair);
  const ankle = center(anklePair);
  const torsoHeight = hip.y - shoulder.y;
  const thighHeight = knee.y - hip.y;
  const shinHeight = ankle.y - knee.y;
  const hipWidth = span(hipPair);
  const shoulderWidth = span(shoulderPair);
  if (torsoHeight < .055 || thighHeight < .065 || shinHeight < .055
      || hipWidth * aspectRatio < torsoHeight * .22
      || shoulderWidth * aspectRatio < torsoHeight * .32) return null;

  // Joint positions sit inside the body. Allow room for the cloth around the hips and legs.
  const waistCenter = {x: hip.x + (shoulder.x - hip.x) * .12, y: hip.y - torsoHeight * .16};
  const waistWidth = Math.max(hipWidth * 1.54, shoulderWidth * .8);
  const hemCenter = {x: ankle.x + (knee.x - ankle.x) * .2, y: ankle.y - shinHeight * .09};
  const hemWidth = Math.max(waistWidth * 1.13, span(kneePair) * 1.19, span(anklePair) + hipWidth * .52);
  if (hemWidth > waistWidth * 1.75) return null;

  const [leftHip, rightHip] = [...hipPair].sort((a, b) => a.x - b.x);
  const tilt = Math.max(-.028, Math.min(.028, (rightHip.y - leftHip.y) * .55));
  const points = [
    {x: waistCenter.x - waistWidth / 2, y: waistCenter.y - tilt},
    {x: waistCenter.x + waistWidth / 2, y: waistCenter.y + tilt},
    {x: hemCenter.x - hemWidth / 2, y: hemCenter.y},
    {x: hemCenter.x + hemWidth / 2, y: hemCenter.y},
  ];
  return points.every(({x, y}) => x >= .01 && x <= .99 && y >= 0 && y <= 1) ? points : null;
}

self.addEventListener("message", async ({data: {id, bitmap}}) => {
  try {
    landmarker ??= loadLandmarker();
    const detector = await landmarker;
    const result = detector.detect(bitmap);
    self.postMessage({id, points: fitLungi(result.landmarks, bitmap.width / bitmap.height)});
  } catch {
    self.postMessage({id, unavailable: true});
  } finally {
    bitmap.close();
  }
});
