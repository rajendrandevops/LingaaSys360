#include "ManagedLifecycleCA.h"
#include "NativeTrustPolicy.h"
#include <bcrypt.h>
#include <wintrust.h>
#include <softpub.h>
#include <wincrypt.h>
#include <shlobj.h>
#include <aclapi.h>
#include <array>
#include <vector>
#include <algorithm>
#include <cstring>

namespace managed_msi {
namespace {
struct Handle {
    HANDLE value = INVALID_HANDLE_VALUE;
    ~Handle() { if (value != INVALID_HANDLE_VALUE && value != nullptr) CloseHandle(value); }
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
    Handle() = default;
};
bool Pin(const wchar_t* text, const BYTE* value) {
    if (!text || wcslen(text) != 64) return false;
    BYTE difference = 0;
    for (size_t i = 0; i < 32; ++i) {
        auto digit = [](wchar_t c) -> int { if (c >= L'0' && c <= L'9') return c - L'0'; if (c >= L'a' && c <= L'f') return c - L'a' + 10; return -1; };
        int a = digit(text[2 * i]), b = digit(text[2 * i + 1]);
        if (a < 0 || b < 0) return false;
        difference |= static_cast<BYTE>(value[i] ^ static_cast<BYTE>((a << 4) | b));
    }
    return difference == 0;
}
bool Sha(const BYTE* bytes, size_t size, std::array<BYTE, 32>& digest) {
    if (size > 128 * 1024 * 1024) return false;
    BCRYPT_ALG_HANDLE algorithm = nullptr;
    if (BCryptOpenAlgorithmProvider(&algorithm, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) return false;
    const auto status = BCryptHash(algorithm, nullptr, 0, const_cast<PUCHAR>(bytes), static_cast<ULONG>(size), digest.data(), static_cast<ULONG>(digest.size()));
    BCryptCloseAlgorithmProvider(algorithm, 0);
    return status >= 0;
}
bool TrustedSid(PSID sid) {
    if (!sid || !IsValidSid(sid)) return false;
    if (IsWellKnownSid(sid, WinLocalSystemSid) || IsWellKnownSid(sid, WinBuiltinAdministratorsSid)) return true;
    // The well-known service SID is independently resolved by Windows, not IPC.
    BYTE trusted[SECURITY_MAX_SID_SIZE]{}; DWORD size = sizeof(trusted), domainSize = 64;
    wchar_t domain[64]{}; SID_NAME_USE use{};
    return LookupAccountNameW(nullptr, L"NT SERVICE\\TrustedInstaller", trusted, &size, domain, &domainSize, &use) && EqualSid(sid, trusted);
}
bool Acl(const std::wstring& path) {
    const DWORD attributes = GetFileAttributesW(path.c_str());
    if (attributes == INVALID_FILE_ATTRIBUTES || (attributes & FILE_ATTRIBUTE_REPARSE_POINT)) return false;
    PSID owner = nullptr; PACL dacl = nullptr; PSECURITY_DESCRIPTOR descriptor = nullptr;
    if (GetNamedSecurityInfoW(const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION, &owner, nullptr, &dacl, nullptr, &descriptor) != ERROR_SUCCESS) return false;
    bool allowed = TrustedSid(owner) && dacl && IsValidAcl(dacl) && dacl->AceCount > 0;
    for (DWORD i = 0; allowed && i < dacl->AceCount; ++i) {
        void* value = nullptr;
        if (!GetAce(dacl, i, &value)) { allowed = false; break; }
        const auto* header = static_cast<ACE_HEADER*>(value);
        if (header->AceFlags & INHERIT_ONLY_ACE) continue;
        if (header->AceType == ACCESS_DENIED_ACE_TYPE) continue;
        if (header->AceType != ACCESS_ALLOWED_ACE_TYPE) { allowed = false; break; }
        auto* ace = static_cast<ACCESS_ALLOWED_ACE*>(value);
        constexpr DWORD mutations = GENERIC_ALL | GENERIC_WRITE | DELETE | WRITE_DAC | WRITE_OWNER | FILE_WRITE_DATA | FILE_APPEND_DATA | FILE_WRITE_EA | FILE_WRITE_ATTRIBUTES | FILE_DELETE_CHILD;
        if ((ace->Mask & mutations) && !TrustedSid(&ace->SidStart)) allowed = false;
    }
    if (descriptor) LocalFree(descriptor);
    return allowed;
}
bool Signature(const std::wstring& path, HANDLE held) {
    WINTRUST_FILE_INFO file{}; file.cbStruct = sizeof(file); file.pcwszFilePath = path.c_str(); file.hFile = held;
    WINTRUST_DATA trust{}; trust.cbStruct = sizeof(trust); trust.dwUIChoice = WTD_UI_NONE;
    trust.fdwRevocationChecks = WTD_REVOKE_WHOLECHAIN; trust.dwUnionChoice = WTD_CHOICE_FILE; trust.pFile = &file;
    trust.dwStateAction = WTD_STATEACTION_VERIFY;
    trust.dwProvFlags = WTD_REVOCATION_CHECK_CHAIN_EXCLUDE_ROOT | WTD_CACHE_ONLY_URL_RETRIEVAL;
    GUID action = WINTRUST_ACTION_GENERIC_VERIFY_V2;
    bool ok = WinVerifyTrust(nullptr, &action, &trust) == ERROR_SUCCESS;
    // Pin the signer of the chain actually selected by WinVerifyTrust, not an
    // arbitrary certificate in the file or a caller-provided friendly name.
    auto* provider = ok ? WTHelperProvDataFromStateData(trust.hWVTStateData) : nullptr;
    auto* signer = provider ? WTHelperGetProvSignerFromChain(provider, 0, FALSE, 0) : nullptr;
    auto* certificate = signer && signer->csCertChain > 0 ? signer->pasCertChain[0].pCert : nullptr;
    std::array<BYTE, 32> digest{};
    ok = certificate && Sha(certificate->pbCertEncoded, certificate->cbCertEncoded, digest) && Pin(policy::publisher_sha256, digest.data());
    trust.dwStateAction = WTD_STATEACTION_CLOSE; WinVerifyTrust(nullptr, &action, &trust);
    return ok;
}
bool Peer(HANDLE pipe, Handle& process, Handle& image) {
    ULONG pid = 0;
    if (!GetNamedPipeServerProcessId(pipe, &pid) || !pid) return false;
    process.value = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, FALSE, pid);
    if (!process.value || WaitForSingleObject(process.value, 0) != WAIT_TIMEOUT) return false;
    Handle token;
    if (!OpenProcessToken(process.value, TOKEN_QUERY, &token.value)) return false;
    alignas(TOKEN_USER) std::array<BYTE, 256> tokenBytes{}; DWORD returned = 0;
    if (!GetTokenInformation(token.value, TokenUser, tokenBytes.data(), static_cast<DWORD>(tokenBytes.size()), &returned)
        || !IsWellKnownSid(reinterpret_cast<TOKEN_USER*>(tokenBytes.data())->User.Sid, WinLocalSystemSid)) return false;
    wchar_t path[32768]{}; DWORD count = 32768;
    if (!QueryFullProcessImageNameW(process.value, 0, path, &count)) return false;
    PWSTR programFiles = nullptr;
    if (FAILED(SHGetKnownFolderPath(FOLDERID_ProgramFiles, KF_FLAG_DEFAULT, nullptr, &programFiles))) return false;
    const std::wstring expected = std::wstring(programFiles) + L"\\LingaaSys360\\InstallerBroker\\LingaaSysEnrollmentBroker.exe";
    CoTaskMemFree(programFiles);
    if (_wcsicmp(path, expected.c_str()) != 0) return false;
    for (std::wstring current = expected; current.size() > 3;) {
        if (!Acl(current)) return false;
        const auto split = current.find_last_of(L'\\');
        if (split == std::wstring::npos) return false;
        current.resize(split);
    }
    image.value = CreateFileW(expected.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (image.value == INVALID_HANDLE_VALUE) return false;
    BY_HANDLE_FILE_INFORMATION info{};
    if (!GetFileInformationByHandle(image.value, &info) || (info.dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY)) != 0 || info.nFileSizeHigh || !info.nFileSizeLow || info.nFileSizeLow > 128 * 1024 * 1024) return false;
    std::vector<BYTE> bytes(info.nFileSizeLow); DWORD read = 0;
    if (!ReadFile(image.value, bytes.data(), info.nFileSizeLow, &read, nullptr) || read != info.nFileSizeLow) return false;
    std::array<BYTE, 32> digest{};
    return Sha(bytes.data(), bytes.size(), digest) && Pin(policy::broker_sha256, digest.data()) && Signature(expected, image.value);
}
bool Io(HANDLE pipe, void* bytes, DWORD size, bool writing) {
    OVERLAPPED operation{}; Handle event; event.value = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    if (!event.value) return false;
    operation.hEvent = event.value; DWORD count = 0;
    BOOL ok = writing ? WriteFile(pipe, bytes, size, &count, &operation) : ReadFile(pipe, bytes, size, &count, &operation);
    if (!ok) {
        if (GetLastError() != ERROR_IO_PENDING) return false;
        if (WaitForSingleObject(event.value, 3000) != WAIT_OBJECT_0) {
            CancelIoEx(pipe, &operation);
            GetOverlappedResult(pipe, &operation, &count, TRUE); // drain before stack storage disappears
            return false;
        }
        if (!GetOverlappedResult(pipe, &operation, &count, FALSE)) return false;
    }
    return count == size;
}
}

bool Exchange(const Context& context, Stage stage) noexcept {
    try {
        // Release qualification is compile-time/source-controlled, never caller
        // data. Unprovisioned pin/key refuses BEFORE local pipe contact.
        if constexpr (!policy::enabled) return false;
        if (wcslen(policy::broker_sha256) != 64 || wcslen(policy::publisher_sha256) != 64 || std::all_of(policy::server_key.begin(), policy::server_key.end(), [](BYTE b) { return b == 0; })) return false;
        Handle pipe, process, image;
        pipe.value = CreateFileW(L"\\\\.\\pipe\\LingaaSys360.ManagedMsi.v1", GENERIC_READ | GENERIC_WRITE, 0, nullptr, OPEN_EXISTING, FILE_FLAG_OVERLAPPED | SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, nullptr);
        if (pipe.value == INVALID_HANDLE_VALUE || !Peer(pipe.value, process, image)) return false;
        const wchar_t stageCode = stage == Stage::begin ? L'b' : stage == Stage::recovery ? L'r' : L'c';
        std::wstring message = std::wstring(1, stageCode) + L"|N1|" + context.product + L"|" + context.nonce + L"|" + context.kind + L"|";
        DWORD size = static_cast<DWORD>(message.size() * sizeof(wchar_t));
        if (!Io(pipe.value, &size, sizeof(size), true) || !Io(pipe.value, message.data(), size, true)) return false;
        DWORD length = 0;
        std::array<BYTE, 512> reply{};
        if (!Io(pipe.value, &length, sizeof(length), false) || !length || length > reply.size() || !Io(pipe.value, reply.data(), length, false)) return false;
        if (WaitForSingleObject(process.value, 0) != WAIT_TIMEOUT) return false;
        if (stage != Stage::begin) return length == 8 && std::memcmp(reply.data(), "RECORDED", 8) == 0;
        // Actual authorization capability verification lives in NativePermit.cpp;
        // neither a transport ACK nor a signed-looking JSON can reach success.
        extern bool VerifyPermit(const BYTE*, DWORD, const Context&, Stage) noexcept;
        return VerifyPermit(reply.data(), length, context, stage);
    } catch (...) { return false; }
}
}
