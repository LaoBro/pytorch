"""为 torch（Windows + HIP SDK 5.7）准备 DLL 搜索目录。

想法只有一句：**缺什么补什么，够用就一行不动。**

  * 先看默认搜索顺序（System32、Windows、当前目录、PATH）里缺不缺东西：
    ``amdhip64.dll``（来自驱动，常在 PATH 上的自定义目录）和 ``hipblas.dll``
    （来自 SDK 的 ``bin``）。两样都在——本模块什么都不做；
  * 缺哪样，才把 ``HIP_RUNTIME_DIR`` / ``%HIP_PATH%\\bin`` / ``%HIP_PATH_57%\\bin``
    里确实含有该 DLL 的目录注册进搜索路径，并**保留返回的句柄**（否则目录会被撤销）；
  * 补不齐也不猜、不扫 DriverStore（那里的 10.0.3584.0 与 SDK 5.7 不配套，
    见 gfx906-windows.md 第 2 节），照原样让 torch 报 WinError 126，
    再由 excepthook 补一句人话。

诊断：``python -m torch_hip57_runtime --check``
"""

from __future__ import annotations

import os
import sys

_MARK = "_torch_hip57_installed"
_HANDLES = []

# 两条硬需求：谁提供哪个 DLL
NEEDS = ("amdhip64.dll", "hipblas.dll")


def candidates():
    """返回 [(来源标签, 目录)]，只含环境变量里真给了值的。"""
    out = []
    v = os.environ.get("HIP_RUNTIME_DIR")
    if v:
        out.append(("HIP_RUNTIME_DIR", v))
    for name in ("HIP_PATH", "HIP_PATH_57"):
        v = os.environ.get(name)
        if v:
            out.append((name + "\\bin", os.path.join(v, "bin")))
    return out


def search_dirs():
    """Windows 默认搜索顺序里与依赖解析相关的目录（exe 目录对 python.exe 无意义）。"""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    dirs = [os.path.join(root, "System32"), root, os.getcwd()]
    dirs += [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    return dirs


def find(name, extra=()):
    """按默认搜索顺序（外加已注册目录）找 DLL，找不到返回空串。"""
    for d in list(search_dirs()) + list(extra):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return ""


def can_load(path):
    """全路径加载试试，顺带验位数/依赖。

    不能用 ``ctypes.WinDLL("amdhip64.dll")``：Python 3.8 起 ctypes 对裸文件名
    走 LOAD_LIBRARY_SEARCH_DEFAULT_DIRS，不查 PATH，会误判成"找不到"。
    """
    try:
        import ctypes

        ctypes.WinDLL(path)
        return True
    except OSError:
        return False


ADDED = []      # [(标签, 目录)]
MISSING = []    # 补不齐的 DLL 名


def install():
    """按需注册目录；返回实际注册成功的 [(标签, 目录)]。"""
    global ADDED, MISSING
    added, missing = [], []
    for need in NEEDS:
        if find(need, [p for _, p in added]):
            continue
        for label, path in candidates():
            if path in [p for _, p in added]:
                continue
            if os.path.isfile(os.path.join(path, need)):
                try:
                    _HANDLES.append(os.add_dll_directory(path))
                    added.append((label, path))
                except OSError:
                    pass
        if not find(need, [p for _, p in added]):
            missing.append(need)
    ADDED, MISSING = added, missing
    return added


if sys.platform == "win32":
    install()


_HINT = """
--------------------------------------------------------------------------
torch 没能加载 HIP 运行时（上面那条 WinError 126 说的是 torch/lib 里的 DLL）。

它需要 amdhip64.dll（随显卡驱动/安装包，通常不在 SDK 目录里）和 SDK 5.7 的
hip*/roc* 库。本次自动注册的目录：
%s

缺的东西：%s
请检查：
  1. amdhip64.dll 在不在搜索路径里，或在 HIP_RUNTIME_DIR 指向的目录里；
  2. 它与 SDK 是否配套——同名的 10.0.3584.0 会在第一次分配显存时崩，
     认 21,746,736 字节 / 10.0.3592.0 那份（gfx906-windows.md 第 2 节）。
定位：python -m torch_hip57_runtime --check
--------------------------------------------------------------------------
"""


def _hook(exc_type, exc, tb):
    try:
        msg = str(exc)
        if exc_type is OSError and ("torch/lib" in msg or "WinError 126" in msg):
            listing = "\n".join("    %-16s %s" % (l, p) for l, p in ADDED) or "    （无，保持系统默认）"
            sys.stderr.write(_HINT % (listing, "、".join(MISSING) or "（补齐后仍未定位）"))
    finally:
        sys.__excepthook__(exc_type, exc, tb)


if not os.environ.get("TORCH_HIP57_NO_HOOK") and not getattr(sys, _MARK, False):
    setattr(sys, _MARK, True)
    sys.excepthook = _hook


def _file_version(path):
    try:
        import ctypes
        import struct

        size = ctypes.windll.version.GetFileVersionInfoSizeW(path, None)
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        if not ctypes.windll.version.GetFileVersionInfoW(path, 0, size, buf):
            return ""
        ptr = ctypes.c_void_p()
        length = ctypes.c_uint()
        if not ctypes.windll.version.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
            return ""
        ms, ls = struct.unpack("<II", ctypes.string_at(ptr, 8))
        return "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except Exception:
        return ""


def _loaded_path():
    import ctypes

    k32 = ctypes.WinDLL("kernel32")
    k32.GetModuleHandleW.restype = ctypes.c_void_p
    h = k32.GetModuleHandleW("amdhip64.dll")
    if not h:
        return ""
    buf = ctypes.create_unicode_buffer(1024)
    k32.GetModuleFileNameW(ctypes.c_void_p(h), buf, 1024)
    return buf.value


def check():
    print("python   : %s (%s)" % (sys.version.split()[0], sys.executable))
    if ADDED:
        print("startup  : 已按需注册 %d 个目录%s" % (len(ADDED), "，仍缺 " + "、".join(MISSING) if MISSING else ""))
    else:
        print("startup  : 默认搜索顺序够用，未改动" if not MISSING else "startup  : 没有可补的目录，未改动")
    print("注册目录 : %s" % (", ".join("%s=%s" % p for p in ADDED) if ADDED else "（无，保持系统默认）"))
    print()
    print("硬需求：")
    for need in NEEDS:
        hit = find(need, [p for _, p in ADDED])
        if hit:
            print("  %-13s 命中 %s  [%d B, ver %s]" % (need, hit, os.path.getsize(hit), _file_version(hit)))
        else:
            print("  %-13s 未命中" % need)
    print()
    print("候选来源：")
    if not candidates():
        print("  （没有 HIP_RUNTIME_DIR / HIP_PATH / HIP_PATH_57）")
    for label, path in candidates():
        have = [n for n in NEEDS if os.path.isfile(os.path.join(path, n))]
        print("  %-16s %s  -> %s" % (label, path,
                                    ("目录不存在" if not os.path.isdir(path) else
                                     ("含 " + "、".join(have) if have else "没有需要的 DLL"))))
    print()
    print("PATH 里含 amdhip64.dll 的目录：")
    hits = [p for p in os.environ.get("PATH", "").split(os.pathsep)
            if p and os.path.isfile(os.path.join(p, "amdhip64.dll"))]
    for p in hits:
        print("  %s" % p)
    if not hits:
        print("  （无）")
    print()
    hit = find("amdhip64.dll", [p for _, p in ADDED])
    if hit:
        print("amdhip64 : %s  [%d B, ver %s]  %s" % (hit, os.path.getsize(hit), _file_version(hit),
                                                    "可加载" if can_load(hit) else "加载失败"))
        if _loaded_path():
            print("           已加载路径 %s" % _loaded_path())
    else:
        print("amdhip64 : 没有，torch 会报 WinError 126")
    print()
    print("torch    : ", end="")
    try:
        import importlib.util

        spec = importlib.util.find_spec("torch")
        print(spec.origin if spec else "未安装")
    except Exception as e:
        print("查找失败：%s" % e)


if __name__ == "__main__":
    if "--check" not in sys.argv:
        print(__doc__.strip())
        print()
    check()
