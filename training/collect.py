"""Chooses and downloads photos of clothed people, with outlines drawn by people, from Open Images V7.

python collect.py train         about 24,000 photos for the lessons (around 9 GB)
python collect.py exam          about 800 photos from the validation and test splits, for the exam only
"""
import collections
import csv
import json
import random
import struct
import sys
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor

from common import WORK

OPEN_IMAGES = "https://storage.googleapis.com/openimages"
PHOTOS = "https://open-images-dataset.s3.amazonaws.com"
TROUSERS = {"Trousers", "Jeans", "Shorts", "Skirt", "Miniskirt"}
PEOPLE = {"Man", "Woman", "Person"}


def download(url, start=None, end=None):
    headers = {} if start is None else {"Range": f"bytes={start}-{end}"}
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:
                return response.read()
        except OSError as error:
            problem = error
            time.sleep(.5 * (attempt + 1))
    raise problem


def saved(name, url):
    path = WORK / "lists" / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(download(url))
    return path


class RemoteZip:
    """Reads single files from a zip on the web. The mask archives hold 2.7 million files, and few are needed."""

    def __init__(self, url):
        self.url = url
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as response:
            size = int(response.headers["Content-Length"])
        tail = download(url, max(0, size - 70000), size - 1)
        end = tail.rfind(b"PK\x05\x06")
        count, length, offset = struct.unpack("<HII", tail[end + 10:end + 20])
        if offset == 0xffffffff or count == 0xffff:
            locator = tail.rfind(b"PK\x06\x07")
            position = struct.unpack("<Q", tail[locator + 8:locator + 16])[0]
            length, offset = struct.unpack("<QQ", download(url, position, position + 100)[40:56])
        directory, step = b"", 32 * 1024 * 1024
        for start in range(offset, offset + length, step):
            directory += download(url, start, min(offset + length, start + step) - 1)
        self.entries, at = {}, 0
        while directory[at:at + 4] == b"PK\x01\x02":
            method, = struct.unpack("<H", directory[at + 10:at + 12])
            packed, full = struct.unpack("<II", directory[at + 20:at + 28])
            name_length, extra_length, comment_length = struct.unpack("<HHH", directory[at + 28:at + 34])
            start, = struct.unpack("<I", directory[at + 42:at + 46])
            name = directory[at + 46:at + 46 + name_length].decode()
            extra = directory[at + 46 + name_length:at + 46 + name_length + extra_length]
            while len(extra) >= 4:                               # sizes over 4 GB live in the extra field
                kind, size = struct.unpack("<HH", extra[:4])
                values = extra[4:4 + size]
                if kind == 1:
                    if full == 0xffffffff:
                        values = values[8:]
                    if packed == 0xffffffff:
                        packed, values = struct.unpack("<Q", values[:8])[0], values[8:]
                    if start == 0xffffffff:
                        start, = struct.unpack("<Q", values[:8])
                extra = extra[4 + size:]
            self.entries[name] = start, packed, method
            at += 46 + name_length + extra_length + comment_length

    def read(self, name):
        start, packed, method = self.entries[name]
        data = download(self.url, start, start + 430 + packed)
        name_length, extra_length = struct.unpack("<HH", data[26:30])
        data = data[30 + name_length + extra_length:][:packed]
        return zlib.decompress(data, -15) if method == 8 else data


def outlines(split):
    """Every outlined person or garment of a split, grouped by photo."""
    names = dict(csv.reader(saved("classes.csv", f"{OPEN_IMAGES}/v5/class-descriptions-boxable.csv").open(encoding="utf-8")))
    file = f"{split}-annotations-object-segmentation.csv"
    photos = collections.defaultdict(list)
    for row in csv.DictReader(saved(file, f"{OPEN_IMAGES}/v5/{file}").open(encoding="utf-8")):
        kind = names.get(row["LabelName"])
        if kind in TROUSERS | PEOPLE | {"Dress"}:
            box = [float(row[key]) for key in ("BoxXMin", "BoxXMax", "BoxYMin", "BoxYMax")]
            photos[row["ImageID"]].append({"kind": kind, "mask": row["MaskPath"], "box": box})
    return photos


def owner(garment, people):
    """The smallest outlined person who contains this garment."""
    left, right, top, bottom = garment["box"]
    best, least = None, 9.
    for person in people:
        x0, x1, y0, y1 = person["box"]
        width, height = x1 - x0, y1 - y0
        shared = max(0, min(right, x1) - max(left, x0)) * max(0, min(bottom, y1) - max(top, y0))
        if height < .42 or shared < .93 * (right - left) * (bottom - top) or height < 1.15 * (bottom - top) or width / height > 1.1:
            continue
        if width * height < least:
            best, least = person, width * height
    return best


def choose(split, limits, per_photo=2):
    chosen, used, counts = [], collections.Counter(), collections.Counter()
    pairs = []
    for photo, items in outlines(split).items():
        people = [item for item in items if item["kind"] in PEOPLE]
        for garment in items:
            if garment["kind"] in PEOPLE:
                continue
            tall = garment["box"][3] - garment["box"][2]
            if tall >= (.08 if garment["kind"] in ("Shorts", "Miniskirt") else .17):
                pairs.append({"split": split, "photo": photo, "garment": garment, "person": owner(garment, people)})
    random.Random(3).shuffle(pairs)
    pairs.sort(key=lambda pair: pair["person"] is None)          # an outlined person makes a better lesson
    for pair in pairs:
        kind = pair["garment"]["kind"]
        if used[pair["photo"]] < per_photo and counts[kind] < limits.get(kind, 0):
            used[pair["photo"]] += 1
            counts[kind] += 1
            chosen.append(pair)
    print(split, dict(counts))
    return chosen


def fetch(pairs):
    folders = WORK / "photos", WORK / "masks"
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)
    masks = {(pair["split"], item["mask"]) for pair in pairs for item in (pair["garment"], pair["person"]) if item}
    archives = sorted({(split, name[0]) for split, name in masks})
    with ThreadPoolExecutor(16) as pool:
        zips = dict(zip(archives, pool.map(
            lambda key: RemoteZip(f"{OPEN_IMAGES}/v5/{key[0]}-masks/{key[0]}-masks-{key[1]}.zip"), archives)))

    def photo(key):
        path = folders[0] / f"{key[1]}.jpg"
        if not path.exists():
            path.write_bytes(download(f"{PHOTOS}/{key[0]}/{key[1]}.jpg"))

    def mask(key):
        path = folders[1] / key[1]
        if not path.exists():
            path.write_bytes(zips[key[0], key[1][0]].read(key[1]))

    with ThreadPoolExecutor(48) as pool:
        list(pool.map(photo, {(pair["split"], pair["photo"]) for pair in pairs}))
        list(pool.map(mask, masks))


if __name__ == "__main__":
    use = sys.argv[1]
    if use == "train":
        pairs = choose("train", {"Trousers": 9000, "Jeans": 7600, "Shorts": 2600, "Skirt": 2000, "Miniskirt": 1000, "Dress": 2600})
    else:
        limits = {"Trousers": 140, "Jeans": 140, "Shorts": 60, "Dress": 50, "Skirt": 20, "Miniskirt": 6}
        pairs = choose("validation", limits, 1) + choose("test", limits, 1)
    pairs = pairs[:int(sys.argv[2])] if len(sys.argv) > 2 else pairs
    fetch(pairs)
    (WORK / f"{use}.json").write_text(json.dumps(pairs))
    print(len(pairs), "photos ready")
