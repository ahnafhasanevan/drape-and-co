// Paints the fitted lungi into the photo: fabric, light, shadows, and what stays in front.
//
// The simulation stored how much sky each point of the cloth sees past its own folds, and which suns.
// This file reads the sun, its strength and its colour from the photo and combines the two.
(exports => {
  "use strict";
  const {
    TOP, LOWER, ARM, LEG, HEAD, OTHER, clamp, mix, smooth, median, toLinear, toScreen, levelIndex, blur, sample, valueAt, followEdges, decideByColour,
    heightAt,
  } = (typeof module === "object" ? require("./try-on-body.js") : self).LungiBody;

  // ---------------------------------------------------------------- light

  /** The mean light on a round upright limb, seen from the front, when the sun stands `side` radians from the camera. */
  const roundness = side => ((Math.PI - side) * Math.cos(side) + Math.sin(side)) / 4;

  /**
   * Light that reaches each point of the fitted cloth, split into sky and sun. Directions: x to the right,
   * y away from the camera, z up. The simulation knows which of its suns every point can see past the folds.
   */
  function lightCloth({drapes, pose, cloth, points, body, scale}, {sun, hard}) {
    const {sky, sun: seen} = drapes.shapes[pose.index], {rows, columns: wide, depth, from} = cloth, count = depth.length;
    const {heights, turns} = drapes.suns, bytes = drapes.sunBytes, facing = cloth.mirror ? -1 : 1;
    const c = Math.cos(body.turn), s = Math.sin(body.turn), turned = ([x, y, z]) => [(c * x + s * y) * facing, c * y - s * x, z];
    const back = ([x, y, z]) => [c * x * facing - s * y, s * x * facing + c * y, z], wanted = turned(sun);
    // Hard light comes from one sun and throws clear shadows. Soft light comes from many at once.
    const lamps = heights.flatMap((height, row) => Array.from({length: turns}, (_, step) => {
      const up = height * Math.PI / 180, around = step * 2 * Math.PI / turns;
      const towards = [Math.cos(up) * Math.sin(around), -Math.cos(up) * Math.cos(around), Math.sin(up)];
      const near = towards[0] * wanted[0] + towards[1] * wanted[1] + towards[2] * wanted[2];
      return {bit: row * turns + step, towards: back(towards), near};
    }));
    const nearest = Math.max(...lamps.map(lamp => lamp.near)), focus = mix(3, 900, hard ** 3);
    let total = 0;
    for (const lamp of lamps) total += lamp.share = Math.exp((lamp.near - nearest) * focus);
    const used = lamps.filter(lamp => lamp.share > .02 * total);
    const mean = used.reduce((sum, {share, towards: [x, y, z]}) => sum + share * Math.hypot(x, y) * roundness(Math.abs(Math.atan2(x, -y))) * (z > 0 ? 1 : 0), 0);
    const normal = [0, 1, 2].map(() => new Float32Array(count));
    for (let row = 0; row < rows; row++) for (let column = 0; column < wide; column++) {
      const i = row * wide + column, a = row ? i - wide : i, b = row < rows - 1 ? i + wide : i;
      // The first and the last column are the same thread at the back.
      const l = column ? i - 1 : i + wide - 2, r = column < wide - 1 ? i + 1 : i - wide + 2;
      const dx = (points.x[b] - points.x[a]) / scale, dy = depth[b] - depth[a], dz = (points.y[a] - points.y[b]) / scale;
      const ex = (points.x[r] - points.x[l]) / scale, ey = depth[r] - depth[l], ez = (points.y[l] - points.y[r]) / scale;
      const nx = dy * ez - dz * ey, ny = dz * ex - dx * ez, nz = dx * ey - dy * ex, size = facing / (Math.hypot(nx, ny, nz) || 1);
      normal[0][i] = nx * size; normal[1][i] = ny * size; normal[2][i] = nz * size;
    }
    const direct = new Float32Array(count);
    for (const {bit, share, towards: [x, y, z]} of used) {
      let lit = new Float32Array(count);
      for (let i = 0; i < count; i++) lit[i] = seen[from[i] * bytes + (bit >> 3)] >> (bit & 7) & 1;
      if (used.length < 8) lit = smoothOnCloth(lit, rows, wide);
      for (let i = 0; i < count; i++) direct[i] += share * lit[i] * Math.max(0, normal[0][i] * x + normal[1][i] * y + normal[2][i] * z);
    }
    const sunny = mix(.42, .70, hard), fromAbove = turned([0, 0, 1]), result = {sky: new Float32Array(count), sun: new Float32Array(count)};
    for (let i = 0; i < count; i++) {
      const at = from[i] * 4, open = sky[at] * drapes.sky / 127, above = sky[at + 3] * drapes.sky / 127 * fromAbove[2];
      // Light bouncing between folds keeps deep creases from turning black.
      result.sky[i] = (1 - sunny) * Math.max(.05, open + .45 * above + .25 * (1 - open));
      result.sun[i] = sunny * direct[i] / Math.max(.1 * total, mean) + .03 * (1 - open);
    }
    return result;
  }

  /** A point sees the sun or not, which gives saw-toothed shadows. This rounds them along the threads. */
  function smoothOnCloth(values, rows, wide) {
    let from = values;
    for (let pass = 0; pass < 2; pass++) {
      const across = new Float32Array(from.length), down = new Float32Array(from.length);
      for (let row = 0; row < rows; row++) for (let column = 0; column < wide; column++) {
        const i = row * wide + column, l = column ? i - 1 : i + wide - 2, r = column < wide - 1 ? i + 1 : i - wide + 2;
        across[i] = (from[l] + 2 * from[i] + from[r]) / 4;
      }
      for (let i = 0; i < from.length; i++) {
        down[i] = (across[i < wide ? i : i - wide] + 2 * across[i] + across[i + wide < from.length ? i + wide : i]) / 4;
      }
      from = down;
    }
    return from;
  }

  /**
   * Finds the sun by bare arms and shins, which are round: in hard light from the front they are bright in
   * the middle and dark at both sides, in side light on one side only, and in soft light nearly even.
   */
  function readSun(photo, parts, body) {
    const {width, height, planes, window} = parts, kx = width / window.width, ky = height / window.height, {scale} = body, found = [];
    const isSkin = (plane, x, y) => sample(plane, width, height, (x - window.x) * kx - .5, (y - window.y) * ky - .5) > .6;
    const limbs = [0, 1].flatMap(side => [
      [body.elbows[side], body.wrists[side], ARM, .09], [body.knees[side], body.ankles[side], LEG, .12], [body.hips[side], body.knees[side], LEG, .16],
    ]);
    for (const [from, to, kind, reach] of limbs) {
      const long = Math.hypot(to.x - from.x, to.y - from.y);
      if (long < .08 * scale) continue;
      const turn = to.y > from.y ? 1 : -1, ax = (to.y - from.y) / long * turn, ay = -(to.x - from.x) / long * turn, spots = [];
      for (let k = 0; k < 30; k++) {
        const share = .12 + .76 * k / 29, cx = mix(from.x, to.x, share), cy = mix(from.y, to.y, share), ends = [-1, 1].map(side => {
          let offset = 0;
          while (offset < reach * scale && isSkin(planes[kind], cx + ax * (offset + 1) * side, cy + ay * (offset + 1) * side)) offset++;
          return offset * side;
        });
        const half = (ends[1] - ends[0]) / 2, middleOf = (ends[1] + ends[0]) / 2;
        if (half < 3) continue;
        for (let offset = ends[0]; offset <= ends[1]; offset++) {
          const across = (offset - middleOf) / half, x = Math.round(cx + ax * offset), y = Math.round(cy + ay * offset);
          if (Math.abs(across) > .86 || x < 0 || y < 0 || x >= photo.width || y >= photo.height) continue;
          spots.push([across, Math.sqrt(1 - across * across), brightness(photo, (y * photo.width + x) * 4)]);
        }
      }
      if (spots.length < 90) continue;
      const [even, side, front] = fitPlane(spots), typical = even + .8 * front;
      if (typical > .004) found.push({side: side / typical, front: front / typical, weight: Math.sqrt(spots.length)});
    }
    if (!found.length) return null;
    const middleOf = key => {
      const sorted = [...found].sort((a, b) => a[key] - b[key]), half = sorted.reduce((sum, limb) => sum + limb.weight, 0) / 2;
      let sum = 0;
      return sorted.find(limb => (sum += limb.weight) >= half)[key];
    };
    return {side: middleOf("side"), front: middleOf("front"), limbs: found.length};
  }

  /** Best fit of value = a + b x + c y that is not misled by a few odd spots. */
  function fitPlane(spots) {
    let answer = [0, 0, 0], weights = spots.map(() => 1);
    for (let round = 0; round < 5; round++) {
      const m = [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]];
      spots.forEach(([x, y, value], i) => {
        const row = [1, x, y];
        for (let a = 0; a < 3; a++) {
          for (let b = 0; b < 3; b++) m[a][b] += weights[i] * row[a] * row[b];
          m[a][3] += weights[i] * row[a] * value;
        }
      });
      for (let a = 0; a < 3; a++) {
        m[a][a] += 1e-9;
        for (let b = 0; b < 3; b++) if (b !== a) {
          const share = m[b][a] / m[a][a];
          for (let k = a; k < 4; k++) m[b][k] -= share * m[a][k];
        }
      }
      answer = m.map((row, a) => row[3] / row[a]);
      const errors = spots.map(([x, y, value]) => Math.abs(answer[0] + answer[1] * x + answer[2] * y - value)), usual = 1.2 * median(errors) + 1e-5;
      weights = errors.map(error => 1 / Math.sqrt(1 + (error / usual) ** 2));
    }
    return answer;
  }

  const brightness = ({data}, at) => .2126 * toLinear[data[at]] + .7152 * toLinear[data[at + 1]] + .0722 * toLinear[data[at + 2]];

  /** Reads the sun, the brightness, the colour of the light and passing shadows from the photo. */
  function readLight(photo, parts, body, target) {
    const area = parts?.window ?? {x: 0, y: 0, width: photo.width, height: photo.height};
    const x0 = Math.max(0, Math.floor(area.x - .3 * area.width)), x1 = Math.min(photo.width, area.x + 1.3 * area.width);
    const y0 = Math.max(0, Math.floor(area.y + .15 * area.height)), y1 = Math.min(photo.height, area.y + area.height);
    const around = [], white = [0, 0, 0];
    let pale = 0;
    for (let y = y0; y < y1; y += 4) for (let x = x0; x < x1; x += 4) around.push(brightness(photo, (y * photo.width + x) * 4));
    const usual = around.length ? median(around) : .2, mean = around.reduce((sum, value) => sum + value, 0) / Math.max(1, around.length);
    // The colour of the light shows on pale grey things. Sand, grass and sky have a colour of their own.
    for (let y = y0; y < y1; y += 4) for (let x = x0; x < x1; x += 4) {
      const at = (y * photo.width + x) * 4, rgb = [0, 1, 2].map(k => toLinear[photo.data[at + k]]), most = Math.max(...rgb);
      if (most < usual || most > .97 || most - Math.min(...rgb) > .3 * most) continue;
      rgb.forEach((value, k) => { white[k] += value / most; });
      pale++;
    }
    const grey = (white[0] + white[1] + white[2]) / 3;
    const tint = pale > .04 * around.length ? white.map(value => clamp((value / grey) ** .5, .93, 1.07)) : [1, 1, 1];
    const {skin, slope, shade} = parts ? readShadows(photo, parts, body, target) : {skin: [], slope: 0, shade: () => 1};
    // The surroundings tell how bright the light is. Skin has a smaller say, because it comes in all shades:
    // two people in the same light must get the same lungi. It only helps in front of white or black walls.
    const cues = [[clamp(Math.log((mean + .01) / .27), -1, .75), .5], [0, .2]];
    if (skin.length > 40) cues.push([Math.log((median(skin) + .005) / .2), .3]);
    const level = Math.exp(clamp(cues.reduce((sum, [value, share]) => sum + value * share, 0) / cues.reduce((sum, cue) => sum + cue[1], 0), -1.2, .62));

    const seen = parts && body.elbows ? readSun(photo, parts, body) : null;
    const hard = seen ? smooth(.45, 1.9, Math.hypot(seen.side, Math.max(0, seen.front))) : .4;
    const side = seen ? Math.atan2(seen.side, Math.max(.35, seen.front)) : Math.atan(slope * 1.5);
    // Folds hardly show when the light comes straight from the camera, so it always comes a little from one side.
    const least = mix(.55, .28, hard), angle = (side < 0 ? -1 : 1) * clamp(Math.abs(side) * 1.2, least, 1.05), up = 50 * Math.PI / 180;
    const sun = [Math.sin(angle) * Math.cos(up), -Math.cos(angle) * Math.cos(up), Math.sin(up)];
    return {sun, hard, tint, level, shade};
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
        if (planes[ARM][i] > .8) skin.push(bright[i]);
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
  function rasterize(points, cloth, {sky, sun}, box, split) {
    const width = box.width * split, height = box.height * split, size = width * height;
    const near = new Float32Array(size).fill(Infinity), u = new Float32Array(size), v = new Float32Array(size), e = new Float32Array(size), direct = new Float32Array(size);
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
          const lit = (sun[a] * shareA + sun[b] * shareB + sun[c] * shareC) * dim;
          e[at] = (sky[a] * shareA + sky[b] * shareB + sky[c] * shareC) * dim + lit;
          direct[at] = lit / Math.max(1e-4, e[at]);
        }
      }
    };
    for (let row = 0; row + 1 < rows; row++) for (let column = 0; column + 1 < columns; column++) {
      const a = row * columns + column, b = a + columns;
      triangle(a, b, b + 1);
      triangle(a, b + 1, a + 1);
    }
    return {near, u, v, e, direct, width, height};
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
    const cover = new Float32Array(size), red = new Float32Array(size), green = new Float32Array(size), blue = new Float32Array(size), direct = new Float32Array(size);
    for (let y = 0; y < box.height; y++) for (let x = 0; x < box.width; x++) {
      let r = 0, g = 0, b = 0, n = 0, sunny = 0;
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
        sunny += surface.direct[at];
        n++;
      }
      const i = y * box.width + x;
      cover[i] = n / count; red[i] = r / count; green[i] = g / count; blue[i] = b / count; direct[i] = n ? sunny / n : 0;
    }
    return {layers: [cover, red, green, blue], direct};
  }

  /** Hands and shirt, snapped to their real edges, and the soft shadow they throw on the cloth. */
  function whatIsInFront(photo, {parts, front, body, scale}, box, {sun, hard}) {
    if (!front) return {hides: () => 0, shadow: () => 0, touch: () => 0, own: (x, y, k, value) => value};
    const {window} = parts, reduce = Math.max(1, window.width / parts.width / 1.6), spread = Math.max(1, Math.floor(reduce));
    const w = Math.ceil(box.width / reduce) + 1, h = Math.ceil(box.height / reduce) + 1;
    const guide = [0, 1, 2].map(() => new Float32Array(w * h)), shirt = new Float32Array(w * h), hands = new Float32Array(w * h);
    const old = new Float32Array(w * h), beside = new Float32Array(w * h);
    const kx = parts.width / window.width, ky = parts.height / window.height;
    const at = (plane, px, py) => sample(plane, parts.width, parts.height, (px + .5 - window.x) * kx - .5, (py + .5 - window.y) * ky - .5);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const px = box.x + x * reduce, py = box.y + y * reduce, i = y * w + x;
      for (let dy = 0; dy < spread; dy++) for (let dx = 0; dx < spread; dx++) {
        const row = clamp(Math.round(py - (spread - 1) / 2 + dy), 0, photo.height - 1);
        const from = (row * photo.width + clamp(Math.round(px - (spread - 1) / 2 + dx), 0, photo.width - 1)) * 4;
        for (let k = 0; k < 3; k++) guide[k][i] += photo.data[from + k] / 255;
      }
      for (let k = 0; k < 3; k++) guide[k][i] /= spread * spread;
      const inFront = at(front, px, py), leg = at(parts.planes[LEG], px, py), top = at(parts.planes[TOP], px, py);
      const skin = at(parts.planes[ARM], px, py) + leg, thing = top + at(parts.planes[HEAD], px, py) + at(parts.planes[OTHER], px, py);
      hands[i] = inFront * smooth(.35, .65, skin / (skin + thing + .01));
      shirt[i] = inFront - hands[i];
      old[i] = at(parts.planes[LOWER], px, py) + leg;
      beside[i] = Math.max(0, 1 - inFront - top);
    }
    // The model is too coarse for the tip of a shirt, the gap between its two halves, or single fingers.
    // Skin and shirt are compared with the old clothes one by one, since there is much more shirt than skin.
    const sharpShirt = decideByColour(shirt, old, guide, w, h, .06 * scale / reduce, 1);
    const sharpHands = decideByColour(hands, beside, guide, w, h, .035 * scale / reduce, 1.6, .7);
    // Next to the shirt a gap beside the arm shows the background. Only below the shirt it shows the lungi.
    const besideShirt = Array.from({length: h}, (_, y) => {
      const centre = body.centre(heightAt(body, box.y + y * reduce));
      return smooth(.45, .55, [-.06, 0, .06].reduce((sum, offset) => sum + at(parts.planes[TOP], centre.x + offset * scale, centre.y) / 3, 0));
    });
    const mask = sharpShirt.map((value, i) => {
      const hand = Math.max(sharpHands[i], smooth(.25, .5, hands[i]) * besideShirt[Math.floor(i / w)]);
      return Math.min(1, value + hand);
    });
    const snapped = followEdges(guide, mask, w, h, 3.2, .0012), around = blur(mask, w, h, 1.1);
    // A shirt or hand is about three centimetres in front of the cloth, so its shadow falls a little aside and lower.
    const apart = .03 * scale / reduce / Math.max(.3, -sun[1]), aside = -sun[0] * apart, lower = sun[2] * apart;
    const cast = blur(mask, w, h, mix(.013, .003, hard) * scale / reduce), contact = blur(mask, w, h, .012 * scale / reduce);
    // At a soft edge the photo still holds some of the old clothes. The colour further inside is clean.
    const inner = mask.map(value => smooth(.6, .98, value) + 1e-6), weight = blur(inner, w, h, 1.7);
    const clean = guide.map(plane => blur(plane.map((value, i) => value * inner[i]), w, h, 1.7).map((value, i) => value / weight[i]));
    return {
      hides: (x, y, r, g, b) => {
        // Colour alone could still mistake a pale flower below the shirt for the shirt.
        const close = sample(around, w, h, x / reduce, y / reduce);
        return clamp(smooth(.30, .85, snapped(x / reduce, y / reduce, r, g, b)), smooth(.80, .96, close), smooth(.10, .32, close));
      },
      own: (x, y, k, value, share) => mix(value, sample(clean[k], w, h, x / reduce, y / reduce) * 255, share),
      shadow: (x, y) => smooth(.2, .8, sample(cast, w, h, x / reduce - aside, y / reduce - lower)),
      touch: (x, y) => sample(contact, w, h, x / reduce, y / reduce - .008 * scale / reduce),
    };
  }

  /** Very bright cloth keeps its pattern, as in a phone photo, instead of turning into a white spot. */
  const tone = value => toScreen(value < .5 ? value : .5 + .5 * (1 - Math.exp((.5 - value) / .5)));

  /** Paints the lungi into a copy of the photo. */
  function paint(photo, fit, fabric) {
    const {body, scale} = fit, {width, height} = photo, split = 2;
    const light = fit.light ??= readLight(photo, fit.parts, body, fit.target);
    fit.energy ??= lightCloth(fit, light);
    const out = new Uint8ClampedArray(photo.data), box = boxAround(fit.points, photo, Math.ceil(.09 * scale) + 3);
    if (box.width < 4 || box.height < 4) return {data: out, width, height};

    const surface = rasterize(fit.points, fit.cloth, fit.energy, box, split);
    const {layers, direct} = layFabric(surface, fabric, fit, box, split), {softness, grain} = readTexture(photo, box);
    // The drawing is as sharp as the photo. It already has a little softness of its own.
    const [alpha, red, green, blue] = layers.map(layer => soften(layer, box.width, box.height, Math.sqrt(softness ** 2 - .35 ** 2)));
    const front = whatIsInFront(photo, fit, box, light);
    const under = blur(layers[0], box.width, box.height, .02 * scale), step = Math.round(.018 * scale);
    const floor = Math.min(...[-.12, 0, .12].map(offset => body.centre(fit.hem(offset * scale)).y)) - .03 * scale, [tr, tg, tb] = light.tint.map(value => value * light.level);
    const random = dice(1);
    let grains = 0;
    for (let y = 0; y < box.height; y++) {
      const near = smooth(0, .05 * scale, box.y + y - floor) * .45;
      for (let x = 0; x < box.width; x++) {
        const i = y * box.width + x, at = ((box.y + y) * width + box.x + x) * 4, a = alpha[i];
        let r = photo.data[at], g = photo.data[at + 1], b = photo.data[at + 2];
        const hidden = a > .003 ? front.hides(x, y, r / 255, g / 255, b / 255) : 0, mask = a * (1 - hidden);
        if (near && a < .996 && y >= step) {
          // The hem shades the feet and the ground just below it.
          const dark = 1 - near * under[i - step * box.width] * (1 - a);
          if (dark < .995) {
            r = toScreen(toLinear[r] * dark); g = toScreen(toLinear[g] * dark); b = toScreen(toLinear[b] * dark);
          }
        }
        if (mask > .003) {
          const shade = light.shade(box.x + x + .5, box.y + y + .5) / a
            * (1 - .92 * direct[i] * front.shadow(x, y)) * (1 - .30 * front.touch(x, y));
          grains = grains * .35 + random() * 2.6;
          // Only where shirt and lungi really mix. A trace of lungi is not worth touching the photo for.
          const mixed = hidden > .01 ? smooth(.08, .3, mask) * smooth(1, .75, hidden) : 0;
          if (mixed) { r = front.own(x, y, 0, r, mixed); g = front.own(x, y, 1, g, mixed); b = front.own(x, y, 2, b, mixed); }
          r = mix(r, tone(red[i] * tr * shade) + grain * grains, mask);
          g = mix(g, tone(green[i] * tg * shade) + grain * grains, mask);
          b = mix(b, tone(blue[i] * tb * shade) + grain * grains, mask);
        }
        out[at] = r; out[at + 1] = g; out[at + 2] = b;
      }
    }
    return {data: out, width, height};
  }

  exports.LungiPaint = {prepareFabric, paint};
})(typeof module === "object" ? module.exports : self);
