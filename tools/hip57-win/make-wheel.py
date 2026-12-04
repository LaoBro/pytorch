"""把编好的 torch 树打成一个可 pip 安装的 slim wheel（不含 ROCm 运行时）。

前置（缺一样就直接报错，不做猜测）：

  <torch-root>/torch/_C.cp311-win_amd64.pyd        # torch_python.dll 改名而来
  <torch-root>/torch/lib/{c10,c10_hip,torch_cpu,torch_hip,shm,caffe2_nvrtc}.dll
  # 注意：torch/lib 里**不能**有 torch_python.dll —— 它和 _C.pyd 是同一份代码，
  # 两份都进进程会撞 "Key already registered with the same priority: PyInterpreterHooks"

wheel 里额外放两个文件，用来在用户没配 PATH 时把 HIP 目录挂进搜索路径：
  torch_hip57_runtime.py / torch_hip57_runtime.pth（只在 HIP_RUNTIME_DIR / HIP_PATH / HIP_PATH_57 存在时才动手）

用法：
  python tools/hip57-win/make-wheel.py --torch-root D:\\...\\torch215 --out-dir D:\\...\\dist
"""

from __future__ import annotations

import argparse
import hashlib
import base64
import os
import sys
import zipfile

REQUIRED_DLLS = ["c10.dll", "c10_hip.dll", "torch_cpu.dll", "torch_hip.dll", "shm.dll", "caffe2_nvrtc.dll"]
PYD = "_C.cp311-win_amd64.pyd"
SKIP_DIRS = {"__pycache__", "csrc", ".git"}
SKIP_EXT = {".pyc", ".pyo"}

METADATA = """Metadata-Version: 2.1
Name: torch
Version: {version}
Summary: Tensors and dynamic neural networks in Python (unofficial Windows build, HIP SDK 5.7 / gfx906)
Home-page: https://github.com/LaoBro/pytorch
License: BSD-3-Clause
Classifier: Programming Language :: Python :: 3.11
Classifier: Operating System :: Microsoft :: Windows
Requires-Python: >=3.11, <3.12
Requires-Dist: filelock
Requires-Dist: typing-extensions>=4.10.0
Requires-Dist: sympy>=1.13.3
Requires-Dist: networkx
Requires-Dist: jinja2
Requires-Dist: fsspec>=0.8.5
"""


def die(msg):
    sys.exit("错误：" + msg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--torch-root", required=True, help="含 torch/ 的源码树")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--version", default="2.15.0+gitb4835f2")
    ap.add_argument("--python-tag", default="cp311")
    ap.add_argument("--include-dir", help="构建树里的 torch/include（有就一起打，给 cpp_extension 用）")
    ap.add_argument("--no-runtime-hook", action="store_true", help="不打 torch_hip57_runtime")
    args = ap.parse_args()

    root = os.path.abspath(args.torch_root)
    pkg = os.path.join(root, "torch")
    if not os.path.isdir(pkg):
        die("找不到 %s" % pkg)
    if not os.path.isfile(os.path.join(pkg, PYD)):
        die("缺 %s（先把 torch_python.dll 复制成它）" % PYD)
    for dll in REQUIRED_DLLS:
        if not os.path.isfile(os.path.join(pkg, "lib", dll)):
            die("缺 torch/lib/%s" % dll)
    if os.path.isfile(os.path.join(pkg, "lib", "torch_python.dll")):
        die("torch/lib 里有 torch_python.dll，会与 _C.pyd 撞 PyInterpreterHooks，删掉它再打")

    version = args.version
    dist = "torch-%s.dist-info" % version
    name = "torch-%s-%s-%s-win_amd64.whl" % (version, args.python_tag, args.python_tag)
    os.makedirs(args.out_dir, exist_ok=True)
    out = os.path.join(args.out_dir, name)

    entries = []  # (arcname, abspath)

    packages = [pkg]
    for extra in ("torchgen", "functorch"):
        p = os.path.join(root, extra)
        if os.path.isdir(p):
            packages.append(p)

    for pkgdir in packages:
        for dirpath, dirnames, filenames in os.walk(pkgdir):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for fn in sorted(filenames):
                if os.path.splitext(fn)[1].lower() in SKIP_EXT:
                    continue
                ap_ = os.path.join(dirpath, fn)
                rel = os.path.relpath(ap_, root).replace("\\", "/")
                entries.append((rel, ap_))

    if args.include_dir and os.path.isdir(args.include_dir):
        base = os.path.abspath(args.include_dir)
        for dirpath, _, filenames in os.walk(base):
            for fn in sorted(filenames):
                ap_ = os.path.join(dirpath, fn)
                rel = os.path.relpath(ap_, base).replace("\\", "/")
                entries.append(("torch/include/" + rel, ap_))
        print("附带 torch/include：%d 个文件" % sum(1 for e in entries if e[0].startswith("torch/include/")))

    hook_src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "torch_hip57_runtime.py")
    extra = {}
    if not args.no_runtime_hook:
        if not os.path.isfile(hook_src):
            die("缺 %s" % hook_src)
        extra["torch_hip57_runtime.py"] = open(hook_src, "rb").read()
        extra["torch_hip57_runtime.pth"] = b"import torch_hip57_runtime\n"

    meta = METADATA.format(version=version).encode()
    wheel = ("Wheel-Version: 1.0\nGenerator: make-wheel.py (hip57-win)\nRoot-Is-Purelib: false\n"
             "Tag: %s-%s-win_amd64\n" % (args.python_tag, args.python_tag)).encode()
    tops = [x for x in ("torch", "torchgen", "functorch") if os.path.isdir(os.path.join(root, x))]
    if not args.no_runtime_hook:
        tops.append("torch_hip57_runtime")
    top = ("\n".join(tops) + "\n").encode()
    lic = open(os.path.join(root, "LICENSE"), "rb").read() if os.path.isfile(os.path.join(root, "LICENSE")) else b""

    def add(zf, arcname, data=None, path=None):
        h = hashlib.sha256()
        size = 0
        with zf.open(arcname, "w") as dst:
            if data is not None:
                dst.write(data)
                h.update(data)
                size = len(data)
            else:
                with open(path, "rb") as src:
                    while True:
                        chunk = src.read(1 << 22)
                        if not chunk:
                            break
                        dst.write(chunk)
                        h.update(chunk)
                        size += len(chunk)
        digest = base64.urlsafe_b64encode(h.digest()).rstrip(b"=").decode()
        return "%s,sha256=%s,%d" % (arcname, digest, size)

    record = []
    total_raw = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for arcname, path in entries:
            total_raw += os.path.getsize(path)
            record.append(add(zf, arcname, path=path))
        for arcname, data in extra.items():
            total_raw += len(data)
            record.append(add(zf, arcname, data=data))
        record.append(add(zf, dist + "/METADATA", data=meta))
        record.append(add(zf, dist + "/WHEEL", data=wheel))
        record.append(add(zf, dist + "/top_level.txt", data=top))
        if lic:
            record.append(add(zf, dist + "/LICENSE", data=lic))
        record.append("%s/RECORD,," % dist)
        rec = ("\n".join(record) + "\n").encode()
        with zf.open(dist + "/RECORD", "w") as dst:
            dst.write(rec)

    whl = os.path.getsize(out)
    h = hashlib.sha256(open(out, "rb").read()).hexdigest()
    print("输出   ：%s" % out)
    print("文件数 ：%d（含 dist-info）" % (len(record)))
    print("原始   ：%.1f MB" % (total_raw / 1048576))
    print("wheel  ：%.1f MB" % (whl / 1048576))
    print("sha256 ：%s" % h)


if __name__ == "__main__":
    main()
