#pragma once
#include <array>
#include <cstdint>

namespace managed_msi::policy {
// Reviewed source release gate, NOT an MSI property/configuration override.
// No signed broker deployment or server execution-capability issuer is qualified.
inline constexpr bool enabled = false;
inline constexpr wchar_t broker_sha256[] = L"";
inline constexpr wchar_t publisher_sha256[] = L"";
// P-256 X/Y public coordinates only; never a signing private key. All-zero
// unprovisioned trust must fail before any pipe or server contact.
inline constexpr std::array<std::uint8_t, 64> server_key{};
}
