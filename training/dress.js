// Dresses people from the lessons in simulated lungis with the shop's own scripts. dress.py calls this.
//
// node dress.js <folder>    reads people.json, people.rgba, people.labels, fabrics.json and fabrics.rgba,
//                           writes dressed.json, dressed.rgba and dressed.labels
"use strict";
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..", "static");
const {LungiBody} = require(path.join(root, "js", "try-on-body.js"));
const {LungiCloth} = require(path.join(root, "js", "try-on-cloth.js"));
const {LungiPaint} = require(path.join(root, "js", "try-on-paint.js"));

const folder = process.argv[2], file = name => path.join(folder, name);
const buffer = name => { const data = fs.readFileSync(name); return data.buffer.slice(data.byteOffset, data.byteOffset + data.length); };
const {width, height, copies, people} = JSON.parse(fs.readFileSync(file("people.json")));
const drapes = LungiBody.readDrapes(buffer(path.join(root, "models", "lungi-drapes.bin")));
const size = width * height, LOWER = LungiBody.LOWER, UNSURE = 255;

let state = 11;                                  // the same lessons every time
const random = () => { state = (state * 1103515245 + 12345) & 0x7fffffff; return state / 0x7fffffff; };
const spread = most => (random() - .5) * 2 * most;

const swatches = new Uint8Array(buffer(file("fabrics.rgba")));
let offset = 0;
const fabrics = JSON.parse(fs.readFileSync(file("fabrics.json"))).map(([w, h]) => {
  const data = swatches.subarray(offset, offset += w * h * 4);
  return LungiPaint.prepareFabric({data, width: w, height: h});
});
const plain = colour => LungiPaint.prepareFabric(null, colour), white = plain("#ffffff"), black = plain("#000000");
const anyColour = () => "#" + [0, 1, 2].map(() => Math.floor(20 + random() * 215).toString(16).padStart(2, "0")).join("");

/** Mostly from the front, sometimes turned, from behind or from the side. */
function anyTurn() {
  const kind = random();
  if (kind < .55) return spread(.25);
  if (kind < .75) return Math.sign(spread(1)) * (.3 + random() * .8);
  if (kind < .93) return Math.PI + spread(.4);
  return Math.sign(spread(1)) * (1.2 + random() * .4);
}

const input = fs.openSync(file("people.rgba"), "r"), answers = fs.openSync(file("people.labels"), "r");
const output = fs.openSync(file("dressed.rgba"), "w"), labels = fs.openSync(file("dressed.labels"), "w"), done = [];
people.forEach(({name, joints}, index) => {
  const data = new Uint8ClampedArray(size * 4), label = new Uint8Array(size);
  fs.readSync(input, data, 0, size * 4, index * size * 4);
  fs.readSync(answers, label, 0, size, index * size);
  const pose = joints.map(([x, y, visibility]) => ({x: x / width, y: y / height, z: 0, visibility}));
  const planes = Array.from({length: LungiBody.CLASSES}, (_, kind) => Float32Array.from(label, value => value === kind ? 1 : 0));
  const parts = {width, height, planes, window: {x: 0, y: 0, width, height}}, photo = {data, width, height};
  for (let copy = 0; copy < copies; copy++) {
    const body = LungiBody.readBody(pose, null, width, height);
    if (!body) return;
    body.turn = anyTurn();
    const fit = LungiCloth.fitPerson(photo, body, parts, drapes);
    const picture = LungiPaint.paint(photo, fit, random() < .8 ? fabrics[Math.floor(random() * fabrics.length)] : plain(anyColour())).data;
    // Painted once in white and once in black, the two differ exactly where there is cloth.
    const light = LungiPaint.paint(photo, fit, white).data, dark = LungiPaint.paint(photo, fit, black).data;
    const answer = label.map((value, i) => {
      if (value === UNSURE) return value;
      const cloth = Math.max(light[i * 4] - dark[i * 4], light[i * 4 + 1] - dark[i * 4 + 1], light[i * 4 + 2] - dark[i * 4 + 2]);
      return cloth > 95 ? LOWER : cloth > 18 ? UNSURE : value;
    });
    fs.writeSync(output, picture);
    fs.writeSync(labels, answer);
    done.push(`${name}-${copy}`);
  }
});
fs.writeFileSync(file("dressed.json"), JSON.stringify(done));
