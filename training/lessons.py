"""Turns collected photos into labelled lessons: a picture of one person and the right answer for every pixel.

Two sources are combined. People outlined the garments and persons (Open Images), and Google's six-part model
finds skin, hair and shoes. Where the two disagree, the pixel is marked UNSURE and teaches nothing.

python lessons.py [part] [parts]      Run a few parts side by side to use more processor cores.
"""
import json
import sys

import cv2
import numpy as np

from common import (
    ARM, FOOT, HEAD, LEG, LOWER, MARGIN, OTHER, STORED_HEIGHT, STORED_WIDTH, TOP, UNSURE, WORK,
    parts_model, person_window, pose_model, read_photo, to_mediapipe, window,
)

GRID_Y, GRID_X = np.mgrid[0:STORED_HEIGHT, 0:STORED_WIDTH].astype(np.float32)
SKIN = 2                                         # its place in the six-part model


def distance_to(start, end):
    """Distance of every pixel to the line between two joints."""
    along = end - start
    share = np.clip(((GRID_X - start[0]) * along[0] + (GRID_Y - start[1]) * along[1]) / max(1e-6, along @ along), 0, 1)
    return np.hypot(GRID_X - start[0] - share * along[0], GRID_Y - start[1] - share * along[1])


def nearest(joints, *bones):
    return np.minimum.reduce([distance_to(joints[a], joints[b]) for a, b in bones])


def six_parts(model, image, area):
    """The six-part model on two overlapping squares, which gives finer edges than one look."""
    x, y, width, height = area
    total = np.zeros((STORED_HEIGHT, STORED_WIDTH, 6), np.float32)
    weight = np.zeros((STORED_HEIGHT, 1, 1), np.float32)
    rows = round(width / height * STORED_HEIGHT)
    fade = (np.minimum(np.arange(rows) + 1, np.arange(rows)[::-1] + 1) / rows)[:, None, None] + 1e-3
    for top in (y, y + height - width):
        masks = model.segment(to_mediapipe(window(image, x, top, width, width, 256, 256))).confidence_masks
        shares = np.stack([mask.numpy_view().squeeze() for mask in masks], -1).astype(np.float32)
        shares = cv2.resize(shares, (STORED_WIDTH, rows))
        first = round((top - y) / height * STORED_HEIGHT)
        a, b = max(0, first), min(STORED_HEIGHT, first + rows)
        total[a:b] += shares[a - first:b - first] * fade[a - first:b - first]
        weight[a:b] += fade[a - first:b - first]
    return total / np.maximum(weight, 1e-6)


def wearer(pose, image, garment, box):
    """Joints of the person whose hips and knees lie on this garment: x and y in photo pixels, and visibility."""
    rows, columns = image.shape[:2]
    x0, y0, x1, y1 = box
    side, cx, cy = max(x1 - x0, y1 - y0) * 1.25, (x0 + x1) / 2, (y0 + y1) / 2
    found = pose.detect(to_mediapipe(window(image, cx - side / 2, cy - side / 2, side, side, 512, 512))).pose_landmarks
    ys, xs = np.nonzero(garment)
    best, most = None, -99.
    for landmarks in found:
        joints = np.array([[cx - side / 2 + p.x * side, cy - side / 2 + p.y * side, p.visibility] for p in landmarks])
        spots = np.clip(joints[23:27, :2].astype(int), 0, [columns - 1, rows - 1])
        score = garment[spots[:, 1], spots[:, 0]].sum() - 2 * abs(joints[23:25, 0].mean() - (xs.min() + xs.max()) / 2) / max(1, np.ptp(ys))
        if score > most:
            best, most = joints, score
    if best is None:
        return None
    shoulder, hip, ankle = (best[pair, :2].mean(0) for pair in (slice(11, 13), slice(23, 25), slice(27, 29)))
    torso = np.hypot(*(hip - shoulder))
    upright = hip[1] - shoulder[1] > .7 * torso and torso > .12 * (y1 - y0) and ankle[1] - hip[1] > .9 * torso
    on_garment = xs.min() - .15 * torso <= hip[0] <= xs.max() + .15 * torso and ys.min() - .35 * torso <= hip[1] <= ys.max()
    return best if upright and on_garment else None


def label(image, garment, person, kind, joints, model):
    joints, visibility = joints[:, :2], joints[:, 2:]
    x, y, width, height = person_window(joints)
    if height < 150:
        return None
    area = x + width / 2 * (1 - MARGIN), y + height / 2 * (1 - MARGIN), width * MARGIN, height * MARGIN
    size = STORED_WIDTH, STORED_HEIGHT
    picture = window(image, *area, *size)
    in_photo = window(np.full(image.shape[:2], 255, np.uint8), *area, *size, nearest=True, outside=0) > 0
    garment = window(garment.astype(np.uint8) * 255, *area, *size, outside=0) > 127
    shares = six_parts(model, image, area)
    seen = shares.argmax(-1)
    joints = (joints - area[:2]) / [area[2] / STORED_WIDTH, area[3] / STORED_HEIGHT]

    shoulder, hip = joints[11:13].mean(0), joints[23:25].mean(0)
    torso = np.hypot(*(hip - shoulder))
    arm = nearest(joints, (11, 13), (13, 15), (15, 19), (12, 14), (14, 16), (16, 20))
    leg = nearest(joints, (23, 25), (25, 27), (24, 26), (26, 28))
    foot = nearest(joints, (27, 31), (29, 31), (28, 32), (30, 32))
    shin = joints[27:29, 1].min() - .25 * torso
    near_body = np.minimum.reduce([arm, leg, foot, distance_to(shoulder, hip) - .25 * torso]) < .55 * torso
    outlined = person is not None
    if outlined:
        person = window(person.astype(np.uint8) * 255, *area, *size, outside=0) > 127
    else:
        count, pieces = cv2.connectedComponents(((seen > 0) & near_body).astype(np.uint8))
        overlap = np.bincount(pieces[garment & (seen > 0)], minlength=count)
        overlap[0] = 0
        if overlap.max() < 50:
            return None
        person = (pieces == overlap.argmax()) | garment

    answer = np.zeros((STORED_HEIGHT, STORED_WIDTH), np.uint8)
    body = person | garment
    skin, head, cloth, thing = seen == SKIN, (seen == 1) | (seen == 3), seen == 4, seen == 5
    on_leg = skin & (arm > leg)
    answer[body & head] = HEAD
    answer[body & skin & (arm <= leg)] = ARM
    answer[body & on_leg & (GRID_Y > hip[1])] = LEG
    answer[body & on_leg & (GRID_Y <= hip[1])] = ARM
    answer[body & skin & (GRID_Y > shin) & (foot < .16 * torso) & (foot < leg)] = FOOT
    near_foot = (GRID_Y > shin) & (foot < .35 * torso)
    answer[body & thing & near_foot] = FOOT
    answer[body & thing & ~near_foot] = OTHER
    answer[body & cloth] = TOP
    answer[body & (seen == 0)] = UNSURE
    if kind == "Dress":                          # a dress is a top above the waist and a lower garment below it
        waist = hip[1] - .18 * torso
        answer[garment & (GRID_Y > waist) & ~(skin & (arm < leg)) & ~thing] = LOWER
        answer[garment & (GRID_Y <= waist) & ~skin] = TOP
        answer[garment & (np.abs(GRID_Y - waist) < .09 * torso)] = UNSURE
    else:
        answer[garment] = LOWER
        answer[garment & skin & (arm < .16 * torso) & (shares[..., SKIN] > .6)] = ARM          # a hand on the leg
        answer[body & ~garment & cloth & (GRID_Y > hip[1] + .35 * torso) & (leg < .3 * torso)] = UNSURE
    answer[body & near_foot & ~garment & cloth] = FOOT
    if outlined:
        edge = cv2.dilate(body.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        answer[~body & (seen > 0) & edge] = UNSURE
    else:
        answer[~body & (seen > 0) & near_body & (shares[..., 0] < .35)] = UNSURE
    answer[~in_photo] = UNSURE
    answer = own_shirt_only(answer, shoulder, hip, torso)
    return (picture, answer, np.hstack([joints, visibility])) if (answer == LOWER).sum() >= 150 else None


def own_shirt_only(answer, shoulder, hip, torso):
    """The six-part model knows only "clothes", so people beside the wearer would count as one large shirt,
    trousers included. Whatever does not belong to the wearer's chest teaches nothing."""
    down = (GRID_Y - shoulder[1]) / (hip[1] - shoulder[1])
    aside = np.abs(GRID_X - shoulder[0] - (hip[0] - shoulder[0]) * np.clip(down, 0, 1))
    shirt = answer == TOP
    pieces = cv2.connectedComponents(shirt.astype(np.uint8))[1]
    chest = np.unique(pieces[shirt & (aside < .33 * torso) & (down > 0) & (down < 1.05)])
    answer[shirt & (~np.isin(pieces, chest) | ((down > 1.12) & (aside > .62 * torso)))] = UNSURE
    return answer


def outline(name, size):
    mask = cv2.imread(str(WORK / "masks" / name), cv2.IMREAD_GRAYSCALE)
    return None if mask is None else cv2.resize(mask, size, interpolation=cv2.INTER_LINEAR) > 127


def main(part=0, parts=1):
    pose, model, made = pose_model(), parts_model(), 0
    folder = WORK / "lessons"
    folder.mkdir(parents=True, exist_ok=True)
    pairs = json.loads((WORK / "train.json").read_text())[part::parts]
    for pair in pairs:
        image = read_photo(WORK / "photos" / f"{pair['photo']}.jpg")
        if image is None:
            continue
        rows, columns = image.shape[:2]
        garment = outline(pair["garment"]["mask"], (columns, rows))
        person = pair["person"] and outline(pair["person"]["mask"], (columns, rows))
        if garment is None or garment.sum() < 60 or (person is not None and (garment & person).sum() < .8 * garment.sum()):
            continue
        if person is not None:
            ys, xs = np.nonzero(person)
            box = xs.min(), ys.min(), xs.max(), ys.max()
        else:
            left, right, top, bottom = np.array(pair["garment"]["box"]) * [columns, columns, rows, rows]
            tall = bottom - top
            box = (left + right) / 2 - tall * .8, top - tall, (left + right) / 2 + tall * .8, bottom + tall * .3
        joints = wearer(pose, image, garment, box)
        lesson = None if joints is None else label(image, garment, person, pair["garment"]["kind"], joints, model)
        if lesson:
            name = folder / pair["garment"]["mask"][:-4]
            cv2.imwrite(f"{name}.jpg", cv2.cvtColor(lesson[0], cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 93])
            cv2.imwrite(f"{name}.png", lesson[1])
            np.save(f"{name}.npy", lesson[2].astype(np.float32))
            made += 1
    print(made, "lessons from", len(pairs), "outlined garments")


if __name__ == "__main__":
    main(*map(int, sys.argv[1:3]))
