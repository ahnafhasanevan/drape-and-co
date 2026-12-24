"""Makes lessons without a person. A network that has only seen people finds one in any wall.

Uses photos from COCO 2017 in which nobody was marked and no caption mentions one, some plain areas, and
two thirds of the shop's own product photos, because a lungi on a table is not a lungi on a person.

python nobody.py              about a minute, 300 MB
"""
import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from collect import RemoteZip, download
from common import STORED_HEIGHT, STORED_WIDTH, UNSURE, WORK, read_photo, window

COCO = "https://s3.amazonaws.com/images.cocodataset.org"
PEOPLE = set("man men woman women person people boy girl child kid baby guy lady player rider someone crowd skater surfer couple".split())
PHOTOS, PLAIN = 1700, 120


def empty_photos():
    archive = RemoteZip(f"{COCO}/annotations/annotations_trainval2017.zip")
    people = json.loads(archive.read("annotations/person_keypoints_train2017.json"))
    captions = json.loads(archive.read("annotations/captions_train2017.json"))["annotations"]
    taken = {item["image_id"] for item in people["annotations"]}
    taken |= {item["image_id"] for item in captions if PEOPLE & set(item["caption"].lower().replace(".", " ").replace(",", " ").split())}
    return sorted(image["id"] for image in people["images"] if image["id"] not in taken)


def fetch(number):
    path = WORK / "nobody-photos" / f"{number}.jpg"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(download(f"{COCO}/train2017/{number:012d}.jpg"))
    return path


def save(kind, name, picture, answer):
    folder = WORK / kind
    folder.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(folder / f"{name}.jpg"), cv2.cvtColor(picture, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92])
    cv2.imwrite(str(folder / f"{name}.png"), answer)


def cut_out(image, rng):
    """A piece of the photo in the shape of a lesson, near or far, sometimes over the edge."""
    rows, columns = image.shape[:2]
    height = rows * rng.uniform(.45, 1.25)
    width = min(height * STORED_WIDTH / STORED_HEIGHT, columns * 1.35)
    height = width * STORED_HEIGHT / STORED_WIDTH
    x = rng.uniform(-.1 * columns, max(1 - .1 * columns, 1.1 * columns - width))
    y = rng.uniform(-.08 * rows, max(1 - .08 * rows, 1.08 * rows - height))
    size = STORED_WIDTH, STORED_HEIGHT
    in_photo = window(np.full((rows, columns), 255, np.uint8), x, y, width, height, *size, nearest=True, outside=0) > 0
    return window(image, x, y, width, height, *size), np.where(in_photo, 0, UNSURE).astype(np.uint8)


def plain_area(rng):
    """A wall, a blurred curtain, a screenshot: one colour, a gradient, noise or soft blotches."""
    first, second, angle = rng.uniform(0, 255, 3), rng.uniform(0, 255, 3), rng.uniform(0, 2 * np.pi)
    rows, columns = np.mgrid[0:STORED_HEIGHT, 0:STORED_WIDTH]
    slope = np.cos(angle) * columns / STORED_WIDTH + np.sin(angle) * rows / STORED_HEIGHT
    slope = (slope - slope.min()) / np.ptp(slope)
    picture = first + (second - first) * slope[..., None] * (rng.random() < .6)
    picture = picture + rng.normal(0, rng.uniform(0, 9), (STORED_HEIGHT, STORED_WIDTH, 1))
    if rng.random() < .35:
        blotches = rng.normal(0, 30, (rng.integers(3, 14), rng.integers(3, 10), 3)).astype(np.float32)
        picture = picture + cv2.resize(blotches, (STORED_WIDTH, STORED_HEIGHT), interpolation=cv2.INTER_CUBIC)
    return np.clip(picture, 0, 255).astype(np.uint8), np.zeros((STORED_HEIGHT, STORED_WIDTH), np.uint8)


def product_photos():
    """Every third product stays out, to check that the network learned the idea and not the pictures."""
    products = sorted(path for path in (Path(__file__).parent.parent / "static" / "img" / "gallery").iterdir() if path.is_dir())
    return [photo for index, product in enumerate(products) if index % 3 for photo in sorted(product.glob("*.webp"))]


if __name__ == "__main__":
    chosen, generator = random.Random(21).sample(empty_photos(), PHOTOS), np.random.default_rng(21)
    with ThreadPoolExecutor(48) as pool:
        for photo in pool.map(fetch, chosen):
            save("nobody", photo.stem, *cut_out(read_photo(photo), generator))
    for number in range(PLAIN):
        save("nobody", f"plain{number}", *plain_area(generator))
    products = product_photos()
    for photo in products:
        for piece in (1, 2):
            save("cloth", f"{photo.parent.name}-{photo.stem}-{piece}", *cut_out(read_photo(photo), generator))
    print(PHOTOS + PLAIN, "lessons without a person and", 2 * len(products), "with cloth alone")
