"""Writes the trained network in the format the shop's browser code reads: static/models/lungi-parts.tflite."""
import gc
import os
import sys
import types
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import numpy as np
import tensorflow as tf
from tensorflow.python.framework.convert_to_constants import convert_variables_to_constants_v2

from common import CLASSES, HEIGHT, WIDTH, WORK
from network import build

TARGET = Path(__file__).parent.parent / "static" / "models" / "lungi-parts.tflite"


def convert(model):
    """Half-precision numbers: a quarter of the training size and no visible difference."""
    picture = tf.TensorSpec((1, HEIGHT, WIDTH, 3), tf.float32, name="image")
    frozen = convert_variables_to_constants_v2(tf.function(lambda x: model(x, training=False)).get_concrete_function(picture))
    converter = tf.lite.TFLiteConverter.from_concrete_functions([frozen])
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.target_spec.supported_types = [tf.float16]
    return converter.convert()


def describe(content):
    """Adds what MediaPipe's ImageSegmenter needs to know: the colour range and the class names."""
    try:
        from mediapipe.tasks.python.metadata import metadata as _  # noqa: F401
    except ModuleNotFoundError:
        # Newer packages leave out one native helper, which only reports the oldest parser version.
        for name in ("mediapipe.tasks.cc", "mediapipe.tasks.cc.metadata", "mediapipe.tasks.cc.metadata.python"):
            sys.modules[name] = types.ModuleType(name)
        helper = types.ModuleType("version")
        helper.GetMinimumMetadataParserVersion = lambda buffer: "1.0.0"
        sys.modules["mediapipe.tasks.cc.metadata.python"]._pywrap_metadata_version = helper
    from mediapipe.tasks.python.metadata.metadata_writers import image_segmenter, metadata_writer

    labels = metadata_writer.Labels().add(CLASSES)
    writer = image_segmenter.MetadataWriter.create(bytearray(content), [0.], [255.], labels, image_segmenter.Activation.SOFTMAX)
    described = writer.populate()[0]
    del writer
    gc.collect()                                 # its temporary files must go before Python shuts down
    return described


if __name__ == "__main__":
    network, _ = build(pretrained=False)
    network.load_weights(str(WORK / f"lungi-parts-{WIDTH}.weights.h5"))
    content = convert(network)
    reader = tf.lite.Interpreter(model_content=content)
    reader.allocate_tensors()
    sample = np.random.default_rng(1).random((1, HEIGHT, WIDTH, 3), np.float32)
    reader.set_tensor(reader.get_input_details()[0]["index"], sample)
    reader.invoke()
    change = np.abs(tf.nn.softmax(reader.get_tensor(reader.get_output_details()[0]["index"])) - tf.nn.softmax(network(sample, training=False))).max()
    assert change < .02, f"The exported network differs by {change:.3f}."
    TARGET.parent.mkdir(exist_ok=True)
    TARGET.write_bytes(describe(content))
    print(f"{TARGET.name}: {TARGET.stat().st_size / 1e6:.1f} MB, largest change {change:.4f}")
