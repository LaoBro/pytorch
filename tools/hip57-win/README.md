# tools/hip57-win —— 在 Windows 上编这个分支（ROCm 5.7 / gfx906）

这套脚本是**实测跑通**的那一套（Windows 10 19045 + MI50 32 GB，`torch 2.15.0+gitb4835f2`，
HIP 5.7.23472）。它们只做一件事：把"clang 19 编译 + 5.7 的头/库/device lib + 兼容层"这套
组合喂给 CMake，然后把产物装成能 `import` 的包。

不这么混搭不行：2.15 弃用了 `FindHIP.cmake` + hipcc，改走 CMake 原生 HIP 语言，并且
`cmake/public/LoadHIP.cmake` 会用 `$ENV{HIP_CLANG_PATH}` 覆盖 `-DCMAKE_HIP_COMPILER`；
而 5.7 的头会把 `hipGetDeviceProperties` 等别名到 `*R0600` 版本，5.7 的 `amdhip64.dll` 里
一个都没有。所以编译器必须是 6.x 自带的 clang（19），头/库/运行时必须是 5.7。

## 前置

| 件 | 说明 |
| --- | --- |
| ROCm 5.7 | 头、导入库、`amdhip64.dll`、`amdgcn/bitcode`。只读用，别往里面写 |
| ROCm 6.1 的 clang | `clang.exe` / `clang++.exe`（19.0.0git），只当编译器用 |
| VS 2022 BuildTools | 只要 CRT、`rc.exe`、Windows SDK。脚本用 `vswhere` 自己找 `vcvarsall` |
| CMake ≥ 3.27 | 3.27 才稳定支持原生 HIP 语言 |
| Ninja | 脚本按 `where ninja` 找绝对路径 |
| Python 3.11 | 编 `torch_python.dll`、跑冒烟 |
| [hip-compat-layer](https://github.com/LaoBro/hip-compat-layer) | `-DROCM_COMPAT_DIR` 指过去；影子包、MIOpen 桩、5.7 垫片都在那里 |
| MIOpen 2.20（可选） | 想开真 MIOpen 才需要；`set MIOPEN_PATH=<前缀>`，见下文「接真 MIOpen」 |

## 编译四步

```bat
rem 1) hipify（整树跑一次，产出 aten/src/ATen/hip/**；torch/csrc/** 是就地改写）
python tools\amd_build\build_amd.py

rem 2) configure（默认 BUILD_DIR=<仓库>\..\build-hip57）
tools\hip57-win\configure.cmd

rem 3) 编（顺序有依赖，但 ninja 自己会拉；也可以只编最后一行）
tools\hip57-win\build.cmd torch_cpu.dll
tools\hip57-win\build.cmd torch_hip.dll
tools\hip57-win\build.cmd torch_python.dll
tools\hip57-win\build.cmd caffe2_nvrtc

rem 4) 装成能 import 的包：torch 的 CMake 从不编 torch/csrc/stub.c，所以要靠兼容层的
rem    pystub.c 提供 PyInit__C；这里只是把 dll 换成 python 认的 pyd 名
copy /y ..\build-hip57\bin\torch_python.dll torch\_C.cp311-win_amd64.pyd
```

然后：

```bat
set TORCH_BIN=..\build-hip57\bin
python tools\hip57-win\smoke.py        rem 末行 SMOKE_PASS
python tools\hip57-win\numcheck.py     rem 末行 NUMCHECK_OK
```

## 增量重建

`build_amd.py` 是**就地改写**：`aten/src/ATen/hip/**` 是新生成的，`torch/csrc/**` 是被覆盖的。
所以改 `.cu` 之后不重跑 hipify，编的还是旧代码，而 ninja 不会报错——它只看时间戳。

| 改了什么 | 要跑的 |
| --- | --- |
| `aten/src/ATen/native/cuda/**`、任何 `.cu` / `.cuh` | `python tools\amd_build\build_amd.py` → `build.cmd torch_hip.dll` |
| `torch/csrc/**` 的 `.cpp` / `.h` | `build_amd.py` → `build.cmd torch_python.dll` |
| `c10/**`、`torch/headeronly/**`、`ATen/core/**` 的头 | `build_amd.py` → 无参 `build.cmd`（全链，头一改基本全废） |
| `CMakeLists.txt`、`cmake/**`、`configure.cmd` 本身 | 重跑 `configure.cmd` → `build.cmd` |
| `tools/hip57-win/*.py`（smoke / numcheck / make-wheel） | 不用重编，直接跑 |

CMake 缓存很黏：只有通过 `cmake/EnvVarForwarding.cmake` 列出的变量才会从环境读，而且**进了
cache 之后改 env 就不生效**了。`configure.cmd` 每次显式传 `-D`，所以 `MIOPEN_PATH` 开关来回
切没问题；但换 `HIP_PATH`、`CLANG_BIN`、`DEVICE_LIB` 这类只走环境变量的，要么删
`%BUILD_DIR%\CMakeCache.txt` 重配，要么 `ccmake` 里直接改。

## 代价（实测，Release）

| 项 | 数字 |
| --- | --- |
| 全量墙钟 | **12 小时 05 分**（最早 obj 12-07 13:34 → 最后 DLL 12-08 01:39，含失败重试） |
| 编译单元 | 2,624 个 obj |
| 构建树 | 8.1 GB / 10,316 文件（`build215-miopen`） |
| 源码树 | 3.9 GB（含 `.git`） |
| 产物 | `torch_hip.dll` 495.4 MB、`torch_cpu.dll` 250.5 MB、`torch_python.dll` 31.0 MB、`c10_hip.dll` 1.9 MB、`c10.dll` 1.2 MB、`torch_cpu.lib` 26.2 MB |

预留 20 GB 空闲磁盘，按"过夜任务"安排；上游 README 写的 30–60 分钟对这套混搭不成立。
增量重建只重编受影响的 TU，量级是分钟到十几分钟；我没逐次计时，别当承诺。

## 环境变量（都可选）

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| `HIP_PATH` | `C:\Program Files\AMD\ROCm\5.7` | 头/库/运行时 |
| `CLANG_BIN` | `C:\Program Files\AMD\ROCm\6.1\bin` | 编译器 |
| `ROCM_COMPAT_DIR` | `<仓库>\..\hip-compat-layer` | 兼容层检出位置 |
| `BUILD_DIR` | `<仓库>\..\build-hip57` | 构建树 |
| `DEVICE_LIB` | `%HIP_PATH%\amdgcn\bitcode` | `HIP_DEVICE_LIB_PATH`，也可用兼容层 `tools/make-devicelib.ps1` 单独拷一份 |
| `ARCH` | `gfx906` | `PYTORCH_ROCM_ARCH` / `CMAKE_HIP_ARCHITECTURES` |
| `TORCH_BIN` / `TORCH_SRC` / `HIP_EXTRA_DLL_DIRS` | 见脚本 | 跑冒烟时的 DLL 目录与源码树 |

## 打成可 `pip install` 的 wheel（slim）

```bat
python tools\hip57-win\make-wheel.py --torch-root <源码树> --out-dir dist
pip install dist\torch-2.15.0+gitxxxxxxx-cp311-cp311-win_amd64.whl
```

slim 的意思：**不带 ROCm 运行时**（`amdhip64.dll` 与 SDK 的 hip\*/roc\* 库留给用户自己的
HIP SDK / 驱动），只带 `torch/lib` 里那 6 个 DLL（`c10`、`c10_hip`、`torch_cpu`、
`torch_hip`、`shm`、`caffe2_nvrtc`，约 780 MB → 压成 203 MB），外加 `torch`、`torchgen`、
`functorch` 三个包与 `torch/include`（可选）。`torch_python.dll` 以
`torch/_C.cp311-win_amd64.pyd` 的形式进去，**不能**再往 `torch/lib` 里放一份，否则
`Key already registered with the same priority: PyInterpreterHooks`。

`torch/lib` 里没有运行时，所以 wheel 自带一个探针 `torch_hip57_runtime.py`（由同名 `.pth`
在解释器启动时 import）。它只做"缺什么补什么"：默认搜索顺序里缺 `amdhip64.dll` 就注册
`HIP_RUNTIME_DIR`，缺 `hipblas.dll` 就注册 `%HIP_PATH%\bin` / `%HIP_PATH_57%\bin`，两样都在
就一行不动；补不齐也不猜、**不扫 DriverStore**（那里的 10.0.3584.0 会在第一次分配显存时崩），
让 torch 原样报错，再由 `sys.excepthook` 补一句人话。

```bat
python -m torch_hip57_runtime --check
```

打印硬需求命中的具体文件、版本、PATH 命中项与实际加载路径；`import torch` 报
`WinError 126 ... c10_hip.dll` 时先跑它。`TORCH_HIP57_NO_HOOK=1` 可关掉提示。

### 装完怎么验收

四条，从"装上了"到"算得对"：

```bat
rem 1) 运行时找得到（找不到就是路径/PATH 问题，不用往下看）
python -m torch_hip57_runtime --check

rem 2) 设备真的在
python -c "import torch;print(torch.__version__, torch.cuda.is_available(), torch.cuda.device_count(), torch.cuda.get_device_name(0))"
rem    期望：2.15.0+git... True 1 AMD Radeon Pro VII / gfx906

rem 3) 数值对：拿源码树的冒烟脚本测装好的 wheel（TORCH_BIN 指到 site-packages）
set TORCH_BIN=C:\path\to\venv\Lib\site-packages\torch\lib
set TORCH_SRC=C:\path\to\pytorch-hip57
python tools\hip57-win\smoke.py         rem 末行 SMOKE_PASS
python tools\hip57-win\numcheck.py      rem 末行 NUMCHECK_OK

rem 4) 可选：确认真走了 MIOpen（接着上一节的 MIOPEN_PATH 构建）
set MIOPEN_ENABLE_LOGGING_CMD=1
python -c "import torch;x=torch.randn(1,3,224,224,device='cuda');w=torch.randn(64,3,7,7,device='cuda');y=torch.nn.functional.conv2d(x,w);print(y.shape)"
rem    stderr 里应出现 [LogCmdConvolution]；没有就是还在 ATen 回退
```

wheel 里**不含** `amdhip64.dll`，所以 `dir <venv>\Lib\site-packages\torch\lib\amdhip64.dll`
应该是"找不到"——它由探针从驱动 / HIP SDK 里找。真出现在 wheel 里就是打包错了。



1. **`m.lib`**：`torch_cpu` 的链接行里有个裸 `-lm.lib`（来源未定位）。`build.cmd` 会调
   `make-stub-m.py` 在构建目录放一个 8 字节空归档顶住，不贡献符号。
2. **`caffe2_nvrtc.dll`**：漏编它，`import torch` 会在 `_cuda_init()` 里抛
   `UnicodeDecodeError: ... 0xd5`——真身是 `LoadLibrary` 失败的 WinError 126（中文系统消息
   被按 UTF-8 交给 Python），不是编码问题，别去改 locale。
3. **`torch_python.dll` 改名**：不改成 `_C.cp311-win_amd64.pyd` 会报
   `dynamic module does not define module export function (PyInit__C)`。
4. **`TORCH_HIP_VERSION` 而不是 `ROCM_VERSION`**：`LoadHIP.cmake` 把 5.7 的 patch 段 32000
   当版本号，算出 `ROCM_VERSION=82700`，所有 `ROCM_VERSION` 判断都不可信。

## 接真 MIOpen（可选）

默认**不接**：`configure.cmd` 不传 `MIOPEN_PATH` 时，链接由兼容层里那 175 个 MIOpen 桩
兜住，`at::native::miopen_*` 不会被选中，conv/BN 走 ATen 回退——数值对，但没有 Winograd/
FFT 那些 kernel，慢一倍多。

接真的只要两步，不需要改任何源码开关（`-DCAFFE2_USE_MIOPEN` 在 `cmake/Dependencies.cmake`
里对 `USE_ROCM` 是无条件加的，源码路径一直在，差别只是 `find_package(miopen)` 找到谁）：

```bat
rem 1) 有一个能在 Windows 上用的 MIOpen 2.20（ROCm 5.7.1）。
rem    自编的做法见 https://github.com/LaoBro/MIOpen —— 那条分支把 9 个补丁、
rem    构建脚本、上游 CTest 全带上了，release 里还有现成的二进制包。
rem 2) 指过去再 reconfigure；LoadHIP.cmake 读的是**环境变量** MIOPEN_PATH
set MIOPEN_PATH=D:\TheRock-probe\miopen-install
tools\hip57-win\configure.cmd          rem 会打印 [info] MIOpen: ...
tools\hip57-win\build.cmd torch_hip.dll
```

`configure.cmd` 会检查 `%MIOPEN_PATH%\lib\cmake\miopen\miopen-config.cmake` 是否存在，
不存在直接 `exit /b 2`，不会带着一个静默回退编下去。

**MIOpen 2.20 的一个必须的源码改动**：它的 C API 只有 32 位描述符
（`miopenSetTensorDescriptorV2` 是 3.4 才加的），而 2.15 上游无条件调 V2，链接期就是
`undefined symbol`。本分支 `aten/src/ATen/miopen/Descriptors.h` 里加了
`miopenSetTensorDescriptor32()` 回退：逐维转 `int`，任何一维超过 `INT32_MAX` 直接
`TORCH_CHECK` 报错，不静默截断。

实测（MI50 32 GB，gfx906 60 CU，ResNet18 b32 224，torch 2.15.0）：

| 场景 | ATen 回退 | 真 MIOpen | 倍数 |
| --- | --- | --- | --- |
| 训练 | 132.1 ms/iter（242.3 img/s） | **42.8 ms/iter（747 img/s）** | 3.09× |
| 推理 | 50.0 ms | **10.3 ms** | 4.85× |
| 训练 b64 128 | 177.2 ms | **29.4 ms** | — |

想确认真的走了 MIOpen，三条独立证据任选：profiler 里出现 `aten::miopen_convolution`；
`dumpbin /dependents torch_hip.dll` 里有 `MIOpen.dll`；设 `MIOPEN_ENABLE_LOGGING_CMD=1`
后 MIOpen 自己会打 `[LogCmdConvolution]`。15 个卷积变体里除 `grouped+dilated` 全走 MIOpen；
depthwise 和 conv3d 是唯二没有收益的形状，别指望。

## configure / 链接失败排查

| 症状 | 真身 | 处理 |
| --- | --- | --- |
| `Cannot find source file: .../aten/src/ATen/hip/...`、或 ninja 报 `no rule to make target` | 没跑 hipify | `python tools\amd_build\build_amd.py` |
| `[error] MIOPEN_PATH=... 下没有 lib\cmake\miopen\miopen-config.cmake` | `MIOPEN_PATH` 指错 | 指向装了 MIOpen 的前缀，或去掉这个变量（脚本 `exit /b 2`，不会带着静默回退继续） |
| 链接期 `undefined symbol: miopenSetTensorDescriptorV2` | 用了 MIOpen 2.20 但 `Descriptors.h` 没有 v1 回退 | 用本分支（含回退），别用上游 2.15 |
| `rc.exe not found`、`LNK1104: cannot open file 'msvcprt.lib'` | `vcvarsall` 没加载 | 先 `call ...\vcvarsall.bat x64`，或让脚本通过 `vswhere` 找到 VS |
| `WinError 126 ... c10_hip.dll`（或 `UnicodeDecodeError: ... 0xd5`） | `caffe2_nvrtc` 没编 / PATH 里缺运行时 | `build.cmd caffe2_nvrtc`；`python -m torch_hip57_runtime --check` 看它找的是哪个 dll |
| `dynamic module does not define module export function (PyInit__C)` | pyd 没改名 | 把 `torch_python.dll` 复制成 `torch/_C.cp311-win_amd64.pyd` |

## 2.10 与 2.15 的关系（别照抄）

`hip57-win/2.10` 也存在，但它和本分支**没有共同祖先**（`git merge-base` 为空；2.10 上有
97,075 个本分支没有的提交）。所以：

| | `hip57-win/2.15`（本文） | `hip57-win/2.10` |
| --- | --- | --- |
| `torch.__version__` | 2.15.0 | 2.10.x |
| `tools/hip57-win/` | 9 个脚本 + 本文 | **不存在**，2.10 里没有这套脚本 |
| `Descriptors.h` | 需要 v1 回退（2.15 无条件调 `miopenSetTensorDescriptorV2`） | 本来就用 v1，`V2` 出现 0 次，不需要回退 |
| `compiledWithMIOpen()` 认 `USE_MIOPEN` | 已修 | 也已修（两个分支各有同名提交） |

结论：本分支的补丁不能 cherry-pick 到 2.10，反过来也一样；要用 2.10 得把
`tools/hip57-win/` 整套移植过去再单独验证，别以为换一个分支名就能跑。

## 已知限制

- 默认无 MIOpen（见「接真 MIOpen」）；接上之后 conv 才快，其他算子不受影响。
- 只验证了 gfx906、PyTorch 3.11 wheel；AMP、分布式（`USE_DISTRIBUTED=OFF`）、torch.compile 没进这一轮。
- 反向只做了抽样（matmul 梯度与 CPU 逐位一致、conv2d `dx` 1.9e-06 / `dw` 0），不是全算子回归。
- `ROCM_VERSION` 仍是错值（靠兼容层把 `ROCM_VERSION` 改写回 50700 兜底）。
