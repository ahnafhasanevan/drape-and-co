"""Makes lessons of people in lungis, which public photo collections hardly contain.

The shop's own fitter dresses adults from the lessons in simulated lungis. Everything it paints is a lower
garment, so the right answer is known exactly. The adults were checked by eye, see adults.txt. The shop's
AI-made models already wear lungis, and their shirt hems were marked by hand.

python dress.py [copies]      needs Node.js; eight copies of 174 adults take about ten minutes
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

from common import ARM, FOOT, HEAD, LOWER, MARGIN, OTHER, STORED_HEIGHT, STORED_WIDTH, TOP, UNSURE, WORK
from common import parts_model, person_window, pose_model, read_photo, to_mediapipe, window
from lessons import GRID_X, GRID_Y, distance_to, nearest, six_parts

STATIC = Path(__file__).parent.parent / "static" / "img"
# Where the shirt ends, from left to right, in pixels of the shop's own pictures.
SHIRT_HEMS = {
    "arrival-courtyard": [(520, 428), (545, 440), (590, 452), (628, 457), (633, 428), (638, 457), (690, 450), (712, 440), (730, 428)],
    "welcome-courtyard": [(990, 385), (1020, 400), (1045, 415), (1070, 423), (1091, 427), (1097, 400), (1108, 378), (1125, 355),
                          (1150, 352), (1170, 365), (1185, 385), (1195, 410), (1205, 432), (1230, 435)],
    "welcome-studio": [(1280, 380), (1310, 377), (1340, 372), (1365, 357), (1375, 350), (1392, 350), (1410, 365), (1430, 385),
                       (1452, 403), (1470, 398), (1490, 378)],
    "lookbook-block-print": [(300, 386), (330, 383), (350, 378), (375, 382), (400, 390), (415, 390), (425, 380), (445, 375), (465, 380)],
    "lookbook-print-batik": [(262, 400), (290, 420), (320, 440), (350, 450), (376, 456), (384, 420), (392, 456), (420, 452),
                             (450, 446), (465, 435), (480, 415)],
    "lookbook-solid": [(495, 402), (515, 418), (540, 430), (560, 436), (583, 440), (592, 415), (600, 395), (610, 405), (625, 425),
                       (632, 432), (650, 425), (670, 405), (680, 390), (700, 378)],
}


def save(folder, name, picture, answer):
    folder.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(folder / f"{name}.jpg"), cv2.cvtColor(picture, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 94])
    cv2.imwrite(str(folder / f"{name}.png"), answer)


def shop_models():
    pose, model = pose_model(3, .4), parts_model()
    size = STORED_WIDTH, STORED_HEIGHT
    for name, hem in SHIRT_HEMS.items():
        image = read_photo(next(STATIC.rglob(f"{name}.webp")))
        rows, columns = image.shape[:2]
        middle = np.mean([x for x, _ in hem])
        people = [np.array([[p.x * columns, p.y * rows] for p in person]) for person in pose.detect(to_mediapipe(image)).pose_landmarks]
        joints = min(people, key=lambda person: abs(person[23:25, 0].mean() - middle))
        x, y, width, height = person_window(joints)
        area = x + width / 2 * (1 - MARGIN), y + height / 2 * (1 - MARGIN), width * MARGIN, height * MARGIN
        joints = (joints - area[:2]) / [area[2] / STORED_WIDTH, area[3] / STORED_HEIGHT]
        shoulder, hip = joints[11:13].mean(0), joints[23:25].mean(0)
        torso = np.hypot(*(hip - shoulder))
        near = np.minimum.reduce([
            nearest(joints, (11, 13), (13, 15), (15, 19), (12, 14), (14, 16), (16, 20)),
            nearest(joints, (23, 25), (25, 27), (24, 26), (26, 28)), distance_to(shoulder, hip) - .25 * torso,
        ]) < .6 * torso
        seen = six_parts(model, image, area).argmax(-1)
        body = ((seen > 0) & near).astype(np.uint8)
        _, pieces = cv2.connectedComponents(body)
        person = pieces == np.bincount(pieces[body > 0]).argmax()
        photo_x = area[0] + (GRID_X + .5) * area[2] / STORED_WIDTH
        below_hem = area[1] + (GRID_Y + .5) * area[3] / STORED_HEIGHT > np.interp(photo_x, *zip(*hem))
        at_feet = GRID_Y > joints[27:29, 1].min() - .22 * torso
        answer = np.zeros((STORED_HEIGHT, STORED_WIDTH), np.uint8)
        answer[(seen == 1) | (seen == 3)] = HEAD
        answer[seen == 2] = np.where(at_feet, FOOT, ARM)[seen == 2]
        answer[seen == 5] = np.where(at_feet, FOOT, OTHER)[seen == 5]
        answer[seen == 4] = np.where(below_hem, LOWER, TOP)[seen == 4]
        answer[~person] = 0
        answer[(body > 0) & ~person] = UNSURE
        in_photo = window(np.full((rows, columns), 255, np.uint8), *area, *size, nearest=True, outside=0) > 0
        answer[~in_photo] = UNSURE
        save(WORK / "models-lessons", name, window(image, *area, *size), answer)
    print(len(SHIRT_HEMS), "lessons from the shop's own models")


def dressed_adults(copies):
    people, pictures, answers = [], [], []
    names = [line for line in (Path(__file__).parent / "adults.txt").read_text().split("\n") if line and not line.startswith("#")]
    for name in names:
        lesson = WORK / "lessons" / name
        if lesson.with_suffix(".npy").exists():
            # The body points come with the lesson, so nobody else in the picture is dressed by mistake.
            people.append({"name": name, "joints": np.load(lesson.with_suffix(".npy")).tolist()})
            pictures.append(cv2.cvtColor(read_photo(lesson.with_suffix(".jpg")), cv2.COLOR_RGB2RGBA))
            answers.append(cv2.imread(str(lesson.with_suffix(".png")), cv2.IMREAD_GRAYSCALE))
    fabrics = [cv2.cvtColor(read_photo(path), cv2.COLOR_RGB2RGBA) for path in sorted((STATIC / "try-on").glob("*.webp"))]
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        folder = Path(folder)
        (folder / "people.json").write_text(json.dumps(
            {"width": STORED_WIDTH, "height": STORED_HEIGHT, "copies": copies, "people": people}))
        np.stack(pictures).tofile(folder / "people.rgba")
        np.stack(answers).tofile(folder / "people.labels")
        (folder / "fabrics.json").write_text(json.dumps([[f.shape[1], f.shape[0]] for f in fabrics]))
        (folder / "fabrics.rgba").write_bytes(b"".join(f.tobytes() for f in fabrics))
        subprocess.run(["node", Path(__file__).with_suffix(".js"), folder], check=True)
        done = json.loads((folder / "dressed.json").read_text())
        shape = len(done), STORED_HEIGHT, STORED_WIDTH
        pictures = np.memmap(folder / "dressed.rgba", np.uint8, "r", shape=(*shape, 4))
        answers = np.memmap(folder / "dressed.labels", np.uint8, "r", shape=shape)
        for name, picture, answer in zip(done, pictures, answers):
            save(WORK / "dressed", name, picture[..., :3], answer)
        del pictures, answers
    print(len(done), "lessons of", len(people), "adults in lungis")


if __name__ == "__main__":
    shop_models()
    dressed_adults(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
