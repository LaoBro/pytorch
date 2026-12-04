// ROCM_COMPAT: clang++（GNU 前端）下 torch 顶层 CMakeLists 的 MSVC 分支不生效，
// EXPORT_AOTI_FUNCTIONS 没有被定义，AOTI_TORCH_EXPORT 退化成 __declspec(dllimport)，
// 在这里定义函数报 dllimport cannot be applied to non-inline function definition。
// 这三个 TU 是 torch_cpu 里 AOTI C API 的实现，本来就该导出，显式打开。
#define EXPORT_AOTI_FUNCTIONS 1
#include <torch/csrc/inductor/aoti_torch/c/macros.h>
#include <torch/csrc/shim_exception_state.h>
#include <string>

namespace torch::csrc::shim::details {
// Thread local storage for the most recent exception's message and backtrace.
thread_local std::string torch_exception_what;

// Thread local storage for the most recent exception's message.
thread_local std::string torch_exception_what_without_backtrace;

AOTI_TORCH_EXPORT void set_torch_exception_what(
    const std::string& our_message) {
  torch_exception_what = our_message;
}

AOTI_TORCH_EXPORT void set_torch_exception_what_without_backtrace(

    const std::string& our_message) {
  torch_exception_what_without_backtrace = our_message;
}

AOTI_TORCH_EXPORT const std::string& get_torch_exception_what() {
  return torch_exception_what;
}

AOTI_TORCH_EXPORT const std::string&
get_torch_exception_what_without_backtrace() {
  return torch_exception_what_without_backtrace;
}
} // namespace torch::csrc::shim::details
