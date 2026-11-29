#!/usr/bin/env python3
"""Run MuseTalk 1.5 in stages on a 6 GB GPU, preserving the animated portrait."""
import argparse
import gc
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d
import torch
from transformers import WhisperModel

ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / 'vendor/MuseTalk'
MODELS = VENDOR / 'models'
sys.path.insert(0, str(VENDOR))
from musetalk.models.unet import UNet
from musetalk.models.vae import VAE
from musetalk.utils.audio_processor import AudioProcessor
from fp_common import landmarks68, sess
sys.path.insert(0, str(ROOT / 'tools'))
from editorial import digest

FPS = 25
DEVICE = 'cuda'


def clear_gpu():
    gc.collect()
    torch.cuda.empty_cache()


def source_geometry(paths, boxes):
    fan = sess('2dfan4.onnx')
    tracks = []
    for index in range(0, len(paths), 3):
        frame = cv2.imread(str(paths[index]))
        points = landmarks68(frame, boxes[index], fan)
        chin = points[8, 1]
        x1, x2 = points[:, 0].min(), points[:, 0].max()
        top = 2 * points[29, 1] - chin
        lower = chin + 10
        tracks.append([x1, top, x2, lower, *points[48], *points[54]])
    tracks = gaussian_filter1d(np.asarray(tracks), 1, axis=0, mode='nearest')
    return np.stack([np.interp(np.arange(len(paths)), np.arange(len(tracks)) * 3, col)
                     for col in tracks.T], axis=1)


def mask_crop(shape, mouth):
    height, width = shape[:2]
    left, right = mouth
    center = (left + right) / 2
    lip_width = np.linalg.norm(left - right)
    mask = np.zeros((height, width), np.float32)
    cv2.ellipse(mask, tuple(np.rint(center + (0, lip_width * .15)).astype(int)),
                (round(lip_width * .83), round(lip_width * .65)), 0, 0, 360, 1, -1)
    return cv2.GaussianBlur(mask, (0, 0), max(2., lip_width * .08))[..., None]


def pause_envelope(audio, times):
    """Return to the closed-mouth portrait only during sustained quiet pauses."""
    proc = subprocess.run(
        ['ffmpeg', '-nostats', '-i', str(audio), '-af', 'silencedetect=n=-39dB:d=0.16',
         '-vn', '-f', 'null', '-'], check=True, capture_output=True, text=True)
    activity = np.ones(len(times), np.float32)
    start = None
    for kind, value in re.findall(r'silence_(start|end): ([\d.]+)', proc.stderr):
        timestamp = float(value)
        if kind == 'start':
            start = timestamp
        elif start is not None:
            indices = (times >= start) & (times <= timestamp)
            local = times[indices]
            # A fast release after a phrase and a short anticipatory mouth opening.
            taper = np.interp(local, [start, start + .06, timestamp - .05, timestamp],
                              [1, 0, 0, 1])
            activity[indices] = taper * taper * (3 - 2 * taper)
            start = None
    return activity


def cached_face_inputs(motion, paths, boxes, active, audio_sha256):
    """Prepare speech-frame latents once, then reuse them for timing-only repairs."""
    cache = motion / '.musetalk-inputs.npz'
    model_dir = MODELS / 'sd-vae'
    weights = model_dir / 'diffusion_pytorch_model.bin'
    weights_stat = weights.stat()
    key = hashlib.sha256()
    key.update(f'{audio_sha256}:{digest(Path(__file__))}:{digest(model_dir / "config.json")}:'
               f'{weights_stat.st_size}:{weights_stat.st_mtime_ns}'.encode())
    key.update(boxes.tobytes())
    key.update(active.tobytes())
    for path in paths:
        stat = path.stat()
        key.update(f'{path.name}:{stat.st_size}:{stat.st_mtime_ns};'.encode())
    cache_key = key.hexdigest()
    if cache.is_file():
        try:
            with np.load(cache, allow_pickle=False) as saved:
                if saved['key'].item() == cache_key:
                    geometry, inputs = saved['geometry'], saved['inputs']
                    if geometry.shape == (len(paths), 8) and inputs.shape == (len(active), 8, 32, 32):
                        print(f'Reused face latents for {len(active)} speech frames', flush=True)
                        return geometry, torch.from_numpy(inputs), None
        except (OSError, ValueError, KeyError):
            pass

    geometry = source_geometry(paths, boxes)
    clear_gpu()
    vae = VAE(str(model_dir))
    vae.vae.eval()
    inputs = np.empty((len(active), 8, 32, 32), dtype=np.float32)
    for index, frame_index in enumerate(active):
        x1, y1, x2, y2 = np.rint(geometry[frame_index, :4]).astype(int)
        frame = cv2.imread(str(paths[frame_index]))
        crop = cv2.resize(frame[y1:y2, x1:x2], (256, 256), interpolation=cv2.INTER_LANCZOS4)
        pair = [vae.preprocess_img(crop, half_mask=masked) for masked in (True, False)]
        encoded = vae.vae.encode(torch.cat(pair)).latent_dist.mode() * vae.scaling_factor
        inputs[index] = encoded.reshape(8, 32, 32).cpu().numpy()
        if index % 100 == 0:
            print(f'Encoded {index + 1}/{len(active)} speech frames', flush=True)
    vae.vae.to('cpu')
    clear_gpu()
    temp = cache.with_suffix('.tmp.npz')
    np.savez(temp, key=cache_key, geometry=geometry, inputs=inputs)
    temp.replace(cache)
    return geometry, torch.from_numpy(inputs), vae


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('motion', type=Path)
    parser.add_argument('audio', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--start', type=float, help='Start in the original narration, defaults to the motion range')
    parser.add_argument('--seconds', type=float)
    parser.add_argument('--conditioning-shift-frames', type=int, default=0)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    if args.seconds is not None and args.seconds <= 0:
        parser.error('--seconds must be positive')
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    paths = sorted((args.motion / 'frames').glob('*.png'))
    with np.load(args.motion / 'faces.npz') as tracks:
        boxes = tracks['boxes']
    metadata_path = args.motion / 'loop.json'
    meta = json.loads(metadata_path.read_text()) if metadata_path.is_file() else {}
    motion_start = meta.get('start_frame', 0)
    first = motion_start if args.start is None else round(args.start * FPS)
    start_in_motion = first - motion_start
    if not 0 <= start_in_motion < len(paths) or len(paths) != len(boxes):
        raise ValueError('Requested audio range does not have matching motion frames and face boxes.')
    audio_sha256 = digest(args.audio)
    audio_model = MODELS / 'whisper'
    whisper = WhisperModel.from_pretrained(str(audio_model), local_files_only=True).to(DEVICE).eval()
    processor = AudioProcessor(str(audio_model))
    features, length = processor.get_audio_feature(str(args.audio))
    prompts = processor.get_whisper_chunk(features, DEVICE, torch.float32, whisper, length, fps=FPS).cpu()
    del whisper
    clear_gpu()
    count = min(len(paths) - start_in_motion, len(prompts) - first)
    if args.seconds is not None:
        count = min(count, round(args.seconds * FPS))
    if count < 1:
        raise ValueError('Empty inference range')
    local_paths = paths[start_in_motion:start_in_motion + count]
    activity = pause_envelope(args.audio, (first + np.arange(count) + .5) / FPS)
    # This is exactly the set of frames where the original blend is nonzero.
    active = np.flatnonzero(activity > 0)
    if len(active) == 0:
        raise ValueError('The selected range is entirely quiet. Choose a spoken passage.')
    geometry, inputs, vae = cached_face_inputs(args.motion, local_paths,
                                              boxes[start_in_motion:start_in_motion + count],
                                              active, audio_sha256)
    print(f'Skipping model passes on {count - len(active)} frames with zero blend weight', flush=True)

    unet = UNet(str(MODELS / 'musetalkV15/musetalk.json'), str(MODELS / 'musetalkV15/unet.pth'), device=DEVICE)
    unet.model.eval()
    timestep = torch.zeros(1, device=DEVICE, dtype=torch.long)
    output_latents = {}
    for latent, index in zip(inputs, active):
        prompt_index = np.clip(first + index + args.conditioning_shift_frames, 0, len(prompts) - 1)
        condition = unet.pe(prompts[prompt_index:prompt_index + 1].to(DEVICE))
        prediction = unet.model(latent[None].to(DEVICE), timestep, encoder_hidden_states=condition).sample
        if not torch.isfinite(prediction).all():
            raise RuntimeError(f'Non-finite MuseTalk prediction at frame {first + index}')
        output_latents[index] = prediction.cpu()
        if index % 100 == 0:
            print(f'Animated {index + 1}/{count}', flush=True)
    del unet, prediction, condition
    clear_gpu()
    if vae is None:
        vae = VAE(str(MODELS / 'sd-vae'))
        vae.vae.eval()
    else:
        vae.vae.to(DEVICE)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_suffix('.incomplete.mp4')
    height, width = cv2.imread(str(local_paths[0])).shape[:2]
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
           '-s', f'{width}x{height}', '-r', str(FPS), '-i', 'pipe:0',
           '-ss', str(first/FPS), '-i', str(args.audio), '-map', '0:v', '-map', '1:a',
           '-t', str(count/FPS), '-c:v', 'libx264', '-preset', 'fast', '-threads', '5',
           '-crf', '15', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', str(tmp)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        for index, (path, geom) in enumerate(zip(local_paths, geometry)):
            frame = cv2.imread(str(path))
            if index in output_latents:
                x1, y1, x2, y2 = np.rint(geom[:4]).astype(int)
                original = frame[y1:y2, x1:x2]
                decoded = vae.decode_latents(output_latents[index].to(DEVICE))[0]
                generated = cv2.resize(decoded, (x2 - x1, y2 - y1), interpolation=cv2.INTER_CUBIC)
                alpha = mask_crop(original.shape, geom[4:].reshape(2, 2) - (x1, y1)) * activity[index]
                original[:] = np.rint(original * (1 - alpha) + generated * alpha).astype(np.uint8)
            encoder.stdin.write(frame.tobytes())
            if index % 100 == 0:
                print(f'Composited {index + 1}/{count}', flush=True)
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError('Presenter encoding failed')
    tmp.rename(args.output)
    args.output.with_suffix('.json').write_text(json.dumps({
        'engine': 'MuseTalk 1.5', 'precision': 'float32', 'fps': FPS, 'frames': count,
        'start_frame': first, 'partial_preview': bool(first or args.seconds is not None),
        'conditioning_shift_frames': args.conditioning_shift_frames,
        'narration_sha256': audio_sha256, 'video_sha256': digest(args.output),
        'skipped_zero_blend_frames': count - len(active),
    }, indent=2) + '\n')
    print(f'Wrote {count} frames to {args.output}', flush=True)


if __name__ == '__main__':
    main()
