"""编译器 launcher：把 clang 收到的 MSVC 不认/不需要的参数剔掉。

用 ``-DCMAKE_C(XX)_COMPILER_LAUNCHER="<python>;<这个文件>"`` 挂上去，clang 就不会因为
``-fPIC`` 或 ``--offload-compress`` 报警告/报错（PyTorch 的 CMake 为 Linux 写的这两个参数
在 Windows 目标上会被原样传下来）。
"""
import subprocess
import sys

DROP_EXACT = {"-fPIC", "-fpic", "--offload-compress"}

args = []
for a in sys.argv[1:]:
    if a in DROP_EXACT or a.startswith("--offload-compress="):
        continue
    args.append(a)

if not args:
    sys.exit(0)
sys.exit(subprocess.call(args))
