"""冒烟：确认编出来的 torch 能在 gfx906 上真的跑起前向算子。

用法::

    set TORCH_BIN=<build>\bin
    python tools\\hip57-win\\smoke.py

环境变量：
    TORCH_BIN            编出来的 bin 目录，默认 <仓库根>\\..\\build-hip57\\bin
    TORCH_SRC            源码树（用它的纯 Python 包 + _C.cp311-win_amd64.pyd），默认仓库根
    HIP_PATH             ROCm 5.7 安装目录，默认 C:\\Program Files\\AMD\\ROCm\\5.7
    HIP_EXTRA_DLL_DIRS   额外 DLL 目录，分号分隔（有些机器需要 runtime57 / 自己的 rocmlibs）

顺序很关键：必须先 add_dll_directory，再 import torch。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))            # 仓库根（torch 包所在的目录）
HIP = os.environ.get("HIP_PATH", r"C:\Program Files\AMD\ROCm\5.7")
BIN = os.environ.get("TORCH_BIN", os.path.join(os.path.dirname(ROOT), "build-hip57", "bin"))
SRC = os.environ.get("TORCH_SRC", ROOT)

dirs = [BIN, os.path.join(HIP, "bin")]
dirs += [d for d in os.environ.get("HIP_EXTRA_DLL_DIRS", "").split(";") if d]
for d in dirs:
    if os.path.isdir(d):
        os.add_dll_directory(d)

sys.path.insert(0, SRC)
import torch  # noqa: E402

print("torch", torch.__version__, "hip", getattr(torch.version, "hip", None), flush=True)
print("cuda_available", torch.cuda.is_available(), flush=True)
if not torch.cuda.is_available():
    sys.exit(1)
print("device_count", torch.cuda.device_count(), flush=True)
p = torch.cuda.get_device_properties(0)
print("device", p.name, "| arch", getattr(p, "gcnArchName", "n/a"),
      "| cu", p.multi_processor_count, flush=True)

x = torch.randn(256, 256, device="cuda")
y = x @ x
print("matmul_ok", round(float(y.sum()), 3), flush=True)
torch.relu(x + 1).sin()
print("pointwise_ok", flush=True)

import torch.nn as nn  # noqa: E402

conv = nn.Conv2d(3, 8, 3, padding=1).cuda()
a = torch.randn(2, 3, 16, 16, device="cuda")
c = conv(a)
print("conv_ok", tuple(c.shape), flush=True)
bn = nn.BatchNorm2d(8).cuda()
print("bn_ok", tuple(bn(c).shape), flush=True)
lin = nn.Linear(64, 32).cuda()
print("linear_ok", tuple(lin(torch.randn(4, 64, device="cuda")).shape), flush=True)

t = torch.tensor([1.0, 2.0, 3.0, 4.0, 5.0], device="cuda")
print("topk_ok", torch.topk(t, 3).indices.tolist(), flush=True)
print("sum_ok", round(float(t.sum()), 3), flush=True)
print("SMOKE_PASS", flush=True)
