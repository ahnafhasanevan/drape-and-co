"""The lungi network: a small CNN that names the body part or garment at every pixel."""
from tensorflow import keras

from common import CLASSES, HEIGHT, WIDTH

layers = keras.layers


def separable(x, channels, name, size=3):
    """A cheap convolution: look around in each channel, then mix the channels."""
    x = layers.DepthwiseConv2D(size, padding="same", use_bias=False, name=f"{name}_look")(x)
    x = layers.BatchNormalization(name=f"{name}_look_norm")(x)
    x = layers.ReLU(6., name=f"{name}_look_relu")(x)
    x = layers.Conv2D(channels, 1, use_bias=False, name=f"{name}_mix")(x)
    x = layers.BatchNormalization(name=f"{name}_mix_norm")(x)
    return layers.ReLU(6., name=f"{name}_mix_relu")(x)


def build(height=HEIGHT, width=WIDTH, pretrained=True):
    """MobileNetV2 reads the picture down to a coarse summary. The decoder works back up to every pixel.

    A few small layers then compare the answer with the photo in full size and pull the borders into place.
    """
    picture = keras.Input((height, width, 3), name="image")               # colours from 0 to 1
    x = layers.Rescaling(2., offset=-1., name="scale")(picture)
    mobile_net = keras.applications.MobileNetV2(
        input_shape=(height, width, 3), include_top=False, weights="imagenet" if pretrained else None,
    )
    stages = ["block_1_expand_relu", "block_3_expand_relu", "block_6_expand_relu", "block_13_expand_relu", "block_16_project_BN"]
    encoder = keras.Model(mobile_net.input, [mobile_net.get_layer(name).output for name in stages], name="encoder")
    *details, summary = encoder(x, training=False)

    y = separable(summary, 160, "summary")
    whole = layers.GlobalAveragePooling2D(keepdims=True, name="whole")(y)
    y = layers.Multiply(name="focus")([y, layers.Conv2D(160, 1, activation="sigmoid", name="gate")(whole)])
    for step, (detail, channels, kept) in enumerate(zip(reversed(details), (128, 96, 64, 40), (96, 64, 40, 24)), 1):
        y = layers.UpSampling2D(2, interpolation="bilinear", name=f"up{step}")(y)
        detail = layers.Conv2D(kept, 1, use_bias=False, name=f"detail{step}")(detail)
        detail = layers.BatchNormalization(name=f"detail{step}_norm")(detail)
        detail = layers.ReLU(6., name=f"detail{step}_relu")(detail)
        y = layers.Concatenate(name=f"join{step}")([y, detail])
        y = separable(separable(y, channels, f"up{step}a"), channels, f"up{step}b")
    y = layers.Conv2D(len(CLASSES), 3, padding="same", name="half_size")(y)
    y = layers.UpSampling2D(2, interpolation="bilinear", name="full_size")(y)

    z = layers.Concatenate(name="compare")([x, y])
    z = layers.Conv2D(16, 3, padding="same", use_bias=False, name="border")(z)
    z = layers.ReLU(6., name="border_relu")(layers.BatchNormalization(name="border_norm")(z))
    z = separable(separable(z, 16, "border_a"), 16, "border_b", 5)
    z = layers.Conv2D(len(CLASSES), 1, kernel_initializer="zeros", name="correction")(z)
    return keras.Model(picture, layers.Add(name="scores")([y, z]), name="lungi_parts"), encoder
