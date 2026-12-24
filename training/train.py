"""Trains the lungi network in two stages: quickly on small pictures, then in full size.

python train.py            about 100 minutes on four processor cores, no graphics card needed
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

from common import CLASSES, HEIGHT, MARGIN, STORED_HEIGHT, STORED_WIDTH, UNSURE, WIDTH, WORK
from network import build

# Small parts cover few pixels, so mistakes on them count a little more.
CLASS_WEIGHT = [.7, 1., 1.1, 1.8, 1.4, 1.7, .9, 2.5]
# How often each kind of lesson is used: ordinary clothes, adults in simulated lungis, the shop's own models,
# places without a person, and cloth without a person.
MIX = {"lessons": .66, "dressed": .19, "models-lessons": .03, "nobody": .09, "cloth": .03}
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


def look(lesson, width, height, rng=None):
    """What the network sees of a lesson. With `rng`, a changed view: moved, turned, recoloured, blurred, in shadow."""
    picture, answer = unpack(lesson)
    scale, angle, shift, flip, stretch = STORED_WIDTH / MARGIN / width, 0., np.zeros(2), False, 1.
    if rng:
        scale *= np.exp(rng.uniform(-.24, .24))
        angle, flip, stretch = np.deg2rad(rng.normal(0, 4)), rng.random() < .5, np.exp(rng.uniform(-.06, .06))
        shift = rng.uniform(-.075, .075, 2) * [STORED_WIDTH, STORED_HEIGHT]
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
    x = x.astype(np.float32) / 255
    if rng.random() < .25:
        x = x ** np.exp(rng.uniform(-.7, .7))                                   # exposure
    x = x * rng.uniform(.7, 1.3) + rng.uniform(-.08, .08)
    grey = x.mean(-1, keepdims=True)
    x = (grey + (x - grey) * rng.uniform(.3, 1.5)) * np.exp(rng.normal(0, .07, 3)).astype(np.float32)
    if rng.random() < .12:
        x = np.repeat(x.mean(-1, keepdims=True), 3, -1)                         # black and white
    if rng.random() < .2:
        x = cv2.GaussianBlur(x, (0, 0), rng.uniform(.4, 1.6))
    if rng.random() < .3:
        x = x + rng.normal(0, rng.uniform(.01, .06), x.shape).astype(np.float32)
    if rng.random() < .25:                                                      # the edge of a shadow
        direction, rows, columns = rng.uniform(0, np.pi), *np.mgrid[0:height, 0:width]
        along = (columns - width * rng.random()) * np.cos(direction) + (rows - height * rng.random()) * np.sin(direction)
        dark = rng.uniform(.2, .6) / (1 + np.exp(-np.clip(along / rng.uniform(2, 60), -30, 30)))
        x = x * (1 - dark).astype(np.float32)[..., None]
    x = (np.clip(x, 0, 1) * 255).astype(np.uint8)
    if rng.random() < .3:                                                       # a heavily compressed picture
        x = cv2.imdecode(cv2.imencode(".jpg", x, [cv2.IMWRITE_JPEG_QUALITY, int(rng.uniform(25, 80))])[1], cv2.IMREAD_COLOR)
    return x, y


def loss_of(answer, scores):
    """Cross-entropy for every pixel plus Dice, which rewards whole parts. UNSURE pixels are left out."""
    answer = tf.cast(answer, tf.int32)
    known = tf.cast(answer < len(CLASSES), tf.float32)
    answer = tf.where(answer < len(CLASSES), answer, 0)
    pixel = tf.nn.sparse_softmax_cross_entropy_with_logits(answer, scores) * known * tf.gather(tf.constant(CLASS_WEIGHT), answer)
    shares = tf.nn.softmax(scores) * known[..., None]
    truth = tf.one_hot(answer, len(CLASSES)) * known[..., None]
    both, total = tf.reduce_sum(shares * truth, [1, 2]), tf.reduce_sum(shares + truth, [1, 2])
    present = tf.cast(tf.reduce_sum(truth, [1, 2]) > 20, tf.float32)
    dice = (1 - (2 * both + 1) / (total + 1)) * present
    return tf.reduce_sum(pixel) / (tf.reduce_sum(known) + 1) + .6 * tf.reduce_sum(dice) / (tf.reduce_sum(present) + 1)


def overlap(model, checks, width, height):
    """Shared area divided by joint area, per class, on the photos held back."""
    both, joint = np.zeros(len(CLASSES)), np.zeros(len(CLASSES))
    for start in range(0, len(checks), 32):
        views = [look(lesson, width, height) for lesson in checks[start:start + 32]]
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
    minutes = [float(sys.argv[1])] * 2 if len(sys.argv) > 1 else [37, 60]
    lessons, checks = load()
    print(", ".join(f"{len(files)} {kind}" for kind, files in lessons.items()), "and", len(checks), "held back", flush=True)
    small = stage(lessons, checks, 128, 192, 32, minutes[0], 1.8e-3)
    stage(lessons, checks, WIDTH, HEIGHT, 16, minutes[1], 7e-4, small)
