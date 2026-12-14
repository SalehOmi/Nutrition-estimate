"""Step 2 on a Mac: the same training in short rounds.

PyTorch on a Mac keeps more and more memory while YOLO trains. So each round trains on a random
half of the photos in a fresh process, which gives the memory back, and the next round continues.
Stop with Ctrl+C at any time; run it again to continue.
"""
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAST = HERE / 'runs' / 'all_foods' / 'weights' / 'last.pt'
DONE = HERE / 'runs' / 'finished.txt'
ROUNDS = 100


def one_round():
    import torch
    from ultralytics import YOLO

    def after_batch(trainer):
        trainer.batch_number = getattr(trainer, 'batch_number', 0) + 1
        if trainer.batch_number % 10 == 0:
            torch.mps.empty_cache()
            if shutil.disk_usage(HERE).free < 1.2e9:  # macOS uses the disk when memory is full
                print('\nDisk almost full: this round was stopped.', flush=True)
                os._exit(1)

    def after_save(trainer):
        if trainer.epoch + 1 < trainer.epochs and not trainer.stop:
            print(f'\nROUND {trainer.epoch + 1} mAP50 {trainer.metrics["metrics/mAP50(B)"]:.3f}', flush=True)
            os._exit(0)

    model = YOLO(LAST if LAST.exists() else 'yolo11n.pt')
    model.add_callback('on_train_batch_end', after_batch)
    model.add_callback('on_model_save', after_save)
    if LAST.exists():
        model.train(resume=True)
    else:
        model.train(data=HERE / 'data' / 'data.yaml', project=HERE / 'runs', name='all_foods', exist_ok=True,
                    epochs=ROUNDS, patience=25, imgsz=512, batch=8, workers=0, close_mosaic=15,
                    optimizer='AdamW', lr0=0.001, warmup_epochs=2,
                    degrees=10, flipud=0.3, plots=False, amp=False, device='mps')
    DONE.write_text('done')


if __name__ == '__main__':
    if '--round' in sys.argv:
        one_round()
        sys.exit()
    every_photo = HERE / 'data' / 'train_all.txt'
    if not every_photo.exists():
        shutil.copy(HERE / 'data' / 'train.txt', every_photo)
    photos = every_photo.read_text().splitlines()
    while not DONE.exists():
        # macOS needs a moment to give back the disk space the last round used as memory.
        for _ in range(60):
            if shutil.disk_usage(HERE).free > 3.5e9:
                break
            time.sleep(10)
        else:
            sys.exit('STOPPED: less than 3.5 GB of disk space is free.')
        (HERE / 'data' / 'train.txt').write_text('\n'.join(random.sample(photos, len(photos) // 2)))
        if subprocess.run([sys.executable, __file__, '--round']).returncode:
            sys.exit('STOPPED: the last round failed.')
    print('FINISHED')
