"""Shared pieces: the garment classes, the ready-made models, and how a person is cut out of a photo."""
import urllib.request
from pathlib import Path

import cv2
import numpy as np

WORK = Path(__file__).parent / "work"           # downloads, lessons and results; not part of the repository
CLASSES = ["background", "top", "lower garment", "arm", "leg", "foot", "head", "other"]
BACKGROUND, TOP, LOWER, ARM, LEG, FOOT, HEAD, OTHER = range(8)
UNSURE = 255                                     # pixels that teach nothing, because the sources disagree
WIDTH, HEIGHT = 192, 288                         # what the network sees
MARGIN = 1.302                                   # lessons are stored a little wider, to allow shifting and turning
STORED_WIDTH, STORED_HEIGHT = 334, 500

MODELS = {
    "pose": "pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task",
    "parts": "image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite",
}


def model_file(name):
    path = WORK / "models" / Path(MODELS[name]).name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(f"https://storage.googleapis.com/mediapipe-models/{MODELS[name]}", path)
    return str(path)


def pose_model(people=3, confidence=.35):
    from mediapipe.tasks.python import BaseOptions, vision
    return vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=model_file("pose")), num_poses=people,
        min_pose_detection_confidence=confidence, min_pose_presence_confidence=confidence,
    ))


def parts_model():
    """Google's six-part model. It knows skin, hair and clothes, but not a shirt from trousers."""
    from mediapipe.tasks.python import BaseOptions, vision
    return vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
        base_options=BaseOptions(model_asset_path=model_file("parts")),
        output_confidence_masks=True, output_category_mask=False,
    ))


def to_mediapipe(image):
    import mediapipe as mp
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(image))


def read_photo(path):
    image = cv2.imread(str(path))
    return None if image is None else cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def window(image, x, y, width, height, out_width, out_height, nearest=False, outside=None):
    """Copies a rectangle, which may reach outside the photo, at another size."""
    step_x, step_y = width / out_width, height / out_height
    shrink = max(step_x, step_y)
    if shrink > 1.5 and not nearest:
        rows, columns = image.shape[:2]
        size = max(1, round(columns / shrink)), max(1, round(rows / shrink))
        small = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        fx, fy = size[0] / columns, size[1] / rows
        return window(small, x * fx, y * fy, width * fx, height * fy, out_width, out_height, nearest, outside)
    matrix = np.float32([[step_x, 0, x + step_x / 2 - .5], [0, step_y, y + step_y / 2 - .5]])
    return cv2.warpAffine(
        image, matrix, (out_width, out_height),
        flags=(cv2.INTER_NEAREST if nearest else cv2.INTER_LINEAR) | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_REPLICATE if outside is None else cv2.BORDER_CONSTANT, borderValue=outside or 0,
    )


def person_window(points):
    """Shoulders to below the feet, 2:3. `partsWindow` in static/js/try-on-body.js must do exactly the same."""
    shoulder, hip = points[11:13].mean(0), points[23:25].mean(0)
    torso = max(1., np.hypot(*(hip - shoulder)))
    top = min(shoulder[1], hip[1] - .6 * torso) - .35 * torso
    bottom = max(points[27:33, 1].max() + .25 * torso, hip[1] + 1.75 * torso)
    across = points[[11, 12, 23, 24, 25, 26, 27, 28], 0]
    low, high, height = across.min(), across.max(), bottom - top
    width = max(height / 1.5, 1.35 * (high - low))
    height = max(height, width * 1.5)
    return (low + high) / 2 - width / 2, (top + bottom) / 2 - height / 2, width, height
