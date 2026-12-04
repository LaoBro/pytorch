# -*- coding: utf-8 -*-
"""写一个空的 ar 归档（8 字节 ``!<arch>\\n``）。

为什么需要：torch_cpu 的链接行里有一个裸 ``-lm.lib``（全树 CMake 与 build.ninja 里都搜不到
来源：不是 ``m``，也不是某个 target 的接口依赖）。lld-link 要求文件存在才能过，空归档不贡献
任何符号，正好顶住。等定位到真正的来源再决定是补库还是改 CMake 条件。

用法::

    python make-stub-m.py m.lib
"""
import sys

EMPTY_AR = b"!<arch>\n"


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "m.lib"
    with open(out, "wb") as f:
        f.write(EMPTY_AR)
    print("wrote %s (%d bytes)" % (out, len(EMPTY_AR)))


if __name__ == "__main__":
    main()
