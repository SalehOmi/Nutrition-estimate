"""Recognises food in a photo. The models are YOLO models saved as ONNX files in models/."""
from __future__ import annotations

from collections import Counter

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from backend.paths import MODELS

ONE_DISH = MODELS / 'one_dish.onnx'    # says which of 19 dishes the whole photo shows
ALL_FOODS = MODELS / 'all_foods.onnx'  # finds every food on a plate, made by training/train.py

# The models use some names that differ from nutrition_per_100g.csv.
APP_NAMES = {'hilsh_fish': 'hilsha_fish', 'kebab': 'kabab', 'potato-mashed': 'mashed_potato'}


def load(path):
    """Return (model, {class number: food name})."""
    import ast

    import onnxruntime
    model = onnxruntime.InferenceSession(str(path), providers=['CPUExecutionProvider'])
    names = ast.literal_eval(model.get_modelmeta().custom_metadata_map['names'])
    return model, {number: APP_NAMES.get(name, name) for number, name in names.items()}


def _run(model, image):
    pixels = np.asarray(image, dtype=np.float32).transpose(2, 0, 1)[None] / 255
    return model.run(None, {model.get_inputs()[0].name: pixels})[0][0]


def name_dish(loaded, photo, top=3):
    """[(food, probability)] for a photo of one dish, best first."""
    model, names = loaded
    photo = ImageOps.exif_transpose(photo).convert('RGB')
    size = tuple(model.get_inputs()[0].shape[2:])
    scores = _run(model, ImageOps.fit(photo, size, Image.BILINEAR))
    return [(names[int(i)], float(scores[i])) for i in scores.argsort()[::-1][:top]]


def name_several(loaded, photo, confidence=0.8):
    """[(food, probability)] for a photo with several foods, best first.

    The one-dish model gives one name per picture, so it looks at the whole photo and at nine
    overlapping parts of it. A part only counts when the model is quite sure.
    """
    model, names = loaded
    photo = ImageOps.exif_transpose(photo).convert('RGB')
    w, h = photo.size
    views = [photo] + [photo.crop((int(x * w), int(y * h), int((x + .5) * w), int((y + .5) * h)))
                       for x in (0, .25, .5) for y in (0, .25, .5)]
    size = tuple(model.get_inputs()[0].shape[2:])
    best = {}
    for number, view in enumerate(views):
        scores = _run(model, ImageOps.fit(view, size, Image.BILINEAR))
        food, score = names[int(scores.argmax())], float(scores.max())
        if score >= (0.6 if number == 0 else confidence):
            best[food] = max(score, best.get(food, 0))
    return sorted(best.items(), key=lambda item: -item[1])


def _overlap(a, b):
    """How much two boxes cover each other: 0 = not at all, 1 = the same box."""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0
    both = width * height
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)


def find_foods(loaded, photo, confidence=0.25):
    """Find every food on a plate: ([(food, confidence, box)], photo with the boxes drawn on it)."""
    model, names = loaded
    photo = ImageOps.exif_transpose(photo).convert('RGB')
    size = model.get_inputs()[0].shape[2]
    scale = size / max(photo.size)
    small = photo.resize((max(1, round(photo.width * scale)), max(1, round(photo.height * scale))), Image.BILINEAR)
    left, top = (size - small.width) // 2, (size - small.height) // 2
    square = Image.new('RGB', (size, size), (114, 114, 114))
    square.paste(small, (left, top))

    found, drawn = [], photo.copy()
    pen, line = ImageDraw.Draw(drawn), max(2, max(photo.size) // 250)
    for x1, y1, x2, y2, score, number in sorted(_run(model, square), key=lambda row: -row[4]):
        if score < confidence:
            continue
        box = [(x1 - left) / scale, (y1 - top) / scale, (x2 - left) / scale, (y2 - top) / scale]
        box = [float(min(max(v, 0), limit)) for v, limit in zip(box, photo.size * 2)]
        food = names[int(number)]
        if any(_overlap(box, other) > 0.8 for _, _, other in found):
            continue  # a second name for the same item: counting it again would double its calories
        found.append((food, float(score), box))
        pen.rectangle(box, outline='#ff633d', width=line)
        pen.text((box[0] + line + 2, box[1] + line + 2), food, fill='white', stroke_width=2, stroke_fill='black',
                 font_size=max(12, max(photo.size) // 40))
    return found, drawn


def count_foods(found):
    """{'rice': 1, 'singara': 2}: how many pieces of each food were found."""
    return Counter(food for food, _, _ in found)
