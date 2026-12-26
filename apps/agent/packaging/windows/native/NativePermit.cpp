#include "ManagedLifecycleCA.h"
#include "NativeTrustPolicy.h"
#include <bcrypt.h>
#include <array>
#include <algorithm>
#include <cstring>

namespace managed_msi {
namespace {
constexpr DWORD kPayload = 212, kSignature = 64;
bool Nonzero(const BYTE* bytes, size_t count) {
    BYTE bits = 0;
    for (size_t i = 0; i < count; ++i) bits |= bytes[i];
    return bits != 0;
}
bool HexBytes(const std::wstring& value, BYTE* target, size_t count) {
    std::wstring digits;
    for (const auto ch : value) if (ch != L'{' && ch != L'}' && ch != L'-') digits += ch;
    if (digits.size() != count * 2) return false;
    for (size_t i = 0; i < count; ++i) {
        auto digit = [](wchar_t c) -> int { if (c >= L'0' && c <= L'9') return c - L'0'; if (c >= L'a' && c <= L'f') return c - L'a' + 10; return -1; };
        const int a = digit(digits[2 * i]), b = digit(digits[2 * i + 1]);
        if (a < 0 || b < 0) return false;
        target[i] = static_cast<BYTE>((a << 4) | b);
    }
    return true;
}
std::uint64_t U64(const BYTE* raw) {
    std::uint64_t result = 0;
    for (unsigned i = 0; i < 8; ++i) result |= static_cast<std::uint64_t>(raw[i]) << (i * 8);
    return result;
}
bool Verify(const BYTE* raw) {
    if (!Nonzero(policy::server_key.data(), policy::server_key.size())) return false;
    BCRYPT_ALG_HANDLE sha = nullptr, ecdsa = nullptr; BCRYPT_KEY_HANDLE key = nullptr;
    bool ok = false;
    struct Public { BCRYPT_ECCKEY_BLOB header; BYTE coordinates[64]; } blob{};
    blob.header.dwMagic = BCRYPT_ECDSA_PUBLIC_P256_MAGIC; blob.header.cbKey = 32;
    std::memcpy(blob.coordinates, policy::server_key.data(), sizeof(blob.coordinates));
    std::array<BYTE, 32> digest{};
    if (BCryptOpenAlgorithmProvider(&sha, BCRYPT_SHA256_ALGORITHM, nullptr, 0) >= 0
        && BCryptHash(sha, nullptr, 0, const_cast<PUCHAR>(raw), kPayload, digest.data(), static_cast<ULONG>(digest.size())) >= 0
        && BCryptOpenAlgorithmProvider(&ecdsa, BCRYPT_ECDSA_P256_ALGORITHM, nullptr, 0) >= 0
        && BCryptImportKeyPair(ecdsa, nullptr, BCRYPT_ECCPUBLIC_BLOB, &key, reinterpret_cast<PUCHAR>(&blob), sizeof(blob), 0) >= 0) {
        ok = BCryptVerifySignature(key, nullptr, digest.data(), static_cast<ULONG>(digest.size()), const_cast<PUCHAR>(raw + kPayload), kSignature, 0) >= 0;
    }
    if (key) BCryptDestroyKey(key);
    if (ecdsa) BCryptCloseAlgorithmProvider(ecdsa, 0);
    if (sha) BCryptCloseAlgorithmProvider(sha, 0);
    return ok;
}
}

bool VerifyPermit(const BYTE* raw, DWORD size, const Context& context, Stage stage) noexcept {
    try {
        if (!raw || size != kPayload + kSignature || std::memcmp(raw, "LSMSI01\0", 8) != 0 || raw[10] || raw[11]) return false;
        const BYTE expected = stage == Stage::begin ? 'b' : stage == Stage::recovery ? 'r' : 'c';
        if (raw[8] != expected || raw[9] != static_cast<BYTE>(context.kind)) return false;
        std::array<BYTE, 32> nonce{}; std::array<BYTE, 16> product{};
        if (!HexBytes(context.nonce, nonce.data(), nonce.size()) || !HexBytes(context.product, product.data(), product.size())
            || std::memcmp(raw + 12, nonce.data(), nonce.size()) || std::memcmp(raw + 44, product.data(), product.size())) return false;
        // Operation/claim/machine/package/policy bindings are mandatory. The
        // independently authenticated broker must additionally attest the actual
        // MSI transaction/package lease, target device and its current UID. These
        // signed assertions alone cannot establish native truth/peer provenance.
        if (!Nonzero(raw + 60, 16) || !Nonzero(raw + 76, 16) || !Nonzero(raw + 92, 16)
            || !Nonzero(raw + 156, 32) || !U64(raw + 188)) return false;
        if (context.kind != L'i' && (!Nonzero(raw + 108, 16) || !Nonzero(raw + 124, 32))) return false;
        FILETIME file{}; GetSystemTimeAsFileTime(&file); ULARGE_INTEGER ticks{};
        ticks.LowPart = file.dwLowDateTime; ticks.HighPart = file.dwHighDateTime;
        const auto now = ticks.QuadPart / 10000000ULL - 11644473600ULL;
        const auto issued = U64(raw + 196), expires = U64(raw + 204);
        if (issued > now + 5 || expires <= now || expires <= issued || expires - issued > 30) return false;
        return Verify(raw);
    } catch (...) { return false; }
}
}
