#include "ManagedLifecycleCA.h"
#include <bcrypt.h>
#include <array>

namespace managed_msi {
namespace {
bool Hex(wchar_t ch) noexcept {
    return (ch >= L'0' && ch <= L'9') || (ch >= L'a' && ch <= L'f');
}
bool Guid(const std::wstring& s) noexcept {
    if (s.size() != 38 || s.front() != L'{' || s.back() != L'}') return false;
    for (size_t i = 1; i < 37; ++i) {
        if (i == 9 || i == 14 || i == 19 || i == 24) {
            if (s[i] != L'-') return false;
        } else if (!Hex(s[i])) return false;
    }
    return true;
}
bool Read(MSIHANDLE session, const wchar_t* name, std::wstring& value) {
    std::array<wchar_t, kMaxContext + 1> buffer{};
    DWORD count = kMaxContext + 1;
    const UINT result = MsiGetPropertyW(session, name, buffer.data(), &count);
    if (result != ERROR_SUCCESS || count > kMaxContext) return false;
    value.assign(buffer.data(), count);
    SecureZeroMemory(buffer.data(), sizeof(buffer));
    return true;
}
bool Kind(MSIHANDLE session, wchar_t& kind) {
    const wchar_t* components[] = {L"AgentExecutable", L"AgentStateDirectory", L"AgentLogDirectory"};
    bool present = false, removing = false, writing = false;
    for (const auto* component : components) {
        INSTALLSTATE installed = INSTALLSTATE_UNKNOWN, action = INSTALLSTATE_UNKNOWN;
        if (MsiGetComponentStateW(session, component, &installed, &action) != ERROR_SUCCESS) return false;
        // DEFAULT/UNKNOWN/BROKEN are not guessed into a destructive operation.
        if (installed != INSTALLSTATE_ABSENT && installed != INSTALLSTATE_LOCAL && installed != INSTALLSTATE_SOURCE) return false;
        if (action != INSTALLSTATE_ABSENT && action != INSTALLSTATE_LOCAL && action != INSTALLSTATE_SOURCE) return false;
        present |= installed != INSTALLSTATE_ABSENT;
        removing |= installed != INSTALLSTATE_ABSENT && action == INSTALLSTATE_ABSENT;
        writing |= action != INSTALLSTATE_ABSENT;
    }
    // Mixed component changes need feature authority; never infer from REMOVE,
    // REINSTALL or UPGRADINGPRODUCTCODE. Broker verifies the exact native scope.
    kind = removing ? (writing ? L'f' : L'r') : (present ? L'p' : L'i');
    return true;
}
}

bool Parse(const std::wstring& value, Context& context) noexcept {
    try {
        // Fixed public context only: version/product/nonce/kind. No paths, secret,
        // URL, server key, success flag or caller-provided operation approval.
        if (value.size() != 109 || value.substr(0, 3) != L"N1|" || value[41] != L'|' || value[106] != L'|') return false;
        Context parsed{value.substr(3, 38), value.substr(42, 64), value[107]};
        if (value[108] != L'|' || !Guid(parsed.product)) return false;
        for (auto ch : parsed.nonce) if (!Hex(ch)) return false;
        if (parsed.kind != L'i' && parsed.kind != L'r' && parsed.kind != L'p' && parsed.kind != L'f') return false;
        context = parsed;
        return true;
    } catch (...) { return false; }
}

bool Prepare(MSIHANDLE session) noexcept {
    try {
        if (!session || MsiGetMode(session, MSIRUNMODE_SCHEDULED) || MsiGetMode(session, MSIRUNMODE_ROLLBACK) || MsiGetMode(session, MSIRUNMODE_COMMIT)) return false;
        if (!MsiGetMode(session, MSIRUNMODE_ROLLBACKENABLED)) return false;
        std::wstring product;
        if (!Read(session, L"ProductCode", product)) return false;
        for (auto& ch : product) if (ch >= L'A' && ch <= L'F') ch += L'a' - L'A';
        if (!Guid(product)) return false;
        wchar_t kind = L'?';
        if (!Kind(session, kind)) return false;
        std::array<UCHAR, 32> random{};
        if (BCryptGenRandom(nullptr, random.data(), static_cast<ULONG>(random.size()), BCRYPT_USE_SYSTEM_PREFERRED_RNG) < 0) return false;
        std::wstring nonce;
        for (auto byte : random) { nonce += L"0123456789abcdef"[byte >> 4]; nonce += L"0123456789abcdef"[byte & 15]; }
        SecureZeroMemory(random.data(), sizeof(random));
        const std::wstring data = L"N1|" + product + L"|" + nonce + L"|" + kind + L"|";
        Context checked;
        if (!Parse(data, checked)) return false;
        // Freeze this context into all three script actions before scheduling.
        // Hidden authoring is defense in depth; these fields are not secrets
        // or authorization. No enrollment/removal secret is read by this DLL.
        for (const auto* name : {L"ManagedLifecycleBegin", L"ManagedLifecycleRecovery", L"ManagedLifecycleOutcome"}) {
            if (MsiSetPropertyW(session, name, data.c_str()) != ERROR_SUCCESS) return false;
        }
        return true;
    } catch (...) { return false; }
}

bool Invoke(MSIHANDLE session, Stage stage) noexcept {
    try {
        if (!session) return false;
        const auto expected = stage == Stage::begin ? MSIRUNMODE_SCHEDULED : stage == Stage::recovery ? MSIRUNMODE_ROLLBACK : MSIRUNMODE_COMMIT;
        if (!MsiGetMode(session, expected)) return false;
        // Deferred actions cannot query component state/active database. Commit
        // cannot query ProductCode either; use the prepared public context.
        std::wstring data;
        Context context;
        if (!Read(session, L"CustomActionData", data) || !Parse(data, context)) return false;
        const bool result = Exchange(context, stage);
        if (stage == Stage::begin) return result;
        // A failed receipt must not interrupt Windows Installer's native rollback
        // or manufacture commit success. Durable begin remains unresolved and
        // blocks reuse; broker recovery retains the start intent independently.
        return true;
    } catch (...) { return stage != Stage::begin; }
}
}

extern "C" UINT __stdcall PrepareManagedLifecycle(MSIHANDLE session) noexcept {
    return managed_msi::Prepare(session) ? ERROR_SUCCESS : ERROR_INSTALL_FAILURE;
}
extern "C" UINT __stdcall BeginManagedLifecycle(MSIHANDLE session) noexcept {
    return managed_msi::Invoke(session, managed_msi::Stage::begin) ? ERROR_SUCCESS : ERROR_INSTALL_FAILURE;
}
extern "C" UINT __stdcall RecordManagedRecovery(MSIHANDLE session) noexcept {
    if (!managed_msi::Invoke(session, managed_msi::Stage::recovery)) {
        // Do not prevent Windows Installer from restoring its own script.
        // No receipt success is inferred; the durable start remains unresolved.
        return ERROR_SUCCESS;
    }
    return ERROR_SUCCESS;
}
extern "C" UINT __stdcall RecordManagedOutcome(MSIHANDLE session) noexcept {
    managed_msi::Invoke(session, managed_msi::Stage::outcome);
    // MSI commit is not final Setup success. Setup still requires independent
    // service/backend evidence; uncertain outcome keeps durable reservation.
    return ERROR_SUCCESS;
}
