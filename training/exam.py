"""Compares the network with garments outlined by people, on photos from splits that were never used for lessons."""
import json
from collections import defaultdict

import cv2
import numpy as np
import tensorflow as tf

from common import HEIGHT, LOWER, TOP, WIDTH, WORK, person_window, pose_model, read_photo, to_mediapipe, window
from export import TARGET


def best_person(landmarks, garment):
    """The standing person whose thighs lie on the outlined garment."""
    rows, columns = garment.shape
    best, most = None, .6
    for person in landmarks:
        joints = np.array([[p.x * columns, p.y * rows] for p in person])
        shoulder, hip, knee = joints[11:13].mean(0), joints[23:25].mean(0), joints[25:27].mean(0)
        torso = np.hypot(*(hip - shoulder))
        if hip[1] - shoulder[1] < .6 * torso or knee[1] - hip[1] < .45 * torso:
            continue
        thighs = np.array([joints[side] * (1 - at) + joints[side + 2] * at for side in (23, 24) for at in (.1, .3, .5, .7)])
        thighs = thighs.round().astype(int)
        inside = thighs[((thighs >= 0) & (thighs < [columns, rows])).all(1)]
        share = garment[inside[:, 1], inside[:, 0]].mean() if len(inside) else 0
        if share > most:
            best, most = joints, share
    return best


def main():
    pose = pose_model(4)
    network = tf.lite.Interpreter(str(TARGET))
    network.allocate_tensors()
    source, target = network.get_input_details()[0]["index"], network.get_output_details()[0]["index"]

    def look(view):
        network.set_tensor(source, (view / 255).astype(np.float32)[None])
        network.invoke()
        scores = network.get_tensor(target)[0]
        shares = np.exp(scores - scores.max(-1, keepdims=True))
        return shares / shares.sum(-1, keepdims=True)

    results = defaultdict(list)
    for pair in json.loads((WORK / "exam.json").read_text()):
        image = read_photo(WORK / "photos" / f"{pair['photo']}.jpg")
        mask = cv2.imread(str(WORK / "masks" / pair["garment"]["mask"]), cv2.IMREAD_GRAYSCALE)
        if image is None or mask is None:
            continue
        rows, columns = image.shape[:2]
        garment = cv2.resize(mask, (columns, rows), interpolation=cv2.INTER_NEAREST) > 127
        joints = best_person(pose.detect(to_mediapipe(image)).pose_landmarks, garment)
        if joints is None:
            continue
        area = person_window(joints)
        picture = window(image, *area, WIDTH, HEIGHT)
        truth = window(garment.astype(np.uint8) * 255, *area, WIDTH, HEIGHT, outside=0) > 127
        in_photo = window(np.full((rows, columns), 255, np.uint8), *area, WIDTH, HEIGHT, outside=0) > 200
        # The shop looks twice, the second time in the mirror, and takes the mean.
        shares = look(picture) + look(picture[:, ::-1])[:, ::-1]
        # A dress is outlined as one piece, but the network calls its upper half a top.
        wanted = (TOP, LOWER) if pair["garment"]["kind"] == "Dress" else (LOWER,)
        guess = np.isin(shares.argmax(-1), wanted) & in_photo
        # Neighbours wear trousers too. Only the parts that touch the outlined garment are compared.
        count, pieces = cv2.connectedComponents(guess.astype(np.uint8))
        guess = np.isin(pieces, [k for k in range(1, count) if truth[pieces == k].mean() > .3])
        truth &= in_photo
        kind = pair["garment"]["kind"]
        results["Skirt" if kind == "Miniskirt" else kind].append((guess & truth).sum() / max(1, (guess | truth).sum()))
    results["All"] = [value for values in results.values() for value in values]
    for kind, values in results.items():
        print(f"{kind:10} {len(values):4} photos   median overlap {np.median(values):.1%}   mean {np.mean(values):.1%}")


if __name__ == "__main__":
    main()
