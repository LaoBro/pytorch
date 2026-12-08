@echo off
rem =====================================================================
rem  configure.cmd —— 在 Windows 上为 ROCm 5.7 + gfx906 配置 PyTorch 2.15
rem
rem  用法：
rem    tools\hip57-win\configure.cmd                 rem 用默认路径
rem    set CLANG_BIN=C:\Program Files\AMD\ROCm\6.1\bin
rem    set HIP_PATH=C:\rocm57
rem    set ROCM_COMPAT_DIR=D:\src\hip-compat-layer
rem    set MIOPEN_PATH=D:\miopen-install          rem 可选：接真 MIOpen
rem    tools\hip57-win\configure.cmd
rem
rem  依赖：vcvarsall（VS 2022 BuildTools 即可）、cmake>=3.27、ninja、
rem        hip-compat-layer（本脚本默认找 ..\..\..\hip-compat-layer）
rem =====================================================================
setlocal enabledelayedexpansion

set "ROOT=%~dp0..\.."
rem 源码树不在本仓库时（比如另有一份已 hipify 的树），用 TORCH_SRC 指定
if defined TORCH_SRC set "ROOT=%TORCH_SRC%"
for %%i in ("%ROOT%") do set "ROOT=%%~fi"

if not defined PYTHON  set "PYTHON=python"
if not defined HIP_PATH set "HIP_PATH=C:\Program Files\AMD\ROCm\5.7"
if not defined CLANG_BIN set "CLANG_BIN=C:\Program Files\AMD\ROCm\6.1\bin"
if not defined ROCM_COMPAT_DIR set "ROCM_COMPAT_DIR=%ROOT%\..\hip-compat-layer"
if not defined BUILD_DIR set "BUILD_DIR=%ROOT%\..\build-hip57"
if not defined DEVICE_LIB set "DEVICE_LIB=%HIP_PATH%\amdgcn\bitcode"
if not defined CMAKE set "CMAKE=cmake"
if not defined NINJA set "NINJA=ninja"
if not defined ARCH set "ARCH=gfx906"

rem CMake 要的是 ninja 的绝对路径，从 PATH 里解析一个
if not defined NINJA_FULL for /f "delims=" %%i in ('where ninja 2^>nul') do if not defined NINJA_FULL set "NINJA_FULL=%%i"
if not defined NINJA_FULL for /f "delims=" %%i in ('where "%NINJA%" 2^>nul') do if not defined NINJA_FULL set "NINJA_FULL=%%i"
if not defined NINJA_FULL set "NINJA_FULL=%ProgramFiles(x86)%\Microsoft Visual Studio\2022\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe"

if not exist "%HIP_PATH%\include\hip\hip_version.h" (
  echo [error] 找不到 HIP 头：%HIP_PATH%\include\hip\hip_version.h
  echo         设 HIP_PATH 指向 ROCm 5.7 安装目录
  exit /b 2
)
if not exist "%CLANG_BIN%\clang++.exe" (
  echo [error] 找不到 clang++：%CLANG_BIN%\clang++.exe
  echo         设 CLANG_BIN 指向 ROCm 6.1 的 bin
  exit /b 2
)
if not exist "%ROCM_COMPAT_DIR%\cmake\rocm-compat.cmake" (
  echo [error] 找不到兼容层：%ROCM_COMPAT_DIR%
  echo         设 ROCM_COMPAT_DIR 指向 hip-compat-layer 的检出目录
  exit /b 2
)

rem vcvarsall 只为拿 MSVC 的 CRT / rc.exe / Windows SDK，编译器本身用 clang
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if exist "%VSWHERE%" (
  for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSPATH=%%i"
)
if defined VSPATH if exist "!VSPATH!\VC\Auxiliary\Build\vcvarsall.bat" call "!VSPATH!\VC\Auxiliary\Build\vcvarsall.bat" x64 >nul
if not defined VCToolsInstallDir (
  echo [warn] 没找到 vcvarsall，若 %CMAKE% 报找不到 cl 的 CRT，先手动 call vcvarsall x64
)

set "ROCM_PATH=%HIP_PATH%"
set "HIP_PLATFORM=amd"
set "HIP_CLANG_PATH=%CLANG_BIN%"
set "PYTORCH_ROCM_ARCH=%ARCH%"
set "HIP_DEVICE_LIB_PATH=%DEVICE_LIB%"
set "PYTHONUTF8=1"
set "PATH=%HIP_PATH%\bin;%CLANG_BIN%;%PATH%"

rem MIOpen（可选）：不设 MIOPEN_PATH 就用兼容层里的桩，conv 走 ATen 回退；
rem 设成一个真 MIOpen 的安装前缀（lib\cmake\miopen\miopen-config.cmake 在那里），
rem 就把 find_package(miopen) 指过去。注意 LoadHIP.cmake 读的是 **环境变量**
rem MIOPEN_PATH，不是 -D 变量，所以这里直接当环境变量用。
set "MIOPEN_ARG=-DUSE_MIOPEN=OFF"
if defined MIOPEN_PATH (
  if exist "%MIOPEN_PATH%\lib\cmake\miopen\miopen-config.cmake" (
    set "MIOPEN_ARG=-DUSE_MIOPEN=ON -Dmiopen_DIR=%MIOPEN_PATH:\=/%/lib/cmake/miopen"
    echo [info] MIOpen: %MIOPEN_PATH%
  ) else (
    echo [error] MIOPEN_PATH=%MIOPEN_PATH% 下没有 lib\cmake\miopen\miopen-config.cmake
    echo         要么去掉 MIOPEN_PATH，要么指向装了 MIOpen 的前缀
    exit /b 2
  )
)

"%CMAKE%" -S "%ROOT%" -B "%BUILD_DIR%" -G Ninja ^
  -DCMAKE_MAKE_PROGRAM="%NINJA_FULL%" ^
  -DCMAKE_C_COMPILER="%CLANG_BIN:\=/%/clang.exe" ^
  -DCMAKE_CXX_COMPILER="%CLANG_BIN:\=/%/clang++.exe" ^
  -DCMAKE_HIP_COMPILER="%CLANG_BIN:\=/%/clang++.exe" ^
  -DCMAKE_CXX_STANDARD=17 ^
  -DCMAKE_HIP_ARCHITECTURES=%ARCH% ^
  -DCMAKE_HIP_PLATFORM=amd ^
  -DCMAKE_HIP_COMPILER_ROCM_ROOT=%HIP_PATH:\=/% ^
  -DCMAKE_HIP_COMPILER_ROCM_LIB=%ROCM_COMPAT_DIR:\=/%/tools/rocm-shadow/lib ^
  -DCMAKE_HIP_FLAGS="--rocm-path=%HIP_PATH:\=/% -D_ALLOW_COMPILER_AND_STL_VERSION_MISMATCH" ^
  -DCMAKE_CXX_FLAGS="-DNOMINMAX" ^
  -DCMAKE_CXX_COMPILER_LAUNCHER="%PYTHON%;%~dp0strip_fpic.py" ^
  -DCMAKE_C_COMPILER_LAUNCHER="%PYTHON%;%~dp0strip_fpic.py" ^
  -DCMAKE_HIP_COMPILER_LAUNCHER="%PYTHON%;%~dp0strip_fpic.py" ^
  -DCMAKE_PREFIX_PATH="%ROCM_COMPAT_DIR:\=/%/tools/rocm-shadow" ^
  -DROCM_COMPAT_DIR="%ROCM_COMPAT_DIR:\=/%" ^
  -DROCM_COMPAT_MIOPEN_OPS_STUB=OFF ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DPython_EXECUTABLE="%PYTHON:\=/%" ^
  -DUSE_ROCM=ON -DUSE_CUDA=OFF %MIOPEN_ARG% ^
  -DUSE_ROCM_CK_GEMM=OFF -DUSE_ROCM_CK_SDPA=OFF -DUSE_HIPSPARSELT=OFF -DUSE_MSLK=OFF ^
  -DUSE_NCCL=OFF -DUSE_DISTRIBUTED=OFF -DUSE_KINETO=OFF ^
  -DUSE_FBGEMM=OFF -DUSE_NNPACK=OFF -DUSE_QNNPACK=OFF -DUSE_PYTORCH_QNNPACK=OFF -DUSE_XNNPACK=OFF -DUSE_MIMALLOC=OFF ^
  -DUSE_FLASH_ATTENTION=OFF -DUSE_MEM_EFF_ATTENTION=OFF ^
  -DBUILD_TESTING=OFF -DBUILD_PYTHON=ON

set "CMAKE_EXIT=%ERRORLEVEL%"
echo CMAKE_EXIT=%CMAKE_EXIT%
echo BUILD_DIR=%BUILD_DIR%
if not "%CMAKE_EXIT%"=="0" exit /b %CMAKE_EXIT%
