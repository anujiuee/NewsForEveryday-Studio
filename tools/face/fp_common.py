import numpy as np, cv2, onnxruntime as ort
import os
from pathlib import Path
# See docs/SETUP.md for the required model files.
M = os.environ.get('FACE_MODELS', str(Path(__file__).resolve().parents[2] / 'runtime' / 'face-models')) + '/'
so = ort.SessionOptions()
_avail = ort.get_available_providers()
# Reuse this project's PyTorch CUDA 11.8/cuDNN 8 libraries when installed.
# Importing torch loads their SONAMEs before ONNX Runtime creates a CUDA session.
if 'CUDAExecutionProvider' in _avail and not os.environ.get('FACE_CPU_ONLY'):
    try:
        import torch
        import ctypes
        nvidia = Path(torch.__file__).resolve().parent.parent / 'nvidia'
        for component, library in (('cuda_runtime', 'libcudart.so.11.0'),
                                   ('curand', 'libcurand.so.10'), ('cufft', 'libcufft.so.10')):
            path = nvidia / component / 'lib' / library
            if path.is_file():
                ctypes.CDLL(str(path), mode=ctypes.RTLD_GLOBAL)
    except ImportError:
        pass
PROVIDERS = [p for p in ('CUDAExecutionProvider', 'CPUExecutionProvider') if p in _avail]
if os.environ.get('FACE_CPU_ONLY'): PROVIDERS = ['CPUExecutionProvider']
def sess(n):
    providers = [('CUDAExecutionProvider', {'arena_extend_strategy': 'kSameAsRequested',
                  'cudnn_conv_algo_search': 'HEURISTIC', 'cudnn_conv_use_max_workspace': '0'})
                 if p == 'CUDAExecutionProvider' else p for p in PROVIDERS]
    session = ort.InferenceSession(M + n, so, providers=providers)
    actual = session.get_providers()
    if os.environ.get('FACE_REQUIRE_CUDA') and 'CUDAExecutionProvider' not in actual:
        raise RuntimeError(f'{n}: CUDA required but only {actual} initialized')
    print(f'{n}: {actual}', flush=True)
    return session
def detect_face(img, yolo):
    h,w=img.shape[:2]; s=640/max(h,w); r=cv2.resize(img,(int(w*s),int(h*s)))
    pad=np.zeros((640,640,3),np.uint8); pad[:r.shape[0],:r.shape[1]]=r
    x=(pad[...,::-1].astype(np.float32)-127.5)/128.0
    o=yolo.run(None,{'input':x.transpose(2,0,1)[None]})[0][0].T  # 8400x20
    i=o[:,4].argmax(); cx,cy,bw,bh=o[i,:4]/s; kps=o[i,5:].reshape(5,3)[:,:2]/s
    return np.array([cx-bw/2,cy-bh/2,cx+bw/2,cy+bh/2]), kps, float(o[i,4])

def landmarks68(img, box, fan):
    # FaceFusion's 2DFAN4 translation/scale convention, without face rotation.
    scale = 195.0 / max(np.max(box[2:] - box[:2]), 1)
    translation = (256 - (box[2:] + box[:2]) * scale) * .5
    matrix = np.array([[scale, 0, translation[0]], [0, scale, translation[1]]], np.float32)
    crop = cv2.warpAffine(img, matrix, (256, 256))
    points = fan.run(None, {'input': crop.transpose(2,0,1)[None].astype(np.float32)/255})[0][0,:,:2] * 4
    return cv2.transform(points[None], cv2.invertAffineTransform(matrix))[0]
