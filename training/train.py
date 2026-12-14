"""Step 2: train YOLO to find every food on a plate. Run make_dataset.py first.

For a computer with an NVIDIA GPU. On a Mac use train_on_mac.py.

Run it again after a stop (or a restart of the computer): it continues where it stopped.
"""
from pathlib import Path

import torch
from ultralytics import YOLO

HERE = Path(__file__).resolve().parent
LAST = HERE / 'runs' / 'all_foods' / 'weights' / 'last.pt'

if __name__ == '__main__':
    if LAST.exists():
        YOLO(LAST).train(resume=True)
    else:
        YOLO('yolo11n.pt').train(
            data=HERE / 'data' / 'data.yaml', project=HERE / 'runs', name='all_foods', exist_ok=True,
            epochs=60, patience=15,  # stop early when the validation score no longer improves (overfitting)
            imgsz=512, batch=8, workers=2, close_mosaic=10, degrees=10, flipud=0.3, plots=False,
            device=0 if torch.cuda.is_available() else 'cpu')
