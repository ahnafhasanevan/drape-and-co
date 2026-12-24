// Reads the body in a photo: where each height of it lies, how large a metre is, which way it turns.
// Also holds the small picture tools that the other try-on scripts share. Nothing here needs a browser,
// so the same code can be run and checked in Node.
(exports => {
  "use strict";

  // What the parts model says about each pixel.
  const BACKGROUND = 0, TOP = 1, LOWER = 2, ARM = 3, LEG = 4, FOOT = 5, HEAD = 6, OTHER = 7;
  const CLASSES = 8;

  // Heights on the simulated body, in metres above the floor.
  const ANKLE = .09, KNEE = .49, HIP = .90, WAIST = 1.03, SHOULDER = 1.40;
  const CAMERA_HEIGHT = 1.3;
  // The outline of the cloth is kept as one number per centimetre, from 1.26 m down to -0.03 m.
  const HIGHEST = 1.26, STEP = .01, LEVELS = 130;
  const levelHeight = index => HIGHEST - index * STEP;
  const levelIndex = height => (HIGHEST - height) / STEP;

  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
  const mix = (a, b, share) => a + (b - a) * share;
  const smooth = (from, to, value) => {
    const share = clamp((value - from) / (to - from), 0, 1);
    return share * share * (3 - 2 * share);
  };
  const middle = (a, b) => ({x: (a.x + b.x) / 2, y: (a.y + b.y) / 2});
  const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const median = values => {
    if (!values.length) return NaN;
    const sorted = [...values].sort((a, b) => a - b);
    return sorted[sorted.length >> 1];
  };
  const toLinear = new Float32Array(256).map((_, value) => {
    const share = value / 255;
    return share <= .04045 ? share / 12.92 : ((share + .055) / 1.055) ** 2.4;
  });
  const toScreen = value => {
    if (value <= 0) return 0;
    if (value >= 1) return 255;
    return 255 * (value <= .0031308 ? value * 12.92 : 1.055 * value ** (1 / 2.4) - .055);
  };

  // ---------------------------------------------------------------- small image tools

  /** Three box blurs, close to a Gaussian of the given sigma. */
  function blur(source, width, height, sigmaX, sigmaY = sigmaX) {
    let from = Float32Array.from(source);
    let to = new Float32Array(from.length);
    const radii = sigma => {
      const ideal = Math.sqrt(4 * sigma * sigma + 1);
      let low = Math.floor(ideal);
      if (low % 2 === 0) low--;
      const count = Math.round((12 * sigma * sigma - 3 * low * low - 12 * low - 9) / (-4 * low - 4));
      return [0, 1, 2].map(pass => ((pass < count ? low : low + 2) - 1) / 2);
    };
    const run = (radius, lines, length, lineStep, step) => {
      if (radius < 1) return;
      const scale = 1 / (2 * radius + 1);
      for (let line = 0; line < lines; line++) {
        const start = line * lineStep;
        const last = start + (length - 1) * step;
        let sum = from[start] * (radius + 1);
        for (let k = 1; k <= radius; k++) sum += from[Math.min(last, start + k * step)];
        for (let k = 0; k < length; k++) {
          const at = start + k * step;
          to[at] = sum * scale;
          sum += from[Math.min(last, at + (radius + 1) * step)] - from[Math.max(start, at - radius * step)];
        }
      }
      [from, to] = [to, from];
    };
    if (sigmaX > .3) for (const radius of radii(sigmaX)) run(radius, height, width, width, 1);
    if (sigmaY > .3) for (const radius of radii(sigmaY)) run(radius, width, height, 1, width);
    return from;
  }

  /** Copies a rectangle of a photo at another size. It may reach outside the photo, where the edge repeats. */
  function resample(photo, area, width, height) {
    const {data} = photo, out = new Uint8ClampedArray(width * height * 4);
    const plan = (start, length, count, limit) => Array.from({length: count}, (_, index) => {
      const step = length / count, wide = Math.max(1, step), centre = start + (index + .5) * step;
      const from = centre - wide / 2, to = centre + wide / 2, at = [], share = [];
      if (step <= 1) {
        const left = Math.floor(centre - .5), rest = centre - .5 - left;
        at.push(left, left + 1); share.push(1 - rest, rest);
      } else {
        for (let k = Math.floor(from); k < to; k++) { at.push(k); share.push((Math.min(to, k + 1) - Math.max(from, k)) / wide); }
      }
      return {at: at.map(k => clamp(k, 0, limit - 1)), share};
    });
    const columns = plan(area.x, area.width, width, photo.width), rows = plan(area.y, area.height, height, photo.height);
    const line = new Float32Array(width * 3);
    rows.forEach((row, y) => {
      line.fill(0);
      row.at.forEach((sourceY, k) => {
        const weight = row.share[k];
        if (!weight) return;
        for (let x = 0; x < width; x++) {
          const {at, share} = columns[x];
          for (let j = 0; j < at.length; j++) {
            const i = (sourceY * photo.width + at[j]) * 4, w = weight * share[j];
            line[x * 3] += data[i] * w; line[x * 3 + 1] += data[i + 1] * w; line[x * 3 + 2] += data[i + 2] * w;
          }
        }
      });
      for (let x = 0; x < width; x++) {
        const i = (y * width + x) * 4;
        out[i] = line[x * 3]; out[i + 1] = line[x * 3 + 1]; out[i + 2] = line[x * 3 + 2]; out[i + 3] = 255;
      }
    });
    return {data: out, width, height};
  }

  /** Reads a small map at a fractional position, holding the edge values outside it. */
  function sample(map, width, height, x, y) {
    x = clamp(x, 0, width - 1);
    y = clamp(y, 0, height - 1);
    const left = Math.min(width - 2, x | 0);
    const top = Math.min(height - 2, y | 0);
    const a = x - left, b = y - top, at = top * width + left;
    return (map[at] * (1 - a) + map[at + 1] * a) * (1 - b) + (map[at + width] * (1 - a) + map[at + width + 1] * a) * b;
  }

  /** Reads a list of numbers between two places. */
  function valueAt(values, place) {
    const at = clamp(place, 0, values.length - 1), low = Math.min(values.length - 2, at | 0);
    return mix(values[low], values[low + 1], at - low);
  }

  /**
   * Snaps a soft mask to the edges of the photo (a colour guided filter). It works on a reduced copy and
   * returns the mask as a function of position and full-size colour, which keeps fine edges sharp.
   */
  function followEdges(guide, mask, width, height, radius, tolerance) {
    const size = width * height;
    const mean = values => blur(values, width, height, radius);
    const times = (a, b) => {
      const out = new Float32Array(size);
      for (let i = 0; i < size; i++) out[i] = a[i] * b[i];
      return out;
    };
    const [r, g, b] = guide;
    const mr = mean(r), mg = mean(g), mb = mean(b), mp = mean(mask);
    const rr = mean(times(r, r)), rg = mean(times(r, g)), rb = mean(times(r, b));
    const gg = mean(times(g, g)), gb = mean(times(g, b)), bb = mean(times(b, b));
    const pr = mean(times(r, mask)), pg = mean(times(g, mask)), pb = mean(times(b, mask));
    const ar = new Float32Array(size), ag = new Float32Array(size), ab = new Float32Array(size), c = new Float32Array(size);
    for (let i = 0; i < size; i++) {
      const a11 = rr[i] - mr[i] * mr[i] + tolerance, a12 = rg[i] - mr[i] * mg[i], a13 = rb[i] - mr[i] * mb[i];
      const a22 = gg[i] - mg[i] * mg[i] + tolerance, a23 = gb[i] - mg[i] * mb[i], a33 = bb[i] - mb[i] * mb[i] + tolerance;
      const c1 = pr[i] - mr[i] * mp[i], c2 = pg[i] - mg[i] * mp[i], c3 = pb[i] - mb[i] * mp[i];
      const i11 = a22 * a33 - a23 * a23, i12 = a13 * a23 - a12 * a33, i13 = a12 * a23 - a13 * a22;
      const i22 = a11 * a33 - a13 * a13, i23 = a12 * a13 - a11 * a23, i33 = a11 * a22 - a12 * a12;
      const scale = 1 / (a11 * i11 + a12 * i12 + a13 * i13);
      ar[i] = (i11 * c1 + i12 * c2 + i13 * c3) * scale;
      ag[i] = (i12 * c1 + i22 * c2 + i23 * c3) * scale;
      ab[i] = (i13 * c1 + i23 * c2 + i33 * c3) * scale;
      c[i] = mp[i] - ar[i] * mr[i] - ag[i] * mg[i] - ab[i] * mb[i];
    }
    const sr = mean(ar), sg = mean(ag), sb = mean(ab), sc = mean(c);
    return (x, y, red, green, blue) => clamp(
      sample(sr, width, height, x, y) * red + sample(sg, width, height, x, y) * green
      + sample(sb, width, height, x, y) * blue + sample(sc, width, height, x, y), 0, 1);
  }

  /**
   * Corrects the edge of an area by colour. The parts model is coarse and not always sure, so near the
   * edge the colours of the area and of what lies beside it decide, as far as they differ.
   * Both maps go from 0 to 1. The guide holds the red, green and blue of the photo, also from 0 to 1.
   * `clear` is the share of known pixels that colour must tell apart correctly before it is trusted.
   */
  function decideByColour(area, beside, guide, width, height, reach, strength, clear = .6) {
    // Colours are sorted by brightness and tint. Pale tints are kept apart finely, because clothes are often pale.
    const LIGHT = 10, TINT = 22, BINS = LIGHT * TINT * TINT, size = width * height;
    const tint = value => clamp((Math.sign(value) * Math.sqrt(Math.abs(value)) * .62 + .5) * TINT | 0, 0, TINT - 1);
    const near = blur(area, width, height, reach), bins = new Uint16Array(size);
    const counts = [new Float32Array(BINS), new Float32Array(BINS)], known = [[], []];
    for (let i = 0; i < size; i++) {
      const r = guide[0][i], g = guide[1][i], b = guide[2][i];
      bins[i] = (Math.min(LIGHT - 1, (r + 2 * g + b) / 4 * LIGHT | 0) * TINT + tint(r - g)) * TINT + tint(b - g);
      const kind = area[i] > .9 ? 0 : area[i] < .1 && beside[i] > .9 ? 1 : -1;
      if (kind < 0 || near[i] < .002 || near[i] > .998) continue;
      counts[kind][bins[i]]++;
      known[kind].push(bins[i]);
    }
    if (Math.min(known[0].length, known[1].length) < 150) return area;
    const [inArea, nextToIt] = counts.map((values, kind) => {
      let soft = values;
      for (const [step, length] of [[1, TINT], [TINT, TINT], [TINT * TINT, LIGHT]]) {
        soft = soft.map((value, i) => {
          const place = Math.floor(i / step) % length;
          return value / 2 + (place ? soft[i - step] : value) / 4 + (place < length - 1 ? soft[i + step] : value) / 4;
        });
      }
      return soft.map(value => value / known[kind].length + .0004);
    });
    const evidence = inArea.map((value, bin) => Math.log(value / nextToIt[bin]));
    // Two garments in the same colours, like a uniform, cannot be told apart this way.
    const right = known.map((places, kind) => places.filter(bin => evidence[bin] > 0 === !kind).length / places.length);
    const trust = strength * smooth(clear, clear + .25, Math.min(...right));
    const guess = blur(area.map((value, i) => {
      const doubt = 1 - smooth(.88, .98, Math.abs(2 * near[i] - 1)), colour = evidence[bins[i]] * trust;
      // Only what belongs to one of the two can join the area. A wall in the colour of a shirt is still a wall.
      const possible = colour > 0 ? smooth(.1, .4, area[i] + beside[i]) : 1;
      return Math.log(clamp(value, .03, .97) / clamp(1 - value, .03, .97)) + doubt * colour * possible;
    }), width, height, .7);
    // A change must hang together with what is surely inside, or surely outside. Loose specks are only pattern.
    const seen = new Uint8Array(size), out = guess.map(value => 1 / (1 + Math.exp(-2.5 * value)));
    for (let start = 0; start < size; start++) {
      if (seen[start]) continue;
      const inside = guess[start] > 0, patch = [start];
      let sure = 0;
      seen[start] = 1;
      for (let k = 0; k < patch.length; k++) {
        const i = patch[k], x = i % width;
        if (inside ? area[i] > .9 : area[i] < .1) sure++;
        for (const next of [i - width, i + width, x ? i - 1 : -1, x < width - 1 ? i + 1 : -1]) {
          if (next >= 0 && next < size && !seen[next] && guess[next] > 0 === inside) { seen[next] = 1; patch.push(next); }
        }
      }
      if (sure < Math.min(60, patch.length * .2)) for (const i of patch) out[i] = area[i];
    }
    return out;
  }

  // ---------------------------------------------------------------- the simulated cloth

  /** Opens lungi-drapes.bin: the same cloth in several poses, with the sky and the suns that reach every point. */
  function readDrapes(buffer) {
    const headerLength = new DataView(buffer).getUint32(0, true);
    const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, headerLength)));
    const {rows, columns, poses, suns} = header, count = rows * columns;
    const sunBytes = Math.ceil(suns.heights.length * suns.turns / 8);
    let offset = 4 + headerLength;
    const take = (Kind, length) => {
      const bytes = length * Kind.BYTES_PER_ELEMENT, view = new Kind(buffer.slice(offset, offset + bytes));
      offset += bytes;
      return view;
    };
    const shapes = poses.map(() => ({
      positions: take(Int16Array, count * 3), sky: take(Int8Array, count * 4), sun: take(Uint8Array, count * sunBytes),
    }));
    return {...header, sunBytes, shapes};
  }

  // ---------------------------------------------------------------- the person

  /** A smooth curve through points that never overshoots between them. */
  function curveThrough(knots) {
    const count = knots.length;
    const slopes = ["x", "y"].map(axis => {
      const step = [];
      for (let i = 0; i + 1 < count; i++) step.push((knots[i + 1][axis] - knots[i][axis]) / (knots[i + 1].h - knots[i].h));
      return knots.map((_, i) => {
        if (i === 0) return step[0];
        if (i === count - 1) return step[count - 2];
        return step[i - 1] * step[i] <= 0 ? 0 : 2 * step[i - 1] * step[i] / (step[i - 1] + step[i]);
      });
    });
    return height => {
      let i = 0;
      while (i < count - 2 && height > knots[i + 1].h) i++;
      const a = knots[i], b = knots[i + 1], span = b.h - a.h, t = (height - a.h) / span;
      const at = ["x", "y"].map((axis, k) => {
        if (t <= 0) return a[axis] + slopes[k][i] * (height - a.h);
        if (t >= 1) return b[axis] + slopes[k][i + 1] * (height - b.h);
        const t2 = t * t, t3 = t2 * t;
        return (2 * t3 - 3 * t2 + 1) * a[axis] + (t3 - 2 * t2 + t) * span * slopes[k][i]
          + (3 * t2 - 2 * t3) * b[axis] + (t3 - t2) * span * slopes[k][i + 1];
      });
      return {x: at[0], y: at[1]};
    };
  }

  /** 1 when a thigh points straight down, as in standing. Around 0 when somebody sits. */
  function thighsDown(world) {
    return Math.max(...[23, 24].map(side => {
      const hip = world[side], knee = world[side + 2];
      return (knee.y - hip.y) / Math.max(1e-6, Math.hypot(knee.x - hip.x, knee.y - hip.y, knee.z - hip.z));
    }));
  }

  /** Turns pose landmarks into a body frame: where each height of the body is, and how big a metre is. */
  function readBody(pose, world, width, height) {
    const point = index => ({x: pose[index].x * width, y: pose[index].y * height, seen: pose[index].visibility ?? 1});
    const shoulders = [point(11), point(12)], hips = [point(23), point(24)];
    const knees = [point(25), point(26)], ankles = [point(27), point(28)];
    const shoulder = middle(...shoulders), hip = middle(...hips);
    const torso = distance(shoulder, hip);
    if (torso < 12 || hip.y - shoulder.y < torso * .6) return null;
    if (world && thighsDown(world) < .6) return null;

    // Near the frame edge the legs are a guess. Keep them within human proportions of the torso.
    const longest = Math.max(...[0, 1].map(side => distance(hips[side], knees[side]) + distance(knees[side], ankles[side])));
    let knee = middle(...knees), ankle = middle(...ankles);
    const inFrame = ankle.y < height * 1.02 && Math.min(ankles[0].seen, ankles[1].seen) > .25;
    if (knee.y - hip.y < torso * .45 || longest < torso * .95) {
      if (inFrame) return null;                         // sitting or crouching
      knee = {x: hip.x, y: hip.y + torso * .82};
      ankle = {x: hip.x, y: hip.y + torso * 1.62};
    }
    const legScale = longest / (HIP - ANKLE), torsoScale = torso / (SHOULDER - HIP);
    const scale = inFrame ? mix(legScale, torsoScale, .4) : mix(legScale, torsoScale, .75);
    const lift = (WAIST - HIP) / (SHOULDER - HIP);
    const waist = {x: mix(hip.x, shoulder.x, lift), y: mix(hip.y, shoulder.y, lift)};
    const centre = curveThrough([
      {h: ANKLE, ...ankle}, {h: KNEE, ...knee}, {h: HIP, ...hip}, {h: WAIST, ...waist}, {h: SHOULDER, ...shoulder},
    ]);

    // Turning: the hip and shoulder lines in the model's 3D estimate. Zero faces the camera.
    let turn = 0;
    if (world) {
      const across = (left, right, share) => ({
        x: (world[left].x - world[right].x) * share, z: (world[left].z - world[right].z) * share,
      });
      const a = across(23, 24, 1), b = across(11, 12, .7);
      turn = Math.atan2(a.z + b.z, a.x + b.x);
      const size = Math.abs(turn) > Math.PI / 2 ? Math.PI - Math.abs(turn) : Math.abs(turn);
      const calm = size * smooth(.10, .42, size);       // small angles are mostly noise
      turn = Math.sign(turn || 1) * (Math.abs(turn) > Math.PI / 2 ? Math.PI - calm : calm);
    }
    // Feet relative to the way the body faces.
    let stance = Math.abs(ankles[0].x - ankles[1].x) / scale, stride = 0;
    if (world) {
      const dx = world[27].x - world[28].x, dz = world[27].z - world[28].z;
      const c = Math.cos(turn), s = Math.sin(turn);
      const side = clamp(Math.abs(Math.cos(turn)), 0, 1);
      stance = mix(Math.abs(dx * c + dz * s), Math.abs(ankles[0].x - ankles[1].x) / scale, side * side);
      stride = -(-dx * s + dz * c);                      // positive: the wearer's left foot is forward
    }
    const lean = Math.atan2(ankle.x - waist.x, ankle.y - waist.y);
    const tilt = clamp(-lean * .6, -.2, .2);
    return {
      shoulder, hip, hips, knees, ankles, shoulders, torso, scale, centre, turn, stance, stride, inFrame,
      elbows: [point(13), point(14)], wrists: [point(15), point(16)], hands: [[17, 19, 21].map(point), [18, 20, 22].map(point)],
      across: {x: Math.cos(tilt), y: Math.sin(tilt)},
    };
  }

  /** The body height that lies at a row of the photo. */
  function heightAt(body, y) {
    let low = -.35, high = 1.5;
    for (let i = 0; i < 18; i++) {
      const guess = (low + high) / 2;
      if (body.centre(guess).y > y) low = guess; else high = guess;
    }
    return (low + high) / 2;
  }

  /**
   * Photos cut off at the neck show no face, which the pose model needs. This reads the body from the
   * clothes instead, and returns it in the same form as pose landmarks. Null when there is no such body.
   */
  function poseFromClothes({planes, window, width: across, height: down}, width, height) {
    const kx = window.width / across, ky = window.height / down, size = across * down;
    const inside = i => {
      const x = window.x + (i % across + .5) * kx, y = window.y + (Math.floor(i / across) + .5) * ky;
      return x > 0 && y > 0 && x < width && y < height;
    };
    const legs = new Uint8Array(size), seen = new Uint8Array(size);
    for (let i = 0; i < size; i++) legs[i] = planes[LOWER][i] + planes[LEG][i] + planes[FOOT][i] > .5 && inside(i) ? 1 : 0;
    let body = [];
    for (let i = 0; i < size; i++) {
      if (!legs[i] || seen[i]) continue;
      const patch = [], stack = [i];
      seen[i] = 1;
      while (stack.length) {
        const at = stack.pop(), x = at % across;
        patch.push(at);
        for (const next of [at - across, at + across, x ? at - 1 : -1, x < across - 1 ? at + 1 : -1]) {
          if (next >= 0 && next < size && legs[next] && !seen[next]) { seen[next] = 1; stack.push(next); }
        }
      }
      if (patch.length > body.length) body = patch;
    }
    if (body.length < size * .02) return null;
    const rows = new Map();
    let feet = 0;
    for (const at of body) {
      const x = at % across, y = Math.floor(at / across), row = rows.get(y) || {left: x, right: x, count: 0};
      rows.set(y, {left: Math.min(row.left, x), right: Math.max(row.right, x), count: row.count + 1});
      if (planes[FOOT][at] > .5) feet++;
    }
    const levels = [...rows.keys()].sort((a, b) => a - b), widest = Math.max(...levels.slice(0, 60).map(y => rows.get(y).count));
    const top = levels.find(y => rows.get(y).count > widest * .55), bottom = levels[levels.length - 1];
    // This is only for photos that cut off the head. There the shirt reaches the upper edge of the photo
    // and the person is large. Anything else is a body that the model imagined.
    let shirt = 0, highest = top;
    for (let i = 0; i < top * across; i++) {
      if (planes[TOP][i] + planes[ARM][i] < .5 || !inside(i)) continue;
      shirt++;
      highest = Math.min(highest, Math.floor(i / across));
    }
    if (window.y + highest * ky > .1 * height || shirt < body.length * .2) return null;
    if ((shirt + body.length) * kx * ky < .12 * width * height) return null;
    const hipRows = levels.filter(y => y >= top && y <= top + widest * kx / ky * .8);
    const hipWidth = median(hipRows.map(y => rows.get(y).right - rows.get(y).left + 1)) * kx;
    const waist = window.y + top * ky, floor = window.y + (bottom + 1) * ky, standing = feet > 12 && floor < height * .99;
    let metre = hipWidth / .385;
    if (standing) metre = mix(metre, (floor - waist) / .97, .65);
    const middleAt = y => {
      const near = levels.filter(level => Math.abs(window.y + (level + .5) * ky - y) < .03 * metre);
      return near.length ? window.x + median(near.map(level => (rows.get(level).left + rows.get(level).right + 1) / 2)) * kx : NaN;
    };
    const hipY = waist + .06 * metre, hipX = middleAt(hipY + .04 * metre);
    if (Number.isNaN(hipX)) return null;
    const centreAt = y => { const x = middleAt(y); return Number.isNaN(x) || y > height ? hipX : x; };
    const kneeY = hipY + (HIP - KNEE) * metre, ankleY = standing ? floor - ANKLE * metre * .7 : hipY + (HIP - ANKLE) * metre;
    const shin = rows.get(Math.round((ankleY - .08 * metre - window.y) / ky));
    const spread = standing && shin ? clamp((shin.right - shin.left) * kx / 2 - .06 * metre, .06 * metre, .32 * metre) : .11 * metre;
    const point = (x, y, visibility = .9) => ({x: x / width, y: y / height, z: 0, visibility});
    const points = Array.from({length: 33}, () => point(hipX, hipY - .75 * metre));
    const pair = (index, half, y, x, visibility) => { points[index] = point(x + half, y, visibility); points[index + 1] = point(x - half, y, visibility); };
    pair(11, .18 * metre, hipY - .5 * metre, hipX);
    pair(13, .27 * metre, hipY - .24 * metre, hipX);
    pair(15, .28 * metre, hipY + .01 * metre, hipX);
    for (const finger of [17, 19, 21]) pair(finger, .27 * metre, hipY + .1 * metre, hipX);
    pair(23, .10 * metre, hipY, hipX);
    pair(25, mix(.10 * metre, spread, .5), kneeY, centreAt(kneeY));
    pair(27, spread, ankleY, centreAt(ankleY - .06 * metre), standing ? .9 : .1);
    for (const sole of [29, 31]) pair(sole, spread, ankleY + .07 * metre, centreAt(ankleY - .06 * metre), standing ? .9 : .1);
    return points;
  }

  /** The part of the photo the parts model looks at: shoulders to below the feet, 2:3. */
  function partsWindow(pose, width, height) {
    const at = index => [pose[index].x * width, pose[index].y * height];
    const shoulder = [(at(11)[0] + at(12)[0]) / 2, (at(11)[1] + at(12)[1]) / 2];
    const hip = [(at(23)[0] + at(24)[0]) / 2, (at(23)[1] + at(24)[1]) / 2];
    const torso = Math.max(1, Math.hypot(hip[0] - shoulder[0], hip[1] - shoulder[1]));
    const top = Math.min(shoulder[1], hip[1] - .6 * torso) - .35 * torso;
    let lowest = -Infinity;
    for (let index = 27; index < 33; index++) lowest = Math.max(lowest, at(index)[1]);
    const bottom = Math.max(lowest + .25 * torso, hip[1] + 1.75 * torso);
    const xs = [11, 12, 23, 24, 25, 26, 27, 28].map(index => at(index)[0]);
    const low = Math.min(...xs), high = Math.max(...xs);
    let h = bottom - top;
    const w = Math.max(h / 1.5, 1.35 * (high - low));
    h = Math.max(h, w * 1.5);
    return {x: (low + high) / 2 - w / 2, y: (top + bottom) / 2 - h / 2, width: w, height: h};
  }

  exports.LungiBody = {
    CLASSES, BACKGROUND, TOP, LOWER, ARM, LEG, FOOT, HEAD, OTHER, ANKLE, KNEE, HIP, WAIST, SHOULDER, CAMERA_HEIGHT,
    LEVELS, STEP, levelHeight, levelIndex, clamp, mix, smooth, middle, distance, median, toLinear, toScreen,
    blur, resample, sample, valueAt, followEdges, decideByColour, readDrapes, thighsDown, readBody, heightAt, poseFromClothes, partsWindow,
  };
})(typeof module === "object" ? module.exports : self);
