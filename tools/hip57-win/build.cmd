@echo off
rem =====================================================================
rem  build.cmd —— 编一个 ninja 目标（默认按依赖顺序编出可 import 的 torch）
rem
rem  用法：
rem    tools\hip57-win\build.cmd                 rem 编 torch_python.dll（连带 torch_hip / torch_cpu）
rem    tools\hip57-win\build.cmd torch_cpu.dll
rem    tools\hip57-win\build.cmd caffe2_nvrtc            rem 别漏，否则 import torch 会在 _cuda_init 里挂
rem    tools\hip57-win\build.cmd torch_python.dll 8      rem 第二个参数是 -j
rem
rem  环境变量（都可选）：HIP_PATH / CLANG_BIN / BUILD_DIR / ARCH / PYTHON
rem  日志写到 %BUILD_DIR%\..\build-<target>.log，末尾带 NINJA_EXIT=<code>
rem =====================================================================
setlocal enabledelayedexpansion

set "ROOT=%~dp0..\.."
if defined TORCH_SRC set "ROOT=%TORCH_SRC%"
for %%i in ("%ROOT%") do set "ROOT=%%~fi"

set "TARGET=%~1"
if "%TARGET%"=="" set "TARGET=torch_python.dll"
set "JOBS=%~2"
if "%JOBS%"=="" set "JOBS=4"

if not defined HIP_PATH set "HIP_PATH=C:\Program Files\AMD\ROCm\5.7"
if not defined CLANG_BIN set "CLANG_BIN=C:\Program Files\AMD\ROCm\6.1\bin"
if not defined BUILD_DIR set "BUILD_DIR=%ROOT%\..\build-hip57"
if not defined DEVICE_LIB set "DEVICE_LIB=%HIP_PATH%\amdgcn\bitcode"
if not defined ARCH set "ARCH=gfx906"
if not defined PYTHON set "PYTHON=python"

set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if exist "%VSWHERE%" (
  for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSPATH=%%i"
)
if defined VSPATH if exist "!VSPATH!\VC\Auxiliary\Build\vcvarsall.bat" call "!VSPATH!\VC\Auxiliary\Build\vcvarsall.bat" x64 >nul

set "HIP_PLATFORM=amd"
set "PYTORCH_ROCM_ARCH=%ARCH%"
set "HIP_DEVICE_LIB_PATH=%DEVICE_LIB%"
set "PYTHONUTF8=1"
set "PATH=%HIP_PATH%\bin;%CLANG_BIN%;%PATH%"

if not exist "%BUILD_DIR%\build.ninja" (
  echo [error] %BUILD_DIR% 还没 configure，先跑 tools\hip57-win\configure.cmd
  exit /b 2
)

cd /d "%BUILD_DIR%"
rem torch_cpu 的链接行里有个裸 -lm.lib（来源未定位），放个空归档顶住
if not exist m.lib "%PYTHON%" "%~dp0make-stub-m.py" m.lib

set "LOG=%BUILD_DIR%\..\build-%TARGET%.log"
set "LOG=%LOG:.dll=%"
for %%i in ("%LOG%") do set "LOG=%%~fi"
set "NINJA=%NINJA_FULL%"
if not defined NINJA for /f "delims=" %%i in ('where ninja 2^>nul') do if not defined NINJA set "NINJA=%%i"
if not defined NINJA set "NINJA=%ProgramFiles(x86)%\Microsoft Visual Studio\2022\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe"

echo [build] target=%TARGET% jobs=%JOBS% log="%LOG%"
"%NINJA%" -j %JOBS% -k 40 %TARGET% > "%LOG%" 2>&1
set "CODE=!ERRORLEVEL!"
(echo NINJA_EXIT=!CODE!)>>"%LOG%"
echo NINJA_EXIT=!CODE!
exit /b !CODE!
