// Hangs a lungi on the body found by try-on-body.js.
//
// The cloth is a physics simulation of a real lungi (static/models/lungi-drapes.bin, made by
// training/cloth). This file picks the pose that fits, bends the cloth to the person's outline, and
// works out what stays in front of it. try-on-paint.js then draws it.
(exports => {
  "use strict";
  const {
    BACKGROUND, TOP, LOWER, ARM, LEG, FOOT, HEAD, OTHER, ANKLE, KNEE, HIP, WAIST, CAMERA_HEIGHT, LEVELS, STEP,
    levelHeight, levelIndex, clamp, mix, smooth, middle, distance, median, blur, sample, valueAt, decideByColour, heightAt,
  } = (typeof module === "object" ? require("./try-on-body.js") : self).LungiBody;

  const BELT = .035;                    // height of a belt or waistband, in metres

  // ---------------------------------------------------------------- choosing and turning the cloth

  /**
   * Picks the simulated pose closest to how this person stands. A right step is a mirrored left step.
   * The usual poses come in several versions, so that not every customer gets the same folds.
   */
  function choosePose(drapes, stance, stride, version = 0) {
    const step = Math.abs(stride) < .16 ? 0 : Math.abs(stride);
    const cost = pose => (pose.stance - stance) ** 2 + .7 * (pose.step - step) ** 2;
    const least = Math.min(...drapes.poses.map(cost)), fitting = drapes.poses.flatMap((pose, index) => cost(pose) < least + 1e-9 ? [index] : []);
    const index = fitting[version % fitting.length];
    return {index, mirror: drapes.poses[index].step > 0 ? stride < 0 : version % 4 > 1};
  }

  /** The cloth as the camera sees it, in metres: across, height on the body's plane, and depth. */
  function project(drapes, {index, mirror}, turn, cameraDistance) {
    const {rows, columns, shapes, position, circumference, top, bottom} = drapes;
    const source = shapes[index].positions, unit = position / 32767, half = columns / 2;
    const wide = columns + 1, count = rows * wide;
    const x = new Float32Array(count), z = new Float32Array(count), depth = new Float32Array(count);
    const u = new Float32Array(count), v = new Float32Array(count), from = new Int32Array(count);
    const c = Math.cos(turn), s = Math.sin(turn), side = mirror ? -1 : 1;
    for (let row = 0; row < rows; row++) {
      for (let column = 0; column < wide; column++) {
        // Column 0 is the front centre. Start at the back so that the seam lies there.
        const at = row * wide + column, of = row * columns + (column + half) % columns;
        const px = source[of * 3] * unit * side, py = source[of * 3 + 1] * unit, pz = source[of * 3 + 2] * unit;
        const tx = c * px - s * py, ty = s * px + c * py, near = cameraDistance / (cameraDistance + ty);
        x[at] = tx * near;
        z[at] = CAMERA_HEIGHT + (pz - CAMERA_HEIGHT) * mix(1, near, .45);
        depth[at] = ty;
        u[at] = (column - half) / columns * circumference * side;
        v[at] = row / (rows - 1) * (top - bottom);
        from[at] = of;
      }
    }
    return {x, z, depth, u, v, from, rows, columns: wide, mirror};
  }

  /** How far the projected cloth reaches to each side at every height. */
  function reachOfCloth(cloth) {
    const left = new Float32Array(LEVELS).fill(-1), right = new Float32Array(LEVELS).fill(-1);
    for (let i = 0; i < cloth.x.length; i++) {
      const level = Math.round(levelIndex(cloth.z[i]));
      if (level < 0 || level >= LEVELS) continue;
      left[level] = Math.max(left[level], -cloth.x[i]);
      right[level] = Math.max(right[level], cloth.x[i]);
    }
    // The raised knot and the front folds at the hem reach past the ends of the tube.
    const first = Math.round(levelIndex(1.01)), last = Math.round(levelIndex(.125));
    return [left, right].map(values => {
      for (let i = 0; i < LEVELS; i++) values[i] = values[clamp(i, first, last)];
      return blur(values, LEVELS, 1, 1, 0);
    });
  }

  // ---------------------------------------------------------------- reading the parts map

  /** Looks up how likely a class is at a place in the photo. */
  function partsReader(parts) {
    const {width, height, planes, window} = parts;
    const kx = width / window.width, ky = height / window.height;
    return {
      pixel: window.width / width,
      share: (plane, x, y) => sample(plane, width, height, (x - window.x) * kx - .5, (y - window.y) * ky - .5),
      planes,
    };
  }

  function sumPlanes(planes, classes) {
    const out = new Float32Array(planes[0].length);
    for (const index of classes) for (let i = 0; i < out.length; i++) out[i] += planes[index][i];
    return out;
  }

  /** From 0 to 1: do the clothes in the photo lie where the body points say they should? */
  function agreement(body, seen, {width, height}) {
    const parts = correct(body, seen), reader = partsReader(parts);
    const along = (pairs, shares, classes) => {
      let sum = 0, count = 0;
      for (const [a, b] of pairs) for (const share of shares) {
        const x = mix(a.x, b.x, share), y = mix(a.y, b.y, share);
        if (x < 0 || y < 0 || x > width || y > height) continue;
        for (const index of classes) sum += reader.share(parts.planes[index], x, y);
        count++;
      }
      return count ? sum / count : 0;
    };
    const {shoulder, shoulders, hip, hips, knees, ankles} = body, down = [.15, .3, .45, .6, .75, .9];
    const thighs = [0, 1].map(side => [hips[side], knees[side]]), shins = [0, 1].map(side => [knees[side], ankles[side]]);
    // The middle alone could be a tie or an open jacket.
    const chest = [[shoulder, hip], [shoulders[0], hips[0]], [shoulders[1], hips[1]]];
    // A panjabi hides the thighs. That is fine as long as the legs can be seen below it.
    const belowShirt = Math.min(along(thighs, down, [LOWER, LEG, ARM, TOP]), along(shins, [.4, .55, .7, .85], [LOWER, LEG]));
    return Math.min(Math.max(along(thighs, down, [LOWER, LEG, ARM]), belowShirt), along(chest, [.15, .3, .45, .6], [TOP, ARM, HEAD]));
  }

  /**
   * A robe or long dress is one garment, seen as a top all the way down. The lungi takes the place of
   * its lower half. A long shirt that ends around the knees stays, and hangs over the lungi.
   */
  function splitRobe(body, parts) {
    const reader = partsReader(parts);
    let robe = 0, legs = 0, count = 0;
    for (let height = .16; height < .42; height += .02) for (let offset = -.12; offset < .13; offset += .03) {
      const centre = body.centre(height), x = centre.x + offset * body.scale;
      robe += reader.share(parts.planes[TOP], x, centre.y);
      legs += reader.share(parts.planes[LOWER], x, centre.y) + reader.share(parts.planes[LEG], x, centre.y);
      count++;
    }
    if (robe / count < .45 || legs > robe) return parts;
    const {width, height, window} = parts, planes = [...parts.planes];
    planes[TOP] = planes[TOP].slice();
    planes[LOWER] = planes[LOWER].slice();
    for (let row = 0; row < height; row++) {
      const share = smooth(.98, .93, heightAt(body, window.y + (row + .5) / height * window.height));
      for (let i = row * width; i < (row + 1) * width; i++) {
        planes[LOWER][i] += planes[TOP][i] * share;
        planes[TOP][i] *= 1 - share;
      }
    }
    return {...parts, planes};
  }

  /** Trousers never reach the chest. Where the model sees them there, it has mistaken a shirt for them. */
  function keepTrousersDown(body, parts) {
    const {width, height, window} = parts, planes = [...parts.planes];
    planes[TOP] = planes[TOP].slice();
    planes[LOWER] = planes[LOWER].slice();
    for (let row = 0; row < height; row++) {
      const share = smooth(1.08, 1.22, heightAt(body, window.y + (row + .5) / height * window.height));
      if (!share) break;                                  // rows run downwards, so the rest is lower still
      for (let i = row * width; i < (row + 1) * width; i++) {
        planes[TOP][i] += planes[LOWER][i] * share;
        planes[LOWER][i] *= 1 - share;
      }
    }
    return {...parts, planes};
  }

  /** Connected areas of a map that cannot be reached from its lower part, below the given row. */
  function cutOff(open, width, height, row) {
    const seen = new Uint8Array(open.length), found = [];
    const spread = start => {
      const area = [], stack = [start];
      seen[start] = 1;
      while (stack.length) {
        const i = stack.pop(), x = i % width;
        area.push(i);
        for (const next of [i - width, i + width, x ? i - 1 : -1, x < width - 1 ? i + 1 : -1]) {
          if (next >= 0 && next < open.length && open[next] && !seen[next]) { seen[next] = 1; stack.push(next); }
        }
      }
      return area;
    };
    const first = clamp(row, 0, height) * width;
    for (let i = first; i < open.length; i++) if (open[i] && !seen[i]) spread(i);
    for (let i = 0; i < first; i++) if (open[i] && !seen[i]) found.push(spread(i));
    return found;
  }

  /** Leaves out narrow strips and gaps, which do not count as a connection. */
  const withoutStrips = (open, width) => open.map((value, i) => value && (i % width === 0 || i % width === width - 1 || i < width || i >= open.length - width
    || (open[i - 1] && open[i + 1] && open[i - width] && open[i + width])) ? 1 : 0);

  /** Trousers never have a shirt below them. A patch that does is a part of the shirt that the model misread. */
  function mendShirt(body, parts) {
    const {width, height, window} = parts, planes = [...parts.planes], patches = new Float32Array(width * height);
    const legs = planes[LOWER].map((value, i) => value + planes[LEG][i] > .5 ? 1 : 0);
    for (const area of cutOff(withoutStrips(legs, width), width, height, Math.floor((body.centre(.34).y - window.y) / window.height * height))) {
      const lowest = new Map();
      for (const i of area) lowest.set(i % width, Math.max(lowest.get(i % width) ?? 0, i));
      const overShirt = [...lowest.values()].filter(i => [1, 2, 3, 4, 5, 6].some(k => planes[TOP][i + k * width] > .5));
      if (overShirt.length > lowest.size * .5) for (const i of area) patches[i] = 1;
    }
    const share = blur(patches, width, height, 1.2).map(value => smooth(.05, .3, value));
    for (const index of [LOWER, LEG]) planes[index] = planes[index].map((value, i) => value * (1 - share[i]));
    planes[TOP] = planes[TOP].map((value, i) => value + parts.planes[LOWER][i] * share[i] + parts.planes[LEG][i] * share[i]);
    return {...parts, planes};
  }

  const correct = (body, parts) => splitRobe(body, mendShirt(body, keepTrousersDown(body, parts)));

  /**
   * In front of a dark wall the model leaves out strips of dark trousers, which would then show beside the
   * lungi. Their colour gives them away. This only adds, since a lungi may be wider than what it covers.
   */
  function findMissedCloth(body, parts, guide) {
    const {width, height, window} = parts, planes = [...parts.planes];
    const found = decideByColour(planes[LOWER], planes[BACKGROUND], guide, width, height, .06 * body.scale / window.height * height, .7);
    // Only background can turn into cloth, never a hand or a shoe.
    const more = found.map((value, i) => clamp(value - planes[LOWER][i], 0, planes[BACKGROUND][i]));
    planes[LOWER] = planes[LOWER].map((value, i) => value + more[i]);
    planes[BACKGROUND] = planes[BACKGROUND].map((value, i) => value - more[i]);
    return {...parts, planes};
  }

  /**
   * Fingers are thin, and the model often stops at the knuckles. The body points show where they must be,
   * and the colour of the same hand tells whether they are there or in a pocket.
   */
  function findFingers(body, parts, guide) {
    const {width, height, window} = parts, planes = [...parts.planes], kx = window.width / width, ky = window.height / height;
    const reader = partsReader(parts);
    for (const side of [0, 1]) {
      const wrist = body.wrists[side], [little, index] = body.hands[side], knuckles = middle(little, index), palm = distance(wrist, knuckles);
      if (palm < .03 * body.scale) continue;
      // Where most of the palm can be seen, the hand is not in a pocket.
      const seen = reader.share(parts.planes[ARM], mix(wrist.x, knuckles.x, .75), mix(wrist.y, knuckles.y, .75));
      const likely = mix(.35, .75, smooth(.25, .5, seen));
      const dx = (knuckles.x - wrist.x) / palm, dy = (knuckles.y - wrist.y) / palm;
      const hand = planes[ARM].map((value, i) => {
        const x = window.x + (i % width + .5) * kx - wrist.x, y = window.y + (Math.floor(i / width) + .5) * ky - wrist.y;
        const along = x * dx + y * dy, away = Math.abs(x * dy - y * dx) / body.scale, beyond = (along - palm) / body.scale;
        // Seven to nine centimetres from the knuckles to the fingertips, and the outer fingers are shorter.
        return along < 0 ? value : Math.max(value, likely * smooth(.055, .04, away) * smooth(.09, .06, beyond + away * .5));
      });
      const found = decideByColour(hand, planes[LOWER], guide, width, height, .05 * body.scale / ky, 1);
      const more = found.map((value, i) => hand[i] > planes[ARM][i] && value > .5 ? value : 0);
      planes[ARM] = planes[ARM].map((value, i) => Math.max(value, more[i]));
      for (const kind of [LOWER, BACKGROUND]) planes[kind] = planes[kind].map((value, i) => Math.min(value, 1 - more[i]));
    }
    return {...parts, planes};
  }

  /** Moves the border between shirt and trousers to where the colour changes, if the two clearly differ. */
  function mendBorder(body, parts, guide) {
    const {width, height, window} = parts, planes = [...parts.planes], reach = .07 * body.scale / window.height * height;
    const legs = planes[LOWER].map((value, i) => value + planes[LEG][i]);
    const shirt = decideByColour(planes[TOP], legs, guide, width, height, reach, 2, .75);
    const moved = shirt.map((value, i) => clamp(value - planes[TOP][i], -planes[TOP][i], planes[LOWER][i]));
    planes[TOP] = planes[TOP].map((value, i) => value + moved[i]);
    planes[LOWER] = planes[LOWER].map((value, i) => value - moved[i]);
    return {...parts, planes};
  }

  /** Lets the colours of the photo have a say where the model is weak. */
  function lookAtColours(body, parts) {
    const {width, height, view} = parts;
    if (!view) return parts;
    const guide = [0, 1, 2].map(k => Float32Array.from({length: width * height}, (_, i) => view[i * 4 + k] / 255));
    // A tie can have the colour of the trousers, so the chest is checked once more.
    return findFingers(body, keepTrousersDown(body, mendBorder(body, findMissedCloth(body, parts, guide), guide)), guide);
  }

  /** Where each leg is at a height, as a sideways offset from the body's centre line. */
  function legOffsets({hips, knees, ankles, centre, across}, height) {
    return [0, 1].map(side => {
      const x = height >= KNEE ? mix(knees[side].x, hips[side].x, Math.min(1, (height - KNEE) / (HIP - KNEE)))
        : mix(ankles[side].x, knees[side].x, Math.max(-.2, (height - ANKLE) / (KNEE - ANKLE)));
      return (x - centre(height).x) * across.x;
    });
  }

  /** Measures the legs or trousers at each height. `sure` is low where a hand or shirt hides the edge. */
  function measureLegs(body, reader, covered, front) {
    const {scale, across} = body;
    const stepLength = reader.pixel * .5, limit = .5 * scale, gap = .018 * scale;
    return [-1, 1].map(side => {
      const reach = new Float32Array(LEVELS).fill(NaN), sure = new Float32Array(LEVELS);
      let clear = 0;
      for (let i = 0; i < LEVELS; i++) {
        const height = levelHeight(i);
        if (height > 1.05 || height < .02) continue;
        const centre = body.centre(height);
        const start = Math.max(0, ...legOffsets(body, height).map(offset => offset * side));
        const at = offset => [centre.x + across.x * offset * side, centre.y + across.y * offset * side];
        let last = NaN;
        for (let offset = start - .09 * scale; offset < limit; offset += stepLength) {
          const [x, y] = at(offset);
          if (reader.share(covered, x, y) > .5) last = offset;
          else if (offset > start && offset - (Number.isNaN(last) ? start : last) > gap) break;
        }
        if (Number.isNaN(last)) continue;
        // Clothes widen gradually. Once the outline is clear for a while, a sudden step sideways is
        // something that stands behind the leg, unless the body points say that the leg is there.
        if (clear > 5 && last > reach[i - 1] + .05 * scale && last > start + .15 * scale) last = reach[i - 1] + .002 * scale;
        let hidden = 0;
        for (const extra of [.01, .02, .03]) hidden += reader.share(front, ...at(last + extra * scale)) / 3;
        reach[i] = last;
        sure[i] = 1 - smooth(.25, .6, hidden);
        clear = sure[i] > .9 ? clear + 1 : 0;
      }
      return {reach, sure};
    });
  }

  /** Below its widest point cloth falls straight down in the photo. It does not follow the body inwards again. */
  function fallStraight(edge, body, side, first) {
    const line = Float32Array.from(edge), centres = Array.from({length: LEVELS}, (_, i) => body.centre(levelHeight(i)));
    for (let i = first + 1; i < LEVELS; i++) {
      const down = Math.max(0, centres[i].y - centres[i - 1].y);
      const drift = (centres[i - 1].x - centres[i].x) * side;             // the body's own lean between two levels
      line[i] = Math.max(edge[i], line[i - 1] + drift - .07 * down);
    }
    return line;
  }

  /**
   * Hanging cloth has no dents: between two points that push it outwards it runs in a straight line.
   * Works in the photo, from the given level down, and only ever moves the edge outwards.
   */
  function pullTaut(edge, body, side, first, last) {
    const {across} = body, start = body.centre(levelHeight(first)), hull = [], points = [];
    for (let i = first; i <= last; i++) {
      const centre = body.centre(levelHeight(i)), dx = centre.x - start.x, dy = centre.y - start.y;
      const shift = (dx * across.x + dy * across.y) * side, point = {i, shift, down: dy * across.x - dx * across.y, out: shift + edge[i]};
      points.push(point);
      while (hull.length > 1) {
        const a = hull[hull.length - 2], b = hull[hull.length - 1];
        if ((b.out - a.out) * (point.down - a.down) > (point.out - a.out) * (b.down - a.down)) break;
        hull.pop();
      }
      hull.push(point);
    }
    const line = Float32Array.from(edge);
    let k = 0;
    for (const {i, shift, down} of points) {
      while (k < hull.length - 2 && down > hull[k + 1].down) k++;
      const a = hull[k], b = hull[Math.min(k + 1, hull.length - 1)], share = b.down > a.down ? (down - a.down) / (b.down - a.down) : 0;
      line[i] = Math.max(edge[i], mix(a.out, b.out, clamp(share, 0, 1)) - shift);
    }
    return line;
  }

  /** Lets cloth hang over the measured legs. It is never tighter than the body. */
  function hang(body, clothReach, legs) {
    const {scale} = body;
    const easeAt = height => mix(.026, .011, smooth(.15, .95, height)) * scale;
    const ratios = [], shifts = [];
    for (let i = Math.round(levelIndex(.92)); i <= Math.round(levelIndex(.40)); i++) {
      const [left, right] = legs;
      if (left.sure[i] < .5 || right.sure[i] < .5) continue;
      const ease = easeAt(levelHeight(i));
      ratios.push((left.reach[i] + right.reach[i] + 2 * ease) / ((clothReach[0][i] + clothReach[1][i]) * scale));
      shifts.push((right.reach[i] - left.reach[i]) / 2 - (clothReach[1][i] - clothReach[0][i]) / 2 * scale);
    }
    const ratio = ratios.length > 6 ? clamp(median(ratios), .68, 1.6) : 1;
    const shift = shifts.length > 6 ? clamp(median(shifts), -.08 * scale, .08 * scale) : 0;
    const top = Math.round(levelIndex(1.05));
    return [0, 1].map(index => {
      const side = index ? 1 : -1, {reach, sure} = legs[index];
      const wanted = new Float32Array(LEVELS), least = new Float32Array(LEVELS);
      for (let i = 0; i < LEVELS; i++) {
        const natural = clothReach[index][i] * scale * ratio + side * shift;
        wanted[i] = natural;
        least[i] = 0;
        if (i < top || Number.isNaN(reach[i])) continue;
        least[i] = reach[i] + .004 * scale;
        wanted[i] = Math.max(mix(natural, reach[i] + easeAt(levelHeight(i)), sure[i] * .8), least[i]);
      }
      const soft = blur(fallStraight(wanted, body, side, top), LEVELS, 1, 4, 0);
      for (let i = top; i < LEVELS; i++) soft[i] = Math.max(soft[i], least[i]);
      return {edge: blur(soft, LEVELS, 1, 1.5, 0), least};
    });
  }

  /**
   * Under a shirt the waist cannot be seen, but the lungi must not stick out beside it. Below the shirt
   * it widens little by little, in a straight line to the point where the body or the old clothes are widest.
   */
  function tuckUnderShirt(body, reader, front, target) {
    const {scale, across} = body, dressed = sumPlanes(reader.planes, [TOP, LOWER, LEG]), bare = sumPlanes(reader.planes, [ARM, LOWER, LEG]);
    // A panjabi reaches far below the waist, and the lungi stays inside it down to its hem.
    let shirtHem = .75;
    for (let height = .75; height > .25; height -= .02) {
      const centre = body.centre(height);
      const covered = [-.1, -.05, 0, .05, .1].filter(offset => reader.share(reader.planes[TOP], centre.x + across.x * offset * scale, centre.y + across.y * offset * scale) > .5);
      if (covered.length < 3) break;
      shirtHem = height;
    }
    const first = Math.round(levelIndex(1.22)), last = Math.round(levelIndex(shirtHem - .05)), waist = Math.round(levelIndex(1.05));
    target.forEach(({edge, least}, index) => {
      const side = index ? 1 : -1, most = new Float32Array(LEVELS).fill(Infinity), clear = [], hidden = [];
      let corner = waist;                                // where the lungi comes out from under the shirt on this side
      for (let i = first; i <= last; i++) {
        const centre = body.centre(levelHeight(i));
        // Skin counts as the waist only when there is no shirt. Otherwise it is an arm.
        const outline = reader.share(reader.planes[ARM], centre.x, centre.y) > .5 ? bare : dressed;
        let seen = 0, arm = 0, gap = 0;
        for (let offset = 0; offset < .5 * scale && gap < .02 * scale; offset += reader.pixel * .5) {
          const x = centre.x + across.x * offset * side, y = centre.y + across.y * offset * side;
          if (reader.share(outline, x, y) > .5) { seen = offset; arm = gap = 0; }
          else if (reader.share(front, x, y) > .5) { arm = offset; gap = 0; }
          else gap += reader.pixel * .5;
        }
        if (seen < .06 * scale) continue;
        if (arm) { hidden.push([i, seen, Math.max(seen, arm - .015 * scale)]); continue; }
        // Over trousers the cloth lies just outside them. Under a shirt it ends just inside.
        const inner = seen - .02 * scale, x = centre.x + across.x * inner * side, y = centre.y + across.y * inner * side;
        const trousers = reader.share(reader.planes[LOWER], x, y) + reader.share(reader.planes[LEG], x, y);
        most[i] = seen + mix(-.012, .012, smooth(.3, .7, trousers)) * scale;
        if (trousers < .5 && i > waist) corner = i;
        clear.push(i);
      }
      // Where an arm hides the edge of the body, go by the nearest heights at which it can be seen.
      for (const [i, inner, outer] of hidden) {
        const next = clear.find(level => level > i), above = clear.filter(level => level < i).pop() ?? next, below = next ?? above;
        const guess = above === undefined ? outer : mix(most[above], most[below], above === below ? 0 : (i - above) / (below - above));
        most[i] = clamp(guess, inner, outer);
      }
      for (let i = 0; i < first; i++) most[i] = most[first];
      const calm = most.map((value, i) => Math.min(value, edge[i])), soft = blur(calm, LEVELS, 1, 2.5, 0);
      for (let i = 0; i <= last; i++) edge[i] = mix(Math.min(soft[i], edge[i]), edge[i], smooth(shirtHem + .05, shirtHem - .05, levelHeight(i)));
      for (let i = first + 1; i < LEVELS; i++) edge[i] = Math.min(edge[i], Math.max(edge[i - 1] + .3 * STEP * scale, least[i]));
      edge.set(blur(pullTaut(fallStraight(edge, body, side, corner), body, side, corner, LEVELS - 1), LEVELS, 1, 1.5, 0));
    });
  }

  /** Keeps the waves of the cloth's own edge, but calmer, and never so deep that the old clothes show. */
  function keepWaves(reach, {edge, least}) {
    const calm = blur(reach, LEVELS, 1, 6, 0), out = new Float32Array(LEVELS);
    for (let i = 0; i < LEVELS; i++) out[i] = Math.min(mix(reach[i], calm[i], .4), least[i] > 0 ? reach[i] * edge[i] / least[i] : Infinity);
    return blur(out, LEVELS, 1, 1, 0);
  }

  /**
   * Where the lungi ends at each foot: at the ankle, or lower where trousers must be covered.
   * The two feet are rarely at one height in a picture, because one stands closer to the camera.
   * Returns the body height of the hem for any distance from the centre line.
   */
  function findHem(body, reader, photo, bottom) {
    const {scale, across} = body, lower = reader.planes[LOWER], foot = reader.planes[FOOT], step = reader.pixel * .5;
    const centre = body.centre(bottom), search = (body.inFrame ? .26 : .6) * scale;
    const feet = body.ankles.map(ankle => {
      let cuff = -Infinity, sole = -Infinity;
      for (let offset = -.08 * scale; offset <= .08 * scale; offset += step) {
        const x = ankle.x + across.x * offset;
        let covered = ankle.y - .08 * scale, gap = 0;
        for (let y = covered; y < ankle.y + search; y += step) {
          const isFoot = reader.share(foot, x, y) > .5;
          if (isFoot && y < ankle.y + .26 * scale) sole = Math.max(sole, y);
          if (gap < .02 * scale && !isFoot && reader.share(lower, x, y) > .5) { covered = y; gap = 0; } else gap += step;
        }
        cuff = Math.max(cuff, covered);
      }
      const at = (ankle.x - centre.x) * across.x + (ankle.y - centre.y) * across.y;
      // When a leg leaves the photo, so does the lungi.
      if (Math.max(cuff, ankle.y) > photo.height - .02 * scale) return {at, y: photo.height + .03 * scale};
      // No trousers reach below the sole, so if some seem to, the model took a piece of them for a shoe.
      const ends = Math.max(ankle.y + .02 * scale, cuff + .008 * scale);
      return {at, y: cuff > sole ? ends : Math.min(ends, sole - .03 * scale)};
    }).sort((a, b) => a.at - b.at);
    const [left, right] = feet, apart = right.at - left.at, near = Math.max(left.y, right.y);
    // Feet behind each other, as from the side: the cloth hangs in front of the nearer one.
    const together = smooth(.16, .06, apart / scale), most = .36 * apart;
    const middleY = (left.y + right.y) / 2, half = clamp((right.y - left.y) / 2, -most / 2, most / 2);
    const ends = [middleY - half, middleY + half].map(y => mix(y, near - .01 * scale, together));
    return offset => {
      // Between the feet the hem runs from one to the other, and beyond them it levels out.
      const share = apart > 1 ? smooth(-.25, 1.25, (offset - left.at) / apart) : .5;
      return clamp(heightAt(body, mix(ends[0], ends[1], share) - across.y * offset), -.32, .3);
    };
  }

  /**
   * Trousers can sit higher than usual. Raise the lungi just enough to cover their waistband.
   * It must be that high over a hand's width, because a tie or an open shirt can look like trousers too.
   */
  function waistHeight(body, reader) {
    const tops = [];
    for (let spread = -.15; spread < .16; spread += .03) {
      let top = WAIST;
      for (let height = WAIST - .05; height <= 1.18; height += .01) {
        const centre = body.centre(height), x = centre.x + body.across.x * spread * body.scale, y = centre.y + body.across.y * spread * body.scale;
        if (reader.share(reader.planes[LOWER], x, y) < .5) break;
        top = Math.max(top, height + BELT);
      }
      tops.push(top);
    }
    return Math.min(tops.sort((a, b) => b - a)[3], 1.18);
  }

  // ---------------------------------------------------------------- what stays in front of the cloth

  /** Hands, sleeves, shirt and held things, without loose specks the model misread. */
  function frontMask(body, parts) {
    const {width, height, planes, window} = parts;
    const size = width * height, mask = new Float32Array(size);
    const kx = window.width / width, ky = window.height / height;
    const bones = [0, 1].flatMap(side => [
      [body.shoulders[side], body.elbows[side]], [body.elbows[side], body.wrists[side]],
      ...body.hands[side].map(finger => [body.wrists[side], finger]),
    ]);
    const nearArm = (x, y) => {
      let best = Infinity;
      for (const [a, b] of bones) {
        const dx = b.x - a.x, dy = b.y - a.y, t = clamp(((x - a.x) * dx + (y - a.y) * dy) / Math.max(1, dx * dx + dy * dy), 0, 1.25);
        best = Math.min(best, Math.hypot(x - a.x - t * dx, y - a.y - t * dy));
      }
      return best / body.scale;
    };
    const waist = body.centre(WAIST).y;
    const seeds = new Uint8Array(size);
    for (let row = 0; row < height; row++) {
      for (let column = 0; column < width; column++) {
        const i = row * width + column, x = window.x + (column + .5) * kx, y = window.y + (row + .5) * ky;
        const above = y < waist - .03 * body.scale;
        let value = planes[TOP][i] + planes[HEAD][i] + planes[OTHER][i];
        const skin = planes[ARM][i] + planes[LEG][i], apart = skin > .02 ? nearArm(x, y) : Infinity;
        // Bare skin counts when it is an arm or hand. A bare belly goes behind the waistband. A hand that
        // rests on the thigh can look like a leg to the model, so skin right at the joints is a hand too.
        value += planes[ARM][i] * (above ? 1 : 1 - smooth(.10, .17, apart)) + planes[LEG][i] * (1 - smooth(.045, .07, apart));
        mask[i] = value;
        seeds[i] = value > .5 && (above || (skin > .4 && apart < .09)) ? 1 : 0;
      }
    }
    // Keep only what is attached to the upper body or a hand.
    const stack = [];
    const kept = new Uint8Array(size);
    for (let i = 0; i < size; i++) if (seeds[i]) { kept[i] = 1; stack.push(i); }
    while (stack.length) {
      const i = stack.pop(), column = i % width;
      for (const next of [i - width, i + width, column ? i - 1 : -1, column < width - 1 ? i + 1 : -1]) {
        if (next < 0 || next >= size || kept[next] || mask[next] < .42) continue;
        kept[next] = 1;
        stack.push(next);
      }
    }
    const near = blur(Float32Array.from(kept), width, height, 1.2);
    for (let i = 0; i < size; i++) mask[i] *= smooth(.05, .3, near[i]);
    return coverBelt(closeHoles(settleDoubts(mask, body, parts), body, parts), body, parts);
  }

  /** Around the hips the model can waver between shirt and background. Then it is the shirt, not the lungi. */
  function settleDoubts(mask, body, {width, height, planes, window}) {
    const out = mask.slice();
    for (let row = 0; row < height; row++) {
      const share = smooth(.66, .74, heightAt(body, window.y + (row + .5) / height * window.height));
      if (!share) continue;
      for (let i = row * width; i < (row + 1) * width; i++) {
        const shirt = planes[TOP][i] + planes[OTHER][i], legs = planes[LOWER][i] + planes[LEG][i];
        if (shirt > .12 && shirt > legs) out[i] = Math.max(out[i], share * smooth(.5, .8, shirt / (shirt + legs)));
      }
    }
    return out;
  }

  /** A belt sits between a tucked-in shirt and the trousers. The lungi covers it. */
  function coverBelt(mask, body, {width, height, planes, window}) {
    const row = y => (y - window.y) / window.height * height, thick = Math.max(1, Math.round(BELT * body.scale / window.height * height));
    const first = Math.max(0, Math.round(row(body.centre(1.18).y))), last = Math.min(height - 1, Math.round(row(body.centre(.98).y)));
    const out = mask.slice();
    for (let x = 0; x < width; x++) for (let y = first; y <= last; y++) {
      const top = y * width + x;                                        // the top of the trousers in this column
      if (planes[LOWER][top] < .5 || mask[top] > .5) continue;
      for (let k = 1; k <= thick && y - k >= 0; k++) {
        const i = (y - k) * width + x;
        if (planes[ARM][i] < .4) out[i] = Math.min(out[i], smooth(thick * .6, thick + 1, k));
      }
      break;
    }
    return out;
  }

  /** Cloth shows only where it hangs together with the cloth on the legs. The rest is a mistake of the parts model. */
  function closeHoles(mask, body, {width, height, planes, window}) {
    const size = width * height, row = Math.floor((body.centre(.72).y - window.y) / window.height * height), closed = new Float32Array(size);
    for (const area of cutOff(withoutStrips(mask.map(value => value < .5 ? 1 : 0), width), width, height, row)) {
      // Framed by shirt and hands, but clearly trousers: that is a real gap.
      if (area.reduce((sum, i) => sum + planes[LOWER][i] + planes[LEG][i], 0) < .72 * area.length) for (const i of area) closed[i] = 1;
    }
    const soft = blur(closed, width, height, 1);
    return mask.map((value, i) => Math.max(value, smooth(.15, .5, soft[i])));
  }

  // ---------------------------------------------------------------- bending the cloth to the person

  /**
   * Moves every point of the cloth from the simulated body to this person's outline, in photo pixels.
   * The sides follow the outline closely. Towards the middle only its broad shape counts, so that a
   * bump at the side does not bend the folds in front, which hang straight.
   */
  function place(cloth, clothReach, body, target, {bottom, hem, waist}) {
    const lift = (z, end) => z < bottom ? z - bottom + end : z < WAIST ? mix(end, waist, (z - bottom) / (WAIST - bottom)) : z - WAIST + waist;
    const count = cloth.x.length, x = new Float32Array(count), y = new Float32Array(count);
    const centres = Array.from({length: LEVELS + 30}, (_, i) => body.centre(levelHeight(i)));
    const broad = values => blur(values, LEVELS, 1, 11, 0), calmReach = clothReach.map(broad), calmTarget = target.map(broad);
    const across = (reach, edge, from, to, at) => {
      const left = valueAt(reach[0], from), right = valueAt(reach[1], from), share = (at + left) / (left + right);
      const targetLeft = valueAt(edge[0], to), targetRight = valueAt(edge[1], to);
      return {share, offset: share * (targetLeft + targetRight) - targetLeft};
    };
    for (let i = 0; i < count; i++) {
      const z = cloth.z[i], from = levelIndex(z);
      // How low the hem is depends on the side, and the side on how wide the cloth is at that height.
      const rough = across(calmReach, calmTarget, from, levelIndex(lift(z, hem(0))), cloth.x[i]).offset, to = levelIndex(lift(z, hem(rough)));
      const close = across(clothReach, target, from, to, cloth.x[i]), calm = across(calmReach, calmTarget, from, to, cloth.x[i]);
      const offset = mix(calm.offset, close.offset, clamp((2 * close.share - 1) ** 2, 0, 1));
      const at = clamp(to, 0, centres.length - 1.001), low = at | 0, share = at - low;
      x[i] = mix(centres[low].x, centres[low + 1].x, share) + body.across.x * offset;
      y[i] = mix(centres[low].y, centres[low + 1].y, share) + body.across.y * offset;
    }
    return {x, y};
  }

  // ---------------------------------------------------------------- the whole fit

  /** Everything that does not depend on the chosen fabric, from the person found in the photo. */
  function fitPerson(photo, body, seen, drapes) {
    const parts = lookAtColours(body, correct(body, seen));
    const pose = choosePose(drapes, clamp(body.stance, .1, .6), clamp(body.stride, -.55, .55), Math.round(Math.abs(body.hip.x + body.hip.y)));
    const cloth = project(drapes, pose, body.turn, cameraDistance(photo, body.scale)), reach = reachOfCloth(cloth);
    const reader = partsReader(parts), covered = sumPlanes(parts.planes, [LOWER, LEG]);
    const front = frontMask(body, parts);
    const sides = hang(body, reach, measureLegs(body, reader, covered, front));
    tuckUnderShirt(body, reader, front, sides);
    const target = sides.map(side => side.edge), from = reach.map((values, side) => keepWaves(values, sides[side]));
    const hem = findHem(body, reader, photo, drapes.bottom);
    const waist = waistHeight(body, reader);
    const points = place(cloth, from, body, target, {bottom: drapes.bottom, hem, waist});
    return {drapes, body, pose, cloth, points, target, hem, parts, front, scale: body.scale, clothLength: drapes.top - drapes.bottom, circumference: drapes.circumference};
  }

  /** The same cloth between four points placed by hand. `seen` is an automatic fit of the same photo, if there is one. */
  function fitGuides(photo, guides, drapes, seen) {
    const [waistLeft, waistRight, hemLeft, hemRight] = guides.map(point => ({x: point.x * photo.width, y: point.y * photo.height}));
    const top = 1.05, {bottom} = drapes, waist = middle(waistLeft, waistRight), hem = middle(hemLeft, hemRight);
    const scale = distance(waist, hem) / (top - bottom);
    const share = height => (top - height) / (top - bottom);
    const centre = height => ({x: mix(waist.x, hem.x, share(height)), y: mix(waist.y, hem.y, share(height))});
    const tilt = Math.atan2(waistRight.y - waistLeft.y, waistRight.x - waistLeft.x);
    const waistHalf = distance(waistLeft, waistRight) / 2, hemHalf = distance(hemLeft, hemRight) / 2;
    const body = {...seen?.body, scale, centre, across: {x: Math.cos(tilt), y: Math.sin(tilt)}, turn: seen?.body.turn ?? 0, inFrame: true};
    const spread = hemHalf / waistHalf, slope = (hemRight.y - hemLeft.y) - (waistRight.y - waistLeft.y);
    // Guides at two heights tilt the hem, just as two feet do.
    const hemAt = offset => bottom - clamp(offset / hemHalf, -1.2, 1.2) * slope / 2 / scale;
    const pose = seen?.pose ?? choosePose(drapes, clamp(.2 + (spread - 1.05) * .9, .14, .56), 0);
    const cloth = project(drapes, pose, body.turn, cameraDistance(photo, scale)), reach = reachOfCloth(cloth);
    const edge = new Float32Array(LEVELS).map((_, i) => Math.max(4, mix(waistHalf, hemHalf, clamp(share(levelHeight(i)), -.1, 1.1))));
    const from = reach.map(values => blur(values, LEVELS, 1, 6, 0)), target = [edge, edge];
    const points = place(cloth, from, body, target, {bottom, hem: hemAt, waist: WAIST});
    return {drapes, body, pose, cloth, points, target, hem: hemAt, parts: seen?.parts, front: seen?.front, scale, clothLength: drapes.top - bottom, circumference: drapes.circumference};
  }

  /** Where the four hand guides sit on an automatic fit. */
  function guidesOf(fit, photo) {
    const {body, target} = fit;
    return [[1.05, 0], [1.05, 1], [null, 0], [null, 1]].map(([waist, side]) => {
      const half = height => valueAt(target[side], levelIndex(height)) * (side ? 1 : -1);
      const height = waist ?? fit.hem(half(fit.hem(0))), centre = body.centre(height), offset = half(height);
      return {
        x: clamp((centre.x + body.across.x * offset) / photo.width, .02, .98),
        y: clamp((centre.y + body.across.y * offset) / photo.height, .025, .975),
      };
    });
  }

  const cameraDistance = (photo, scale) => clamp(.9 * Math.hypot(photo.width, photo.height) / scale, 1.9, 9);

  exports.LungiCloth = {agreement, fitPerson, fitGuides, guidesOf};
})(typeof module === "object" ? module.exports : self);
