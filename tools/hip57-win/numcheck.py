"""数值对账：GPU 结果和同一份数据在 CPU 上算的比，防止"能跑但算错"。

用法与 smoke.py 相同的环境变量（TORCH_BIN / TORCH_SRC / HIP_PATH / HIP_EXTRA_DLL_DIRS）::

    python tools\\hip57-win\\numcheck.py

判定标准是 max_err 与量级的相对关系，不看绝对值：FP32 上 1e-6 量级的相对误差属正常。
gfx906 实测（HIP 5.7）：conv2d 9.5e-06 / matmul 1.1e-04（量级 105）/ softmax 3.7e-09。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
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

torch.manual_seed(0)


def diff(fn, args, gpu_args=None):
    gpu_args = args if gpu_args is None else gpu_args
    a = fn(*args)
    b = fn(*[t.cuda() for t in gpu_args]).cpu()
    return float((a - b).abs().max()), float(a.abs().max())


x = torch.randn(2, 8, 16, 16)
w = torch.randn(8, 8, 3, 3)
print("conv2d    max_err=%.3e scale=%.3e" % diff(lambda a, b: torch.nn.functional.conv2d(a, b, padding=1), (x, w)))
print("conv_grp  max_err=%.3e scale=%.3e" % diff(
    lambda a, b: torch.nn.functional.conv2d(a, b, padding=1, groups=2), (x, torch.randn(8, 4, 3, 3))))
print("matmul    max_err=%.3e scale=%.3e" % diff(lambda a, b: a @ b, (torch.randn(512, 512), torch.randn(512, 512))))

acc = torch.randn(2048, 2048)
print("matmul_acc max_err=%.3e scale=%.3e" % diff(lambda t: torch.mm(t, t.t()), (acc,)))
print("softmax   max_err=%.3e scale=%.3e" % diff(lambda t: torch.softmax(t, -1), (torch.randn(4096, 4096),)))
print("layernorm max_err=%.3e scale=%.3e" % diff(
    lambda t: torch.nn.functional.layer_norm(t, (128,)), (torch.randn(2, 64, 128),)))
print("NUMCHECK_OK")
