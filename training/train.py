"""Trains the lungi network in two stages: quickly on small pictures, then in full size.

python train.py            about two and a half hours on four processor cores, no graphics card needed
python train.py 2          two minutes per stage, to check that everything runs
"""
import os
import random
import sys
import time

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import cv2
import numpy as np
import tensorflow as tf

from common import BACKGROUND, CLASSES, HEIGHT, LOWER, MARGIN, STORED_HEIGHT, STORED_WIDTH, TOP, UNSURE, WIDTH, WORK
from network import build

# Small parts cover few pixels, so mistakes on them count a little more.
CLASS_WEIGHT = [.7, 1., 1.1, 1.8, 1.4, 1.7, .9, 2.5]
# How often each kind of lesson is used: ordinary clothes, adults in simulated lungis, the shop's own models,
# places without a person, and cloth without a person.
MIX = {"lessons": .72, "dressed": .14, "models-lessons": .03, "nobody": .08, "cloth": .03}
# Usual colours of clothes and posts: black, white, grey, navy, khaki, olive, brown, beige, denim, red.
COLOURS = [
    (18, 18, 20), (240, 240, 238), (120, 120, 122), (28, 36, 66), (190, 170, 140),
    (96, 98, 66), (70, 48, 38), (200, 190, 180), (60, 75, 110), (130, 30, 35),
]
FROZEN = 45                                      # the first layers already know edges and colours


def load():
    """All lessons by kind, and 260 photos held back to check progress."""
    groups = {kind: sorted((WORK / kind).glob("*.png")) for kind in MIX}
    photos = sorted({file.name.split("_")[0] for file in groups["lessons"]})
    random.Random(4).shuffle(photos)
    held = set(photos[:min(260, len(photos) // 5)])
    checks = [file for file in groups["lessons"] if file.name.split("_")[0] in held]
    groups = {kind: [file for file in files if file.name.split("_")[0] not in held] for kind, files in groups.items()}

    def read(files):
        return [(file.with_suffix(".jpg").read_bytes(), file.read_bytes()) for file in files]

    return {kind: read(files) for kind, files in groups.items() if files}, read(checks)


def draw(lessons, count, rng):
    """Picks lessons at random, from each kind as often as MIX says."""
    shares = np.array([MIX[kind] for kind in lessons])
    kinds = rng.choice(list(lessons), count, p=shares / shares.sum())
    return [lessons[kind][rng.integers(len(lessons[kind]))] for kind in kinds]


def unpack(lesson):
    """Lessons stay compressed in memory. Unpacked, they would need 10 GB."""
    picture, answer = (np.frombuffer(part, np.uint8) for part in lesson)
    return cv2.imdecode(picture, cv2.IMREAD_COLOR)[..., ::-1], cv2.imdecode(answer, cv2.IMREAD_GRAYSCALE)


def redye(picture, garment, colour, contrast):
    """Gives a garment another colour and keeps its folds."""
    soft = cv2.GaussianBlur(garment.astype(np.float32), (0, 0), .7)[..., None]
    return picture * (1 - soft) + np.clip(colour + (picture - picture[garment].mean(0)) * contrast, 0, 255) * soft


def print_checks(picture, garment, rng):
    """Prints stripes or checks on a garment."""
    height, width = garment.shape
    turn, (rows, columns) = rng.uniform(-.15, .15), np.mgrid[0:height, 0:width].astype(np.float32)
    along, across = columns * np.cos(turn) + rows * np.sin(turn), rows * np.cos(turn) - columns * np.sin(turn)
    size, broad = rng.uniform(7, 34), rng.uniform(.15, .5)
    ink = ((along / size + rng.random()) % 1 < broad).astype(np.float32)
    if rng.random() < .7:
        ink += (across / (size * rng.uniform(.8, 1.3)) + rng.random()) % 1 < broad
    if rng.random() < .5:
        ink += .6 * ((along / size * 2.3) % 1 < .12)
    share = cv2.GaussianBlur(garment * np.clip(ink, 0, 1.6) / 1.6 * rng.uniform(.5, 1), (0, 0), .5)[..., None]
    light = picture.mean(-1, keepdims=True) / max(1., picture[garment].mean())
    return picture * (1 - share) + np.clip((any_colour(rng) + rng.normal(0, 18, 3)) * light, 0, 255) * share


def build_posts(picture, answer, rng):
    """Puts posts, rails and dark areas behind the person."""
    height, width = answer.shape
    shape, behind = np.zeros((height, width), np.float32), (answer == BACKGROUND).astype(np.float32)
    for _ in range(rng.integers(1, 4)):
        x, wide, lean = rng.uniform(-.1, 1) * width, rng.uniform(.04, .35) * width, rng.uniform(-.2, .2) * height
        y, tall = (0, height) if rng.random() < .5 else (rng.uniform(0, .8) * height, rng.uniform(.05, .5) * height)
        cv2.fillPoly(shape, [np.int32([[x, y], [x + wide, y], [x + wide + lean, y + tall], [x + lean, y + tall]])], 1.)
    share = cv2.GaussianBlur(shape, (0, 0), rng.uniform(.4, 3)) * cv2.GaussianBlur(behind, (0, 0), .6) * behind * rng.uniform(.6, 1)
    colour = any_colour(rng) * rng.uniform(.3, 1.1) + rng.normal(0, 8, (height, width, 1)) * rng.uniform(0, 1.5)
    return picture * (1 - share[..., None]) + colour * share[..., None]


def any_colour(rng):
    return np.array(COLOURS[rng.integers(len(COLOURS))], np.float32)


def look(lesson, width, height, rng=None):
    """What the network sees of a lesson. With `rng`, a changed view: moved, close up, redyed, blurred, in shadow."""
    picture, answer = unpack(lesson)
    scale, angle, shift, flip, stretch = STORED_WIDTH / MARGIN / width, 0., np.zeros(2), False, 1.
    if rng:
        close = rng.random() < .1
        scale *= np.exp(rng.uniform(np.log(.6), np.log(.82)) if close else rng.uniform(-.24, .24))
        angle, flip, stretch = np.deg2rad(rng.normal(0, 4)), rng.random() < .5, np.exp(rng.uniform(-.06, .06))
        shift = rng.uniform(-1, 1, 2) * ([.1, .14] if close else [.075, .075]) * [STORED_WIDTH, STORED_HEIGHT]
    cos, sin, side = np.cos(angle) * scale, np.sin(angle) * scale, stretch * (-1 if flip else 1)
    turn = np.array([[cos * side, -sin], [sin * side, cos]])
    start = np.array([STORED_WIDTH, STORED_HEIGHT]) / 2 + shift - turn @ [(width - 1) / 2, (height - 1) / 2]
    matrix = np.float32(np.column_stack([turn, start]))
    if scale > 1.15:
        picture = cv2.GaussianBlur(picture, (0, 0), .35 * scale)
    x = cv2.warpAffine(picture, matrix, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    y = cv2.warpAffine(answer, matrix, (width, height), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP, borderValue=UNSURE)
    if not rng:
        return x, y

    x, shirt, trousers = x.astype(np.float32), y == TOP, y == LOWER
    enough = .015 * width * height
    if min(shirt.sum(), trousers.sum()) > enough:       # shirt and trousers in one colour are the hardest case
        kind = rng.random()
        if kind < .16:
            x = redye(x, trousers, x[shirt].mean(0) + rng.normal(0, 10, 3), rng.uniform(.5, 1.1))
        elif kind < .28:
            x = redye(x, shirt, x[trousers].mean(0) + rng.normal(0, 10, 3), rng.uniform(.5, 1.1))
        elif kind < .42:
            x = redye(x, trousers if rng.random() < .6 else shirt, any_colour(rng) + rng.normal(0, 14, 3), rng.uniform(.4, 1.1))
    if trousers.sum() > enough and rng.random() < .14:
        x = print_checks(x, trousers, rng)
    elif shirt.sum() > enough and rng.random() < .07:
        x = print_checks(x, shirt, rng)
    if rng.random() < .2:
        x = build_posts(x, y, rng)
    x = np.clip(x, 0, 255) / 255
    if rng.random() < .3:
        x = x ** np.exp(rng.uniform(-.7, .7))                                   # exposure
    x = x * rng.uniform(.7, 1.35) + rng.uniform(-.08, .08)
    grey = x.mean(-1, keepdims=True)
    x = ((grey + (x - grey) * rng.uniform(.3, 1.5)) * np.exp(rng.normal(0, .07, 3))).astype(np.float32)
    if rng.random() < .1:
        x = np.repeat(grey, 3, -1).astype(np.float32)                           # black and white
    if rng.random() < .2:
        x = cv2.GaussianBlur(x, (0, 0), rng.uniform(.4, 1.8))
    if rng.random() < .3:
        x = x + rng.normal(0, rng.uniform(.01, .06), x.shape).astype(np.float32)
    if rng.random() < .3:                                                       # the edge of a shadow
        direction, rows, columns = rng.uniform(0, np.pi), *np.mgrid[0:height, 0:width]
        along = (columns - width * rng.random()) * np.cos(direction) + (rows - height * rng.random()) * np.sin(direction)
        dark = rng.uniform(.2, .75) / (1 + np.exp(-np.clip(along / rng.uniform(2, 60), -30, 30)))
        x = x * (1 - dark).astype(np.float32)[..., None]
    x = (np.clip(x, 0, 1) * 255).astype(np.uint8)
    if rng.random() < .3:                                                       # a heavily compressed picture
        x = cv2.imdecode(cv2.imencode(".jpg", x, [cv2.IMWRITE_JPEG_QUALITY, int(rng.uniform(25, 85))])[1], cv2.IMREAD_COLOR)
    return x, y


def loss_of(answer, scores):
    """Cross-entropy for every pixel plus Dice, which rewards whole parts. UNSURE pixels are left out."""
    areas = tf.cast(answer, tf.float32)[..., None]        # borders decide whether the lungi looks real, so they count more
    border = tf.nn.max_pool2d(areas, 5, 1, "SAME") + tf.nn.max_pool2d(-areas, 5, 1, "SAME") > 0
    answer = tf.cast(answer, tf.int32)
    known = tf.cast(answer < len(CLASSES), tf.float32)
    answer = tf.where(answer < len(CLASSES), answer, 0)
    pixel = tf.nn.sparse_softmax_cross_entropy_with_logits(answer, scores) * known * tf.gather(tf.constant(CLASS_WEIGHT), answer)
    pixel *= 1 + 1.2 * tf.cast(border[..., 0], tf.float32)
    shares = tf.nn.softmax(scores) * known[..., None]
    truth = tf.one_hot(answer, len(CLASSES)) * known[..., None]
    both, total = tf.reduce_sum(shares * truth, [1, 2]), tf.reduce_sum(shares + truth, [1, 2])
    present = tf.cast(tf.reduce_sum(truth, [1, 2]) > 20, tf.float32)
    dice = (1 - (2 * both + 1) / (total + 1)) * present
    return tf.reduce_sum(pixel) / (tf.reduce_sum(known) + 1) + .6 * tf.reduce_sum(dice) / (tf.reduce_sum(present) + 1)


def overlap(model, checks, width, height):
    """Shared area divided by joint area, per class, on the photos held back."""
    both, joint = np.zeros(len(CLASSES)), np.zeros(len(CLASSES))
    for start in range(0, len(checks), 16):
        views = [look(lesson, width, height) for lesson in checks[start:start + 16]]
        guess = model(np.stack([x for x, _ in views]).astype(np.float32) / 255, training=False).numpy().argmax(-1)
        truth = np.stack([y for _, y in views])
        for kind in range(len(CLASSES)):
            a, b = guess[truth != UNSURE] == kind, truth[truth != UNSURE] == kind
            both[kind] += (a & b).sum()
            joint[kind] += (a | b).sum()
    return both / np.maximum(joint, 1)


def stage(lessons, checks, width, height, batch, minutes, peak, weights=None):
    model, encoder = build(height, width)
    for layer in encoder.layers[:FROZEN]:
        layer.trainable = False
    if weights:
        model.load_weights(weights)
    inner = {variable.path for variable in encoder.trainable_variables}
    optimizer = keras_adam(peak)
    average = [tf.Variable(value, trainable=False) for value in model.weights]  # a running mean is steadier

    @tf.function
    def learn(x, y):
        with tf.GradientTape() as tape:
            loss = loss_of(y, model(tf.cast(x, tf.float32) / 255, training=True))
        slopes = tape.gradient(loss, model.trainable_variables)
        slopes = [slope * (.22 if variable.path in inner else 1.) for slope, variable in zip(slopes, model.trainable_variables)]
        optimizer.apply_gradients(zip(slopes, model.trainable_variables))
        return loss

    rng, steps, losses, start = np.random.default_rng(int(time.time())), 0, [], time.time()
    while (gone := (time.time() - start) / 60 / minutes) < 1:
        optimizer.learning_rate.assign(peak * min(1, (steps + 1) / 200) * (.5 * (1 + np.cos(np.pi * gone)) + .01))
        views = [look(lesson, width, height, rng) for lesson in draw(lessons, batch, rng)]
        losses.append(float(learn(np.stack([x for x, _ in views]), np.stack([y for _, y in views]))))
        steps += 1
        keep = min(.998, (1 + steps) / (10 + steps))
        for mean, value in zip(average, model.weights):
            mean.assign(keep * mean + (1 - keep) * value if mean.dtype.is_floating else value)
        if steps % 200 == 0:
            print(f"  {gone:.0%}  {steps * batch / len(lessons['lessons']):.1f} rounds  loss {np.mean(losses[-200:]):.3f}", flush=True)
    for mean, value in zip(average, model.weights):
        value.assign(mean)
    result = overlap(model, checks, width, height)
    print(f"{width} x {height}: " + ", ".join(f"{name} {value:.1%}" for name, value in zip(CLASSES, result)), flush=True)
    path = str(WORK / f"lungi-parts-{width}.weights.h5")
    model.save_weights(path)
    return path


def keras_adam(rate):
    return tf.keras.optimizers.AdamW(rate, weight_decay=1e-4, clipnorm=2.)


if __name__ == "__main__":
    minutes = [float(sys.argv[1])] * 2 if len(sys.argv) > 1 else [37, 105]
    lessons, checks = load()
    print(", ".join(f"{len(files)} {kind}" for kind, files in lessons.items()), "and", len(checks), "held back", flush=True)
    small = stage(lessons, checks, 128, 192, 32, minutes[0], 1.8e-3)
    stage(lessons, checks, WIDTH, HEIGHT, 16, minutes[1], 7e-4, small)
