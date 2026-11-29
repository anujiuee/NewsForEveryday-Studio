#!/usr/bin/env python3
"""Expand the release's internally-FP16 generator for GTX 1660 Ti inference."""
import hashlib
import json
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, numpy_helper

root = Path(__file__).resolve().parents[2]
source = root / 'runtime/face-models/live_portrait_generator.onnx'
target = source.with_name('live_portrait_generator_fp32.onnx')
model = onnx.load(str(source))
counts = {'tensors': 0, 'casts': 0}

def tensor(value):
    if value.data_type == TensorProto.FLOAT16:
        value.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(value).astype(np.float32), value.name))
        counts['tensors'] += 1

def graph(value):
    for item in value.initializer:
        tensor(item)
    for item in list(value.input) + list(value.output) + list(value.value_info):
        if item.type.tensor_type.elem_type == TensorProto.FLOAT16:
            item.type.tensor_type.elem_type = TensorProto.FLOAT
    for node in value.node:
        for attr in node.attribute:
            if node.op_type == 'Cast' and attr.name == 'to' and attr.i == TensorProto.FLOAT16:
                attr.i = TensorProto.FLOAT
                counts['casts'] += 1
            if attr.type == onnx.AttributeProto.TENSOR:
                tensor(attr.t)
            elif attr.type == onnx.AttributeProto.TENSORS:
                for item in attr.tensors:
                    tensor(item)
            elif attr.type == onnx.AttributeProto.GRAPH:
                graph(attr.g)

graph(model.graph)
onnx.checker.check_model(model)
onnx.save(model, str(target))
receipt = {'source': str(source.relative_to(root)), 'target': str(target.relative_to(root)),
           'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
           'target_sha256': hashlib.sha256(target.read_bytes()).hexdigest(), **counts}
(root / 'setup-evidence').mkdir(exist_ok=True)
(root / 'setup-evidence/face-generator-fp32.json').write_text(json.dumps(receipt, indent=2) + '\n')
print(json.dumps(receipt))
