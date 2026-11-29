#!/usr/bin/env python3
"""Track face boxes on a new non-looping LivePortrait sequence for MuseTalk."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import uniform_filter1d

from fp_common import detect_face, sess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('motion', type=Path)
    args = parser.parse_args()
    root = args.motion
    info = json.loads((root / 'loop.json').read_text())
    paths = sorted((root / 'frames').glob('*.png'))
    if len(paths) != info['frames'] or info['fps'] != 25 or info.get('loop') is not False:
        raise SystemExit('Expected a complete, non-looping 25 fps presenter sequence.')
    detector = sess('yoloface_8n.onnx')
    boxes, points = [], []
    for path in paths:
        frame = cv2.imread(str(path))
        if frame is None:
            raise SystemExit(f'Unreadable presenter frame: {path}')
        box, keypoints, score = detect_face(frame, detector)
        if score < .7:
            raise SystemExit(f'Face tracking failed on {path.name} (confidence {score:.2f}).')
        boxes.append(box)
        points.append(keypoints)
    np.savez(root / 'faces.tmp.npz', boxes=uniform_filter1d(boxes, 7, axis=0, mode='nearest'),
             kps=uniform_filter1d(points, 7, axis=0, mode='nearest'))
    (root / 'faces.tmp.npz').replace(root / 'faces.npz')
    print(f'Tracked {len(paths)} presenter frames.')


if __name__ == '__main__':
    main()
