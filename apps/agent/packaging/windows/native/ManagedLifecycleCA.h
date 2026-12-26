#pragma once
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <msi.h>
#include <msiquery.h>
#include <string>

namespace managed_msi {
constexpr DWORD kMaxContext = 256;
enum class Stage { begin, recovery, outcome };
struct Context {
    std::wstring product;
    std::wstring nonce;
    wchar_t kind = L'?';
};
bool Parse(const std::wstring& text, Context& context) noexcept;
bool Prepare(MSIHANDLE session) noexcept;
bool Invoke(MSIHANDLE session, Stage stage) noexcept;
// Protected policy, broker identity and durable server claim are independent
// of MSI properties. Default policy refuses before even opening a pipe.
bool Exchange(const Context& context, Stage stage) noexcept;
}
