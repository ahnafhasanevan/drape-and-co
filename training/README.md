# How the automatic fit was made

The photo try-on uses two things that were made for this shop. Both live in `static/models`, and the scripts in this folder made them. The shop never runs these scripts.

| File | What it is | Made by |
| --- | --- | --- |
| `lungi-parts.tflite` | A CNN that says what every pixel of a person is: shirt, lower garment, arm, leg, shoe, head, or something else | `collect.py`, `lessons.py`, `dress.py`, `nobody.py`, `train.py`, `export.py` |
| `lungi-drapes.bin` | A lungi on a standing body in eight versions, from a cloth simulation. It knows how much sky every point of every fold sees, and which of 48 places for the sun | `cloth/make_drapes.py` |

## From a photo to a fitted lungi

1. **Find the person.** MediaPipe Pose finds 33 body points. If nobody is found, the shop looks closer at parts of the photo, for people who stand far away. If the photo is cut off at the neck, it reads the body from the clothes instead.
2. **Understand the clothes.** The CNN looks at the area from the shoulders to the feet. It shows where the shirt ends, where the legs are, and which pixels are hands. If this does not match the body points, the shop asks for another photo instead of guessing.
3. **Look at the colours.** The CNN works on a small copy of the photo, and dark trousers in front of a dark wall confuse it. Near every edge, the real colours of shirt, old clothes and wall therefore have a say too. The colour of a hand also helps to find its fingers, which are too thin for the CNN.
4. **Measure.** The body points and the outline of the legs give the size of a metre in the photo, the waist, the ankles, the way the person faces and how the feet stand.
5. **Hang the cloth.** The simulated pose that fits best is turned the same way and bent to the person's outline. It covers the old clothes. Between the points that push it outwards the side runs straight, because hanging cloth has no dents. The hem ends at each ankle, so it slopes a little when one foot stands closer to the camera, and both feet stay visible.
6. **Read the light.** Bare arms and shins are round, so their shading shows where the sun stands and how hard its light is. The surroundings tell how bright the light is, and pale grey things which colour it has.
7. **Paint.** The fabric is laid along the threads of the cloth. The same sun lights the folds, and shirt and hands throw their shadow on them. Shirt, hands and held things stay in front.

## Why the cloth is simulated and not drawn by a second network

A network that learns to draw cloth learns the average of its examples, and the average of many folds is a blur. It would also need thousands of photos of people in lungis, before and after, which do not exist. A simulation follows the threads, so its folds are sharp, and any fabric in the shop can be laid on it.

## The CNN

- **Shape:** a MobileNetV2 encoder that already knows edges and textures from ImageNet, and a small decoder that works back up to every pixel. Its last layers compare the answer with the photo and pull the borders into place. It has 2.1 million parameters and reads 192 × 288 pixels. The shop asks it twice, the second time in the mirror, and takes the mean.
- **Ordinary lessons:** about 15,000 pictures of single people. People outlined the garments and persons for [Open Images V7](https://storage.googleapis.com/openimages/web/index.html). Google's six-part selfie model adds skin, hair and shoes. Pixels where the two disagree teach nothing. Neither do the clothes of people beside the wearer, because the selfie model cannot tell their trousers from a shirt. For 3,655 of these pictures, a larger open clothes model also corrected where shirt and trousers end. The scripts leave that step out, because it changed only 0.3% of the pixels.
- **Lungi lessons:** public photo collections hardly contain lungis, so the network first took a lungi for background. The first version of the fitter therefore helped to train the next version of the network. It dressed 174 adults from the ordinary lessons in simulated lungis, eight times each, in different fabrics and turns. Everything it painted is a lower garment, so the right answer is known exactly. The adults were checked by eye and are listed in `adults.txt`. Six pictures of the shop's own AI-made models, who already wear lungis, complete these lessons.
- **Lessons without anyone:** 1,820 pictures of rooms, animals, food and plain walls, mostly from [COCO 2017](https://cocodataset.org), and 240 pieces of the shop's product photos. Without them, the network found a person in any grey wall.
- **Variety:** every lesson is shown moved, turned, mirrored, recoloured, blurred, noisy, in shadow or badly compressed, so that ordinary phone photos hold no surprises. Some show shirt and trousers in one colour, checks printed on the clothes, or a post behind the legs, because these confused the first version.
- **Exam:** photos from the validation and test splits, which are never used for lessons, compared with outlines drawn by people.

| Garment | Photos | Median overlap | Mean overlap |
| --- | --- | --- | --- |
| Jeans | 83 | 87.4% | 81.6% |
| Shorts | 38 | 85.3% | 77.9% |
| Trousers | 119 | 83.8% | 79.6% |
| Dress | 35 | 82.5% | 77.5% |
| Skirt | 19 | 79.9% | 74.5% |
| **All** | **294** | **84.3%** | **79.4%** |

Median overlap is the shared area divided by the joint area of the network's outline and the human one. 100% would be a perfect match. The colour step then adds cloth that the network left out and moves the border between shirt and trousers. Photos in which more than 15% of the old clothes would stay uncovered fall from 25% to 16%.

A network that reads 256 × 384 pixels was also trained, but only for 20 minutes. It drew slightly finer borders but took checked shorts for a shirt and lost camouflage trousers in the grass, so the smaller one stayed.

The weights in the shop were trained in several runs, about three hours in total, because the lessons grew along the way. `train.py` puts the same steps into two stages. A fresh run gives a similar network, not an identical one.

## How well the whole try-on works

Overlap alone does not show whether a picture looks right, so the finished try-on was also checked by eye.

- **25 photos of adults that nobody had looked at before.** They were chosen before the first run, and all were dressed. One correction followed from them. Then each result was judged up close beside its photo: 17 looked right, 4 had a small flaw and 4 a clear one. In all four clear cases a dog, a case or luggage was in front of the legs or right beside them.
- **11 phone photos in hard sun and under clouds**, with shorts, checks, camouflage and black clothes. They showed what the first version did badly: dents in the sides, a straight hem that hid one foot, flat light, and old clothes left beside hands. The second version was built with them, so they no longer count as a test. All 11 now look right, except that a thin strip of the old trousers still shows beside one arm.
- **128 photos used while building it**, among them close, distant, turned, cropped, headless, dark and black-and-white ones. 126 were dressed.
- **76 pictures without anyone**, such as rooms, animals and folded cloth. 75 were declined. A railway engine was not.

Known limits:

- Seated people are declined, because the simulation only knows standing bodies.
- If shirt and trousers have the same busy pattern, like a camouflage uniform, parts of the shirt may be covered.
- A bag or an animal in front of the legs or right beside them may be partly covered, make the lungi too wide, or hide where the hem belongs.
- People less than about 80 pixels tall are declined.
- A photo from behind without the head is dressed as if from the front.

## Run it again

The scripts need Python 3.11, Node.js for `dress.py`, about 12 GB of disk space, and no graphics card. About 3 GB of free memory is enough.

```powershell
python -m venv training\work\venv
training\work\venv\Scripts\pip install -r training\requirements.txt
training\work\venv\Scripts\python training\collect.py train
training\work\venv\Scripts\python training\lessons.py
training\work\venv\Scripts\python training\dress.py
training\work\venv\Scripts\python training\nobody.py
training\work\venv\Scripts\python training\train.py
training\work\venv\Scripts\python training\export.py
training\work\venv\Scripts\python training\collect.py exam
training\work\venv\Scripts\python training\exam.py
```

`python training/train.py 2` runs both stages for two minutes, which is enough to see that everything works. Downloads and results go to `training/work`, which Git ignores.

`python training/cloth/make_drapes.py --look` repeats the cloth simulation in about five minutes and draws all versions to `training/work/drapes.png`. It needs the `g++` compiler.

## Sources

- Open Images V7: annotations by Google LLC under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), photos listed as [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/). No training photo is part of this repository.
- COCO 2017: annotations by the COCO Consortium under CC BY 4.0, photos from Flickr under their own Creative Commons licences.
- Clothes model for sharper borders: [cloth-segmentation](https://github.com/levindabhi/cloth-segmentation) by Levin Dabhi, MIT License. It is not part of this repository.
- MobileNetV2 ImageNet weights from Keras Applications, and the MediaPipe pose and selfie models: Apache License 2.0.
