"""Step 1: combine the FoodBD and PUST labelled photos into one YOLO dataset.

    python make_dataset.py <FoodBD folder> <PUST yolo_detect folder>

Writes training/data/ (links to the photos, one label file per photo, data.yaml).
The original photos and labels are only read, never changed.
"""
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOODBD, PUST = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()

FOODBD_NAMES = eval(re.search(r'names: (\[.*\])', (FOODBD / 'data.yaml').read_text()).group(1))
PUST_NAMES = ['chaa', 'chola', 'chop', 'daal', 'egg', 'fish', 'mashed_potato', 'matha', 'meat', 'puri', 'rice',
              'ruti', 'salad', 'singara', 'vegetable', 'vegetable_roll']
# The same food has different names in the two datasets (and peyaju is spelled two ways in FoodBD).
SAME = {'piyaju': 'peyaju', 'chaa': 'cha', 'chop': 'chop-alu', 'mashed_potato': 'potato-mashed', 'vegetable_roll': 'roll'}
NAMES = sorted({SAME.get(n, n) for n in FOODBD_NAMES + PUST_NAMES})


def boxes(label_file, names):
    """Turn each polygon into a box: class, centre x, centre y, width, height."""
    result = []
    for line in label_file.read_text().splitlines():
        values = line.split()
        if len(values) < 7:
            continue
        points = [min(max(float(v), 0), 1) for v in values[1:]]
        xs, ys = points[0::2], points[1::2]
        name = names[int(values[0])]
        box = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys))
        result.append((NAMES.index(SAME.get(name, name)), *box))
    return result


counts = {}
for split in ('train', 'valid', 'test'):
    images, labels = HERE / 'data' / split / 'images', HERE / 'data' / split / 'labels'
    images.mkdir(parents=True, exist_ok=True)
    labels.mkdir(parents=True, exist_ok=True)
    listed, counts[split], used = [], Counter(), set()
    for root, names in ((FOODBD, FOODBD_NAMES), (PUST, PUST_NAMES)):
        for photo in sorted((root / split / 'images').iterdir()):
            source = photo.name.split('_jpg.rf.')[0]
            label_file = root / split / 'labels' / (photo.stem + '.txt')
            if source in used or not label_file.is_file():  # PUST has 3 edited copies of each photo: keep one
                continue
            used.add(source)
            found = boxes(label_file, names)
            (labels / (photo.stem + '.txt')).write_text('\n'.join(' '.join(f'{v:.6g}' for v in b) for b in found))
            link = images / photo.name
            if not link.exists():
                link.symlink_to(photo)
            listed.append((link, {b[0] for b in found}))
            counts[split].update({b[0] for b in found})
    lines = []
    for link, classes in listed:
        # Photos with a rare food are shown up to 3 times per round, so the model does not ignore that food.
        rarest = min((counts[split][c] for c in classes), default=999)
        lines += [str(link)] * ((3 if rarest < 40 else 2 if rarest < 80 else 1) if split == 'train' else 1)
    (HERE / 'data' / f'{split}.txt').write_text('\n'.join(lines))
    print(split, 'photos:', len(listed), 'with repeats:', len(lines))

(HERE / 'data' / 'data.yaml').write_text(
    f"path: {HERE / 'data'}\ntrain: train.txt\nval: valid.txt\ntest: test.txt\nnames: {NAMES}\n")
print(len(NAMES), 'foods:', ', '.join(NAMES))
