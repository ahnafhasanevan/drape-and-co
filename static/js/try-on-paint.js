// Paints the fitted lungi into the photo: fabric, light, shadows, and what stays in front.
//
// The simulation stored how much light from every direction reaches each point of the cloth, past its
// own folds. This file reads the light from the photo and combines the two.
(exports => {
  "use strict";
  const {
    LOWER, ARM, LEG, HEAD, clamp, mix, smooth, median, toLinear, toScreen, levelIndex, blur, sample, valueAt, followEdges, decideByColour,
    heightAt,
  } = (typeof module === "object" ? require("./try-on-body.js") : self).LungiBody;

  // ---------------------------------------------------------------- light

  // Spherical harmonics: nine numbers describe soft light from all directions.
  const harmonics = (x, y, z) => [
    .282095, .488603 * y, .488603 * z, .488603 * x, 1.092548 * x * y, 1.092548 * y * z,
    .315392 * (3 * z * z - 1), 1.092548 * x * z, .546274 * (x * x - y * y),
  ];
  const OPEN = [1, 2 / 3, 2 / 3, 2 / 3, 1 / 4, 1 / 4, 1 / 4, 1 / 4, 1 / 4];

  /** Soft surrounding light plus a main light. Directions: x right, y away from the camera, z up. */
  function makeLight(direction, main, around, sky) {
    const length = Math.hypot(...direction), basis = harmonics(...direction.map(value => value / length));
    const light = basis.map((value, i) => main * Math.PI * value * [1, .95, .95, .95, .62, .62, .62, .62, .62][i]);
    light[0] += around / .282095;
    light[2] += sky / .488603;
    // An open surface facing the camera receives exactly one unit.
    const facing = harmonics(0, -1, 0).reduce((sum, value, i) => sum + value * OPEN[i] * light[i], 0);
    return light.map(value => value / facing);
  }

  /** Turns the light into the frame of the simulated body. */
  function turnLight(light, turn, mirror) {
    const c = Math.cos(turn), s = Math.sin(turn), c2 = Math.cos(2 * turn), s2 = Math.sin(2 * turn), side = mirror ? -1 : 1;
    return [
      light[0], -light[3] * s + light[1] * c, light[2], (light[3] * c + light[1] * s) * side,
      (-light[8] * s2 + light[4] * c2) * side, -light[7] * s + light[5] * c, light[6],
      (light[7] * c + light[5] * s) * side, light[8] * c2 + light[4] * s2,
    ];
  }

  /** Reads side light, brightness, colour cast and passing shadows from the photo. */
  function readLight(photo, parts, body, target) {
    // The whole scene, for brightness and colour cast.
    let scene = 0, count = 0;
    const cast = [0, 0, 0], brightness = at => .2126 * toLinear[photo.data[at]] + .7152 * toLinear[photo.data[at + 1]] + .0722 * toLinear[photo.data[at + 2]];
    for (let y = 0; y < photo.height; y += 7) for (let x = 0; x < photo.width; x += 7) {
      const at = (y * photo.width + x) * 4;
      scene += brightness(at); count++;
      for (let k = 0; k < 3; k++) cast[k] += toLinear[photo.data[at + k]] ** 3;
    }
    scene /= count;
    const norm = cast.map(value => Math.cbrt(value / count) + .02), grey = (norm[0] + norm[1] + norm[2]) / 3;
    const tint = norm.map(value => clamp((value / grey) ** .45, .84, 1.16));
    const {skin, slope, shade} = parts ? readShadows(photo, parts, body, target) : {skin: [], slope: 0, shade: () => 1};

    const skinLevel = skin.length > 40 ? median(skin) : NaN;
    const cues = [[Math.log((scene + .01) / .20), .35], [0, .35]];
    if (skinLevel > 0) cues.push([Math.log((skinLevel + .005) / .24), .5]);
    const level = Math.exp(clamp(cues.reduce((sum, [value, share]) => sum + value * share, 0) / cues.reduce((sum, cue) => sum + cue[1], 0), -1.2, .28));
    // Folds only show when light comes a little from the side, as it nearly always does.
    const sideways = (slope < 0 ? -1 : 1) * clamp(Math.abs(slope) * 1.5, .45, 1);
    return {light: makeLight([sideways, -.60, .66], 1.25, .16, .03), tint, level, slope, shade};
  }

  /** Shadows and side light that already fall on this person's legs. */
  function readShadows(photo, parts, body, target) {
    const {width, height, planes, window} = parts;
    const size = width * height, bright = new Float32Array(size), kx = window.width / width, ky = window.height / height;
    const inside = new Uint8Array(size), skin = [];
    for (let row = 0; row < height; row++) {
      for (let column = 0; column < width; column++) {
        const i = row * width + column;
        let r = 0, g = 0, b = 0, n = 0;
        for (const dy of [.2, .5, .8]) for (const dx of [.2, .5, .8]) {
          const x = Math.floor(window.x + (column + dx) * kx), y = Math.floor(window.y + (row + dy) * ky);
          if (x < 0 || y < 0 || x >= photo.width || y >= photo.height) continue;
          const at = (y * photo.width + x) * 4;
          r += toLinear[photo.data[at]]; g += toLinear[photo.data[at + 1]]; b += toLinear[photo.data[at + 2]]; n++;
        }
        if (n < 5) continue;
        inside[i] = 1;
        bright[i] = (.2126 * r + .7152 * g + .0722 * b) / n;
        if (planes[ARM][i] + planes[HEAD][i] * .5 > .8) skin.push(bright[i]);
      }
    }
    // Each material on the legs is compared with itself, so a dark stripe is not mistaken for a shadow.
    const typical = [LOWER, LEG].map(index => {
      const values = [];
      for (let i = 0; i < size; i += 2) if (inside[i] && planes[index][i] > .8) values.push(bright[i]);
      return values.length > 60 ? median(values) : NaN;
    });
    const weight = new Float32Array(size), relative = new Float32Array(size);
    let sx = 0, sy = 0, sxx = 0, sxy = 0, sw = 0;
    for (let row = 0; row < height; row++) {
      const level = heightAt(body, window.y + (row + .5) * ky), centre = body.centre(level), at = levelIndex(level);
      const left = valueAt(target[0], at), right = valueAt(target[1], at);
      for (let column = 0; column < width; column++) {
        const i = row * width + column;
        if (!inside[i]) continue;
        const kind = planes[LOWER][i] > .75 ? 0 : planes[LEG][i] > .75 ? 1 : -1;
        if (kind < 0 || !(typical[kind] > .0015)) continue;
        weight[i] = 1;
        relative[i] = clamp(Math.log((bright[i] + .004) / (typical[kind] + .004)), -1.6, 1.2);
        const across = clamp((window.x + (column + .5) * kx - centre.x + left) / (left + right) * 2 - 1, -1, 1);
        if (Math.abs(across) < .9) { sx += across; sy += relative[i]; sxx += across * across; sxy += across * relative[i]; sw++; }
      }
    }
    const slope = sw > 200 ? (sxy - sx * sy / sw) / Math.max(1e-6, sxx - sx * sx / sw) : 0;
    // Broad shadows only: the shapes of the legs underneath must not print through.
    const wide = .085 * body.scale / kx, tall = .055 * body.scale / ky;
    const total = blur(weight, width, height, wide, tall), shade = blur(relative, width, height, wide, tall);
    const relief = new Float32Array(size);
    for (let i = 0; i < size; i++) relief[i] = Math.exp(clamp(shade[i] / (total[i] + .02), -1.1, .6) * .62);
    return {skin, slope, shade: (x, y) => sample(relief, width, height, (x - window.x) / kx - .5, (y - window.y) / ky - .5)};
  }

  // ---------------------------------------------------------------- fabric

  /**
   * Makes a swatch repeat without a visible seam and prepares smaller copies for people far away.
   * Swatches are photos of cloth, so their two sides rarely meet: this finds the best place to cut
   * and slides the threads until stripes and checks run on around the body.
   */
  function prepareFabric(image, colour) {
    if (!image) return withSmallerCopies(weave(colour), 640, .2);
    const {data, width, height} = image, blend = Math.max(2, Math.round(width * .035)), reach = Math.round(height * .03);
    const difference = (cut, slide, from, to, step) => {
      let sum = 0, count = 0;
      for (let y = Math.max(from, reach); y < Math.min(to, height - reach); y += step) for (let x = 0; x < blend; x += 2) {
        const a = (y * width + x) * 4, b = ((y + slide) * width + x + cut) * 4;
        sum += Math.abs(data[a] - data[b]) + Math.abs(data[a + 1] - data[b + 1]) + Math.abs(data[a + 2] - data[b + 2]);
        count++;
      }
      return sum / count;
    };
    let cut = width - blend, best = Infinity;
    for (let candidate = Math.round(width * .55); candidate <= width - blend; candidate += 2) {
      for (let slide = -reach; slide <= reach; slide += 2) {
        // Prefer a wide piece and a small slide when two cuts are equally good.
        const cost = difference(candidate, slide, 0, height, 9) * (1 + .3 * (1 - candidate / width) + .1 * Math.abs(slide) / reach);
        if (cost < best) [best, cut] = [cost, candidate];
      }
    }
    const slideIn = (from, to) => {
      let found = 0, least = Infinity;
      for (let slide = -reach; slide <= reach; slide++) {
        const cost = difference(cut, slide, from, to, 3) * (1 + .05 * Math.abs(slide) / reach);
        if (cost < least) [least, found] = [cost, slide];
      }
      return found;
    };
    const slides = [slideIn(0, height * .5), slideIn(height * .5, height)];
    const slideAt = y => clamp(mix(slides[0], slides[1], (y / height - .25) * 2), -reach, reach) * smooth(1, .93, y / height);
    const level = {width: cut, height, pixels: new Float32Array(cut * height * 3)};
    const read = (x, y, k) => {
      const top = clamp(Math.floor(y), 0, height - 2), share = clamp(y - top, 0, 1), at = (top * width + x) * 4 + k;
      return mix(toLinear[data[at]], toLinear[data[at + width * 4]], share);
    };
    for (let y = 0; y < height; y++) {
      const slide = slideAt(y);
      for (let x = 0; x < cut; x++) for (let k = 0; k < 3; k++) {
        const value = read(x, y + slide * x / cut, k);
        level.pixels[(y * cut + x) * 3 + k] = x < blend ? mix(read(x + cut, y + slide * (x + cut) / cut, k), value, (x + .5) / blend) : value;
      }
    }
    return withSmallerCopies(level, height, cut / height);
  }

  /** Plain cotton for colours without a fabric photo: threads that differ a little in tone. */
  function weave(colour) {
    const width = 128, height = 640, pixels = new Float32Array(width * height * 3), random = dice(7);
    const rgb = [1, 3, 5].map(at => toLinear[parseInt(colour.slice(at, at + 2), 16)]);
    const threads = count => blur(Float32Array.from({length: count}, () => random()), count, 1, .5, 0);
    const upright = threads(width), across = threads(height);
    for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
      const tone = 1 + .11 * upright[x] + .11 * across[y] + .12 * random() + ((x + y) % 2 ? .03 : -.03);
      for (let k = 0; k < 3; k++) pixels[(y * width + x) * 3 + k] = rgb[k] * tone;
    }
    return {width, height, pixels};
  }

  /** Repeatable random numbers between -.5 and .5, so that the same photo always gives the same picture. */
  function dice(seed) {
    let state = seed;
    return () => {
      state = state + 0x6d2b79f5 | 0;
      let value = Math.imul(state ^ state >>> 15, 1 | state);
      value = value + Math.imul(value ^ value >>> 7, 61 | value) ^ value;
      return ((value ^ value >>> 14) >>> 0) / 4294967296 - .5;
    };
  }

  function withSmallerCopies(first, sourceHeight, aspect) {
    const levels = [first];
    let level = first;
    while (level.width > 24 && level.height > 24) {
      const next = {width: level.width >> 1, height: level.height >> 1};
      next.pixels = new Float32Array(next.width * next.height * 3);
      for (let y = 0; y < next.height; y++) for (let x = 0; x < next.width; x++) for (let k = 0; k < 3; k++) {
        const a = (2 * y * level.width + 2 * x) * 3 + k, b = a + level.width * 3;
        next.pixels[(y * next.width + x) * 3 + k] = (level.pixels[a] + level.pixels[a + 3] + level.pixels[b] + level.pixels[b + 3]) / 4;
      }
      levels.push(next);
      level = next;
    }
    return {levels, aspect, sourceHeight};
  }

  // ---------------------------------------------------------------- painting

  /** Draws the cloth surface with depth. Every photo pixel is split in four for smooth edges and fine checks. */
  function rasterize(points, cloth, energy, box, split) {
    const width = box.width * split, height = box.height * split, size = width * height;
    const near = new Float32Array(size).fill(Infinity), u = new Float32Array(size), v = new Float32Array(size), e = new Float32Array(size);
    const {rows, columns, depth} = cloth, facing = cloth.mirror ? -1 : 1;
    const X = new Float32Array(points.x.length), Y = new Float32Array(points.y.length);
    for (let i = 0; i < X.length; i++) {
      X[i] = (points.x[i] - box.x) * split - .5;
      Y[i] = (points.y[i] - box.y) * split - .5;
    }
    const triangle = (a, b, c) => {
      const ax = X[a], ay = Y[a], bx = X[b], by = Y[b], cx = X[c], cy = Y[c];
      const area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
      if (Math.abs(area) < 1e-5) return;
      const outside = area * facing < 0;
      const middleDepth = (depth[a] + depth[b] + depth[c]) / 3;
      if (!outside && middleDepth > .01) return;           // the inside of the back is hidden by the body
      const x0 = Math.max(0, Math.ceil(Math.min(ax, bx, cx))), x1 = Math.min(width - 1, Math.floor(Math.max(ax, bx, cx)));
      const y0 = Math.max(0, Math.ceil(Math.min(ay, by, cy))), y1 = Math.min(height - 1, Math.floor(Math.max(ay, by, cy)));
      if (x1 < x0 || y1 < y0) return;
      const dim = outside ? 1 : .55, inverse = 1 / area;
      const stepB = (cy - ay) * inverse, stepC = -(by - ay) * inverse;
      for (let y = y0; y <= y1; y++) {
        let shareB = ((x0 - ax) * (cy - ay) - (y - ay) * (cx - ax)) * inverse;
        let shareC = ((bx - ax) * (y - ay) - (by - ay) * (x0 - ax)) * inverse;
        for (let x = x0; x <= x1; x++, shareB += stepB, shareC += stepC) {
          const shareA = 1 - shareB - shareC;
          if (shareA < -1e-4 || shareB < -1e-4 || shareC < -1e-4) continue;
          const at = y * width + x, d = depth[a] * shareA + depth[b] * shareB + depth[c] * shareC;
          if (d >= near[at]) continue;
          near[at] = d;
          u[at] = cloth.u[a] * shareA + cloth.u[b] * shareB + cloth.u[c] * shareC;
          v[at] = cloth.v[a] * shareA + cloth.v[b] * shareB + cloth.v[c] * shareC;
          e[at] = (energy[a] * shareA + energy[b] * shareB + energy[c] * shareC) * dim;
        }
      }
    };
    for (let row = 0; row + 1 < rows; row++) for (let column = 0; column + 1 < columns; column++) {
      const a = row * columns + column, b = a + columns;
      triangle(a, b, b + 1);
      triangle(a, b + 1, a + 1);
    }
    return {near, u, v, e, width, height};
  }

  /** Creases are darker and ridges lighter than their surroundings. Read that from the drawn depth. */
  function carveFolds(surface, unit) {
    const {near, e, width, height} = surface, size = width * height;
    const inside = new Float32Array(size), depth = new Float32Array(size);
    for (let i = 0; i < size; i++) if (near[i] !== Infinity) { inside[i] = 1; depth[i] = near[i]; }
    for (const [sigma, strength, limit] of [[.010, 32, .34], [.032, 12, .40]]) {
      const share = blur(inside, width, height, sigma * unit), around = blur(depth, width, height, sigma * unit);
      for (let i = 0; i < size; i++) {
        if (!inside[i]) continue;
        const behind = near[i] - around[i] / share[i];        // metres behind its surroundings
        e[i] *= Math.exp(-clamp(behind * strength, -limit * .5, limit * 1.6));
      }
    }
  }

  /** Light that reaches each point of the cloth. */
  function lightCloth(drapes, pose, cloth, light, turn) {
    const turned = turnLight(light, turn, pose.mirror).map((value, k) => value * drapes.light[k] / 127);
    const transfer = drapes.transfer[pose.index], energy = new Float32Array(cloth.from.length), open = drapes.light[0] / 127 / .282095;
    for (let i = 0; i < energy.length; i++) {
      const at = cloth.from[i] * 9;
      let sum = 0;
      for (let k = 0; k < 9; k++) sum += turned[k] * transfer[at + k];
      // Light bouncing between folds keeps deep creases from turning black.
      energy[i] = Math.max(.02, sum) + .10 * (1 - transfer[at] * open);
    }
    return energy;
  }

  /** Softens a layer by less than a few pixels. The three box blurs are too coarse for that. */
  function soften(layer, width, height, sigma) {
    const passes = Math.ceil(sigma * sigma * 2), share = sigma * sigma / 2 / passes;
    let from = layer;
    for (let pass = 0; pass < passes; pass++) {
      for (const [step, length, at] of [[1, width, i => i % width], [width, height, i => Math.floor(i / width)]]) {
        const to = new Float32Array(from.length);
        for (let i = 0; i < to.length; i++) {
          const place = at(i), before = from[place ? i - step : i], after = from[place < length - 1 ? i + step : i];
          to[i] = from[i] + share * (before + after - 2 * from[i]);
        }
        from = to;
      }
    }
    return from;
  }

  /** How soft and how grainy the photo is around the person. */
  function readTexture(photo, box) {
    const steps = [], grain = [];
    const {data, width} = photo;
    const luma = at => .299 * data[at] + .587 * data[at + 1] + .114 * data[at + 2];
    for (let y = box.y + 2; y < box.y + box.height - 2; y += 3) for (let x = box.x + 2; x < box.x + box.width - 2; x += 3) {
      const at = (y * width + x) * 4;
      const here = luma(at), l = luma(at - 4), r = luma(at + 4), t = luma(at - width * 4), b = luma(at + width * 4);
      grain.push(Math.abs(here - (l + r + t + b) / 4));
      const l2 = luma(at - 8), r2 = luma(at + 8);
      if (Math.abs(r2 - l2) > 50) steps.push(Math.abs(r - l) / Math.abs(r2 - l2));
    }
    // A sharp edge changes mostly between neighbours, a soft one evenly over more pixels.
    const sharp = steps.length > 30 ? [...steps].sort((a, b) => a - b)[Math.floor(steps.length * .8)] : .85;
    const quiet = [...grain].sort((a, b) => a - b)[Math.floor(grain.length * .3)] ?? 0;
    return {softness: mix(1.5, .6, smooth(.5, .98, sharp)), grain: clamp(quiet * 1.15, 0, 5)};
  }

  /** The part of the photo that the cloth and its shadow can touch. */
  function boxAround(points, {width, height}, margin) {
    let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
    for (let i = 0; i < points.x.length; i++) {
      left = Math.min(left, points.x[i]); right = Math.max(right, points.x[i]);
      top = Math.min(top, points.y[i]); bottom = Math.max(bottom, points.y[i]);
    }
    const x = Math.max(0, Math.floor(left) - margin), y = Math.max(0, Math.floor(top) - margin);
    return {x, y, width: Math.min(width, Math.ceil(right) + margin) - x, height: Math.min(height, Math.ceil(bottom) + margin) - y};
  }

  /** Lays the fabric on the drawn cloth. The swatch spans it from waist to hem and repeats around it. */
  function layFabric(surface, fabric, {clothLength, circumference, scale}, box, split) {
    const density = fabric.sourceHeight / clothLength / (scale * split);
    const level = fabric.levels[clamp(Math.floor(Math.log2(Math.max(1, density)) + .35), 0, fabric.levels.length - 1)];
    const {pixels, width: tw, height: th} = level, size = box.width * box.height, count = split * split;
    // A whole number of repeats, so that the pattern also meets at the back.
    const across = Math.max(1, Math.round(circumference / (fabric.aspect * clothLength))) * tw / circumference;
    const cover = new Float32Array(size), red = new Float32Array(size), green = new Float32Array(size), blue = new Float32Array(size);
    for (let y = 0; y < box.height; y++) for (let x = 0; x < box.width; x++) {
      let r = 0, g = 0, b = 0, n = 0;
      for (let k = 0; k < count; k++) {
        const at = (y * split + Math.floor(k / split)) * surface.width + x * split + k % split;
        if (surface.near[at] === Infinity) continue;
        let tx = surface.u[at] * across - .5;
        tx -= Math.floor(tx / tw) * tw;
        const ty = clamp(surface.v[at] / clothLength * th - .5, 0, th - 1.001);
        const x0 = tx | 0, y0 = ty | 0, fx = tx - x0, fy = ty - y0, x1 = x0 + 1 >= tw ? 0 : x0 + 1;
        const p = (y0 * tw + x0) * 3, q = (y0 * tw + x1) * 3, down = tw * 3, e = surface.e[at];
        const w00 = (1 - fx) * (1 - fy) * e, w10 = fx * (1 - fy) * e, w01 = (1 - fx) * fy * e, w11 = fx * fy * e;
        r += pixels[p] * w00 + pixels[q] * w10 + pixels[p + down] * w01 + pixels[q + down] * w11;
        g += pixels[p + 1] * w00 + pixels[q + 1] * w10 + pixels[p + down + 1] * w01 + pixels[q + down + 1] * w11;
        b += pixels[p + 2] * w00 + pixels[q + 2] * w10 + pixels[p + down + 2] * w01 + pixels[q + down + 2] * w11;
        n++;
      }
      const i = y * box.width + x;
      cover[i] = n / count; red[i] = r / count; green[i] = g / count; blue[i] = b / count;
    }
    return [cover, red, green, blue];
  }

  /** Hands and shirt, snapped to their real edges, and the soft shadow they throw on the cloth. */
  function whatIsInFront(photo, {parts, front, scale}, box) {
    if (!front) return {hides: () => 0, shadow: () => 0};
    const {window} = parts, reduce = Math.max(1, window.width / parts.width / 1.6), spread = Math.max(1, Math.floor(reduce));
    const w = Math.ceil(box.width / reduce) + 1, h = Math.ceil(box.height / reduce) + 1;
    const guide = [0, 1, 2].map(() => new Float32Array(w * h)), coarse = new Float32Array(w * h), old = new Float32Array(w * h);
    const kx = parts.width / window.width, ky = parts.height / window.height;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const px = box.x + x * reduce, py = box.y + y * reduce, i = y * w + x;
      for (let dy = 0; dy < spread; dy++) for (let dx = 0; dx < spread; dx++) {
        const row = clamp(Math.round(py - (spread - 1) / 2 + dy), 0, photo.height - 1);
        const at = (row * photo.width + clamp(Math.round(px - (spread - 1) / 2 + dx), 0, photo.width - 1)) * 4;
        for (let k = 0; k < 3; k++) guide[k][i] += photo.data[at + k] / 255;
      }
      for (let k = 0; k < 3; k++) guide[k][i] /= spread * spread;
      const read = plane => sample(plane, parts.width, parts.height, (px + .5 - window.x) * kx - .5, (py + .5 - window.y) * ky - .5);
      coarse[i] = read(front);
      old[i] = read(parts.planes[LOWER]) + read(parts.planes[LEG]);
    }
    // The model is too coarse for the tip of a shirt or the gap between its two halves.
    const mask = decideByColour(coarse, old, guide, w, h, .06 * scale / reduce, 1);
    const snapped = followEdges(guide, mask, w, h, 3.2, .0012), around = blur(mask, w, h, 1.1);
    const cast = blur(mask, w, h, .016 * scale / reduce), drop = .017 * scale / reduce;
    return {
      hides: (x, y, r, g, b) => {
        // Colour alone could still mistake a pale flower below the shirt for the shirt.
        const close = sample(around, w, h, x / reduce, y / reduce);
        return clamp(smooth(.22, .78, snapped(x / reduce, y / reduce, r, g, b)), smooth(.78, .95, close), smooth(.07, .28, close));
      },
      shadow: (x, y) => sample(cast, w, h, x / reduce, y / reduce - drop),
    };
  }

  /** Paints the lungi into a copy of the photo. */
  function paint(photo, fit, fabric) {
    const {body, scale} = fit, {width, height} = photo, split = 2;
    const light = fit.light ??= readLight(photo, fit.parts, body, fit.target);
    fit.energy ??= lightCloth(fit.drapes, fit.pose, fit.cloth, light.light, body.turn);
    const out = new Uint8ClampedArray(photo.data), box = boxAround(fit.points, photo, Math.ceil(.09 * scale) + 3);
    if (box.width < 4 || box.height < 4) return {data: out, width, height};

    const surface = rasterize(fit.points, fit.cloth, fit.energy, box, split);
    carveFolds(surface, scale * split);
    const layers = layFabric(surface, fabric, fit, box, split), {softness, grain} = readTexture(photo, box);
    // The drawing is as sharp as the photo. It already has a little softness of its own.
    const [alpha, red, green, blue] = layers.map(layer => soften(layer, box.width, box.height, Math.sqrt(softness ** 2 - .35 ** 2)));
    const front = whatIsInFront(photo, fit, box);
    const under = blur(layers[0], box.width, box.height, .02 * scale), step = Math.round(.018 * scale);
    const floor = body.centre(fit.hem).y - .03 * scale, [tr, tg, tb] = light.tint.map(value => value * light.level);
    const random = dice(1);
    let grains = 0;
    for (let y = 0; y < box.height; y++) {
      const near = smooth(0, .05 * scale, box.y + y - floor) * .45;
      for (let x = 0; x < box.width; x++) {
        const i = y * box.width + x, at = ((box.y + y) * width + box.x + x) * 4, a = alpha[i];
        let r = photo.data[at], g = photo.data[at + 1], b = photo.data[at + 2];
        const mask = a > .003 ? a * (1 - front.hides(x, y, r / 255, g / 255, b / 255)) : 0;
        if (near && a < .996 && y >= step) {
          // The hem shades the feet and the ground just below it.
          const dark = 1 - near * under[i - step * box.width] * (1 - a);
          if (dark < .995) {
            r = toScreen(toLinear[r] * dark); g = toScreen(toLinear[g] * dark); b = toScreen(toLinear[b] * dark);
          }
        }
        if (mask > .003) {
          const hidden = 1 - mask / a, shadow = front.shadow(x, y);
          const shade = light.shade(box.x + x + .5, box.y + y + .5) / a * (1 - .45 * clamp(shadow * 1.25 - hidden * .3, 0, 1));
          grains = grains * .35 + random() * 2.6;
          r = mix(r, toScreen(red[i] * tr * shade) + grain * grains, mask);
          g = mix(g, toScreen(green[i] * tg * shade) + grain * grains, mask);
          b = mix(b, toScreen(blue[i] * tb * shade) + grain * grains, mask);
        }
        out[at] = r; out[at + 1] = g; out[at + 2] = b;
      }
    }
    return {data: out, width, height};
  }

  exports.LungiPaint = {prepareFabric, paint};
})(typeof module === "object" ? module.exports : self);
