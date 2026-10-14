export function validVerificationCode(code: string, recovery = false) {
  return recovery
    ? /^[A-F0-9]{8}-[A-F0-9]{8}$/i.test(code.trim())
    : /^\d{6}$/.test(code);
}

export function challengeExpired(expiresAt: number, now = Date.now()) {
  return expiresAt > 0 && now >= expiresAt;
}
