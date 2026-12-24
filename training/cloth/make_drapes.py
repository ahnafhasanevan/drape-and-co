"""Simulates a lungi on a standing body and packs it for the shop: static/models/lungi-drapes.bin.

python make_drapes.py             about five minutes; needs a C++ compiler
python make_drapes.py --look      also draws every pose to work/drapes.png

All lengths are metres. The body faces -y, z points up, and x > 0 is the wearer's left.
"""
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import trimesh
from scipy.ndimage import gaussian_filter1d
from skimage import measure

HERE = Path(__file__).parent
WORK = HERE.parent / "work"
TARGET = HERE.parent.parent / "static" / "models" / "lungi-drapes.bin"

# Distance between the ankles, how far the left foot is in front of the right one, folds in the knot, and
# how far the knot sits from the middle. Nobody ties it twice in the same way, so the usual poses come in two.
POSES = [
    (.14, 0., 5, .020), (.14, 0., 4, -.022), (.26, 0., 5, .020), (.26, 0., 4, -.025),
    (.40, 0., 5, .015), (.56, 0., 4, .020), (.19, .32, 5, .020), (.20, .48, 4, .015),
]
AROUND, DOWN = 272, 160                          # points of the cloth grid
CIRCUMFERENCE, TOP, BOTTOM = 1.60, 1.03, .098
KNOT_WIDTH, KNOT_CLOTH, KNOT_LIFT = .05, .66, .03                    # 66 cm of cloth gathered into 5 cm at the front
HEIGHTS, TURNS = (15, 35, 55, 75), 12            # where the sun can stand: degrees above the ground, steps around
CELL = .009                                      # size of the body's distance grid
LOW, HIGH = np.array([-.55, -.5, -.03]), np.array([.55, .5, 1.2])


# ---------------------------------------------------------------- the body

def cone(points, start, end, start_radius, end_radius, flatten=(1., 1.)):
    """Distance to a rounded limb between two joints."""
    along = np.subtract(end, start)
    share = np.clip((points - start) @ along / (along @ along), 0, 1)
    apart = (points - (start + share[..., None] * along)) / [*flatten, 1.]
    return (np.linalg.norm(apart, axis=-1) - (start_radius + (end_radius - start_radius) * share)) * min(flatten)


def blend(a, b, width):
    share = np.clip(.5 + .5 * (b - a) / width, 0, 1)
    return b + (a - b) * share - width * share * (1 - share)


def joints(stance, step):
    found = {}
    for side, name in ((-1, "right"), (1, "left")):
        forward = step / 2 * side
        hip = np.array([side * .095, 0, .90])
        ankle = np.array([side * stance / 2, -forward, .09 if forward >= -.02 else .09 + min(.07, abs(forward) * .25)])
        knee = (hip + ankle) / 2
        knee[1] -= .018 + .10 * max(0, -forward)
        knee[2] = .49
        found[name] = {"hip": hip, "knee": knee, "ankle": ankle, "toe": ankle + [side * .05, -.17, -.055]}
    return found


def body_distance(points, joint):
    left, right = joint["left"], joint["right"]
    centre = (left["hip"] + right["hip"]) / 2
    shape = cone(points, centre + [0, 0, .02], centre * [.6, 1, 1] + [0, .005, .16], .150, .143, (1.07, .74))
    seat = [cone(points, leg["hip"] + [0, .045, .02], leg["hip"] + [0, .05, -.03], .085, .085) for leg in (left, right)]
    shape = blend(shape, np.minimum(*seat), .06)
    shape = blend(shape, cone(points, [centre[0], -.02, 1.02], [centre[0], -.01, 1.22], .142, .150, (1.06, .76)), .06)
    for leg in (left, right):
        limb = blend(cone(points, leg["hip"] - [0, 0, .03], leg["knee"], .088, .058), cone(points, leg["knee"], leg["ankle"], .055, .038), .03)
        limb = blend(limb, cone(points, leg["knee"] + [0, .022, -.08], leg["knee"] + [0, .024, -.2], .05, .046), .03)
        foot = cone(points, leg["ankle"] + [0, .03, -.055], leg["toe"], .036, .03, (1.15, 1.))
        shape = blend(shape, blend(limb, foot, .03), .045)
    return shape


def body_grid(joint, cell):
    size = np.ceil((HIGH - LOW) / cell).astype(int)
    axes = [LOW[k] + np.arange(size[k]) * cell for k in range(3)]
    points = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
    values = np.concatenate([body_distance(part, joint) for part in np.array_split(points, 24)])
    return values.reshape(size).astype(np.float32)


def body_surface(joint, cell):
    points, faces, _, _ = measure.marching_cubes(body_grid(joint, cell), 0, spacing=(cell,) * 3)
    return points + LOW, faces[:, ::-1]


# ---------------------------------------------------------------- the cloth

def waistline(joint):
    """The outline of the body where the lungi is tied."""
    angles = np.linspace(-np.pi / 2, 1.5 * np.pi, 721)[:-1]
    radii = np.linspace(.04, .42, 1521)
    rays = np.stack([np.cos(angles)[:, None] * radii, np.sin(angles)[:, None] * radii, np.full((720, 1521), TOP)], -1)
    edge = radii[(body_distance(rays.reshape(-1, 3), joint).reshape(720, -1) > .011).argmax(1)]
    return np.stack([np.cos(angles) * edge, np.sin(angles) * edge], -1)


def ellipse_length(a, b):
    return np.pi * (3 * (a + b) - np.sqrt((3 * a + b) * (a + 3 * b)))


def starting_tube(joint, heights, across):
    """A smooth open tube around the legs, wide enough that the cloth starts outside the body everywhere."""
    surface, _ = body_surface(joint, .02)
    radius = CIRCUMFERENCE / (2 * np.pi)
    shapes = []
    for height in heights:
        near = surface[np.abs(surface[:, 2] - max(height, .15)) < .02, :2]
        middle, half = (near.max(0) + near.min(0)) / 2, np.ptp(near, axis=0) / 2 + .03
        if np.hypot(*np.abs(near - middle).T).max() + .02 < radius:
            half = np.array([radius, radius])
        else:                                    # a wide stance needs an ellipse of the same length
            low, high = 0., 1.
            for _ in range(30):
                grow = (low + high) / 2
                low, high = (grow, high) if ellipse_length(*(half + grow)) < CIRCUMFERENCE else (low, grow)
            half = half + low
        shapes.append([*middle, *half])
    shapes = np.array(shapes)
    smooth = gaussian_filter1d(shapes, 16, axis=0, mode="nearest")
    missing = np.maximum(0, shapes[:, 2:] - smooth[:, 2:]).max(0)
    smooth[:, 2:] += missing / (1 + np.exp((heights[:, None] - .62) / .05))
    tube = np.zeros((DOWN, AROUND, 3))
    angles = np.linspace(-np.pi / 2, 1.5 * np.pi, 2001)
    for row, (x, y, a, b) in enumerate(smooth):
        line = np.stack([x + a * np.cos(angles), y + b * np.sin(angles)], -1)
        length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
        at = np.mod(across / CIRCUMFERENCE, 1) * length[-1]
        tube[row] = np.stack([np.interp(at, length, line[:, 0]), np.interp(at, length, line[:, 1]), np.full(AROUND, heights[row])], -1)
    return tube


def tied_waist(joint, across, rng, folds_in_knot, aside):
    """Where the top edge ends up: tight around the waist, with the spare cloth folded into a knot in front."""
    line = waistline(joint)
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(line, -1, 0) - line, axis=1))])
    girth = length[-1]

    def at(place):
        return np.stack([np.interp(np.mod(place, girth), length, np.append(line[:, k], line[0, k])) for k in (0, 1)], -1)

    rest = (girth - KNOT_WIDTH) / (CIRCUMFERENCE - KNOT_CLOTH)
    place = np.where(np.abs(across) < KNOT_CLOTH / 2, across * KNOT_WIDTH / KNOT_CLOTH,
                     np.sign(across) * (KNOT_WIDTH / 2 + (np.abs(across) - KNOT_CLOTH / 2) * rest))
    # Fingers gather cloth unevenly: every fold gets a width of its own.
    edges = np.concatenate([[0], np.cumsum(rng.uniform(.5, 1.5, folds_in_knot))])
    edges = (edges / edges[-1] - .5) * KNOT_CLOTH
    fold = np.clip(np.searchsorted(edges, across, side="right") - 1, 0, folds_in_knot - 1)
    width = edges[fold + 1] - edges[fold]
    in_knot = np.clip((KNOT_CLOTH / 2 - np.abs(across)) / (KNOT_CLOTH * .08), 0, 1)
    folds = np.abs(np.clip((across - edges[fold]) / width, 0, 1) * 2 - 1) * width / 2 * in_knot
    waves = np.arange(1, 9)[:, None]             # the rest of the waist is slightly loose
    loose = rng.normal(0, 1, (8, 1)) * np.sin(4 * np.pi * waves * across / CIRCUMFERENCE + rng.uniform(0, 6.28, (8, 1))) / waves ** .5
    folds = folds + (1 - in_knot) * np.clip(loose.sum(0), 0, 3) * .0025
    place = place + aside
    along = at(place + .004) - at(place - .004)
    along /= np.linalg.norm(along, axis=1, keepdims=True)
    line = at(place) + np.stack([along[:, 1], -along[:, 0]], -1) * folds[:, None]
    lift = KNOT_LIFT * np.exp(-((place - aside) / (KNOT_WIDTH * .8)) ** 2)
    return np.column_stack([line, TOP + lift])


def simulate(program, stance, step, folds, aside):
    joint, rng = joints(stance, step), np.random.default_rng(folds)
    across = np.arange(AROUND) * CIRCUMFERENCE / AROUND
    across = np.where(across > CIRCUMFERENCE / 2, across - CIRCUMFERENCE, across)
    heights = np.linspace(TOP, BOTTOM, DOWN)
    waist = tied_waist(joint, across, rng, folds, aside)
    start = starting_tube(joint, heights, across) + rng.normal(0, .0003, (DOWN, AROUND, 3))
    goal, held = start.copy(), np.zeros((DOWN, AROUND), np.int32)
    for row in (0, 1):
        goal[row] = waist - [0, 0, TOP - heights[row]]
        held[row] = 1
    grid = body_grid(joint, CELL)
    with tempfile.TemporaryDirectory() as folder:
        source, result = Path(folder, "in"), Path(folder, "out")
        with source.open("wb") as file:
            np.array([AROUND, DOWN, *grid.shape], np.int32).tofile(file)
            np.array([*LOW, CELL], np.float32).tofile(file)
            for values, kind in ((grid, np.float32), (start, np.float32), (goal, np.float32), (held, np.int32)):
                values.astype(kind).tofile(file)
        message = subprocess.run([program, source, result, "50", "110", "14"], check=True, capture_output=True, text=True).stdout
        cloth = np.fromfile(result, np.float32).reshape(DOWN, AROUND, 3).astype(np.float64)
    print(f"stance {stance} step {step} with {folds} folds: {message.strip()}", flush=True)
    return remove_ripple(cloth), body_surface(joint, .014)


def remove_ripple(cloth):
    """Smooths the thread-sized saw-tooth of the grid without shrinking the folds."""
    for _ in range(2):
        for amount in (.5, -.525):
            total, count = np.roll(cloth, 1, 1) + np.roll(cloth, -1, 1), np.full((DOWN, 1, 1), 4.)
            total[1:-1] += cloth[2:] + cloth[:-2]
            count[[0, -1]] = 2
            smooth = cloth + amount * (total / count - cloth)
            smooth[:2] = cloth[:2]
            cloth = smooth
    return cloth


# ---------------------------------------------------------------- the light

def sun_directions():
    """Towards the sun, for every height and turn. Turn 0 is in front of the body, and it grows to the wearer's left."""
    up = np.radians(np.repeat(HEIGHTS, TURNS))
    around = np.tile(np.arange(TURNS) * 2 * np.pi / TURNS, len(HEIGHTS))
    return np.stack([np.cos(up) * np.sin(around), -np.cos(up) * np.cos(around), np.sin(up)], -1)


def cloth_faces():
    index = np.arange(DOWN * AROUND).reshape(DOWN, AROUND)
    a, b, c, d = index[:-1], index[1:], np.roll(index[1:], -1, 1), np.roll(index[:-1], -1, 1)
    return np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)])


def received_light(cloth, body, directions=160):
    """What reaches every point past the folds and the body: the open sky as a mean direction, and each sun or not."""
    points = cloth.reshape(-1, 3)
    down = np.concatenate([cloth[1:2] - cloth[:1], cloth[2:] - cloth[:-2], cloth[-1:] - cloth[-2:-1]])
    normal = np.cross(down, np.roll(cloth, -1, 1) - np.roll(cloth, 1, 1)).reshape(-1, 3)
    normal /= np.maximum(1e-9, np.linalg.norm(normal, axis=1, keepdims=True))
    scene = trimesh.Trimesh(np.concatenate([points, body[0]]), np.concatenate([cloth_faces(), body[1] + len(points)]), process=False)
    origin = points + normal * .003

    def blocked(ray):
        return scene.ray.intersects_any(origin, np.repeat(ray[None], len(origin), 0))

    index = np.arange(directions) + .5
    slope, turn = np.arccos(1 - 2 * index / directions), np.pi * (1 + 5 ** .5) * index
    rays = np.stack([np.cos(turn) * np.sin(slope), np.sin(turn) * np.sin(slope), np.cos(slope)], -1)
    sky = np.zeros((len(points), 4))
    for ray in rays:
        light = np.where(blocked(ray), 0, np.maximum(0, normal @ ray))
        sky += light[:, None] * np.append(1, ray)
    sun = np.packbits(np.stack([~blocked(ray) for ray in sun_directions()], -1), axis=-1, bitorder="little")
    return (sky * 4 / directions).reshape(DOWN, AROUND, 4), sun.reshape(DOWN, AROUND, -1)


# ---------------------------------------------------------------- one file for the browser

def pack(drapes):
    """A short description, then for each pose: positions in 16 bits, sky in 8, and one bit for every sun."""
    reach, most = 1.25, max(float(np.abs(sky).max()) for _, sky, _ in drapes)
    header = json.dumps({
        "rows": DOWN, "columns": AROUND, "circumference": CIRCUMFERENCE, "top": TOP, "bottom": BOTTOM, "position": reach,
        "sky": round(most, 5), "suns": {"heights": HEIGHTS, "turns": TURNS},
        "poses": [{"stance": stance, "step": step} for stance, step, _, _ in POSES],
    }, separators=(",", ":")).encode()
    header += b" " * (-(len(header) + 4) % 4)
    content = [struct.pack("<I", len(header)), header]
    for cloth, sky, sun in drapes:
        content += [np.round(cloth / reach * 32767).astype("<i2").tobytes(), np.round(sky / most * 127).astype("i1").tobytes(), sun.tobytes()]
    TARGET.parent.mkdir(exist_ok=True)
    TARGET.write_bytes(b"".join(content))
    print(f"{TARGET.name}: {TARGET.stat().st_size / 1e6:.1f} MB")


def draw(drapes):
    """Front views in grey cloth with the sun in the upper left, for a quick look."""
    import cv2
    sun = sun_directions()[2 * TURNS + TURNS - 1]
    pictures = []
    for cloth, sky, seen in drapes:
        picture = np.full((620, 460, 3), 235, np.uint8)
        down, side = np.gradient(cloth, axis=0), np.roll(cloth, -1, 1) - np.roll(cloth, 1, 1)
        normal = np.cross(down, side)
        normal /= np.maximum(1e-9, np.linalg.norm(normal, axis=-1, keepdims=True))
        lit = np.unpackbits(seen, axis=-1, bitorder="little")[..., 2 * TURNS + TURNS - 1]
        shade = (.25 * sky[..., 0] + .8 * np.maximum(0, normal @ sun) * lit).reshape(-1)
        spots = np.stack([230 + cloth[..., 0] * 560, 600 - cloth[..., 2] * 560], -1)
        faces = cloth_faces()
        for face in faces[np.argsort(-cloth.reshape(-1, 3)[faces, 1].mean(1))]:
            tone = float(np.clip(shade[face].mean(), .03, 1)) ** (1 / 2.2) * 235
            cv2.fillConvexPoly(picture, np.round(spots.reshape(-1, 2)[face] * 16).astype(np.int32), (tone,) * 3, cv2.LINE_AA, 4)
        pictures.append(picture)
    WORK.mkdir(exist_ok=True)
    cv2.imwrite(str(WORK / "drapes.png"), np.hstack(pictures))


if __name__ == "__main__":
    program = WORK / "drape"
    WORK.mkdir(exist_ok=True)
    subprocess.run(["g++", "-O3", "-march=native", "-ffast-math", "-std=c++17", "-o", program, HERE / "drape.cpp"], check=True)
    made = []
    for pose in POSES:
        cloth, body = simulate(program, *pose)
        made.append((cloth, *received_light(cloth, body)))
    pack(made)
    if "--look" in sys.argv:
        draw(made)
