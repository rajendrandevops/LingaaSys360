/** Password policy shared by every browser form; the API remains authoritative.
 * Length counts Unicode code points (Array.from, matching Python len).
 * A special character is printable ASCII punctuation: U+0021–002F,
 * U+003A–0040, U+005B–0060, or U+007B–007E. Whitespace, emoji, and
 * non-ASCII symbols do not satisfy that requirement.
 */
export const PASSWORD_REQUIREMENTS =
  'Use 14 or more characters, including uppercase A–Z, lowercase a–z, a digit 0–9, and ASCII punctuation (for example !, @, or #). Avoid common passwords and your name, username, email name, or organization name.';

export function passwordPolicyErrors(
  password: string,
  context: { username?: string; email?: string; displayName?: string } = {},
): string[] {
  const characters = Array.from(password);
  const errors: string[] = [];
  if (characters.length < 14) errors.push('Use at least 14 characters.');
  if (!/[A-Z]/.test(password))
    errors.push('Include an uppercase ASCII letter (A–Z).');
  if (!/[a-z]/.test(password))
    errors.push('Include a lowercase ASCII letter (a–z).');
  if (!/[0-9]/.test(password)) errors.push('Include an ASCII digit (0–9).');
  if (
    !characters.some((character) => {
      const value = character.codePointAt(0)!;
      return (
        (value >= 33 && value <= 47) ||
        (value >= 58 && value <= 64) ||
        (value >= 91 && value <= 96) ||
        (value >= 123 && value <= 126)
      );
    })
  )
    errors.push('Include an ASCII punctuation mark (for example !, @, or #).');
  if (
    characters.some((character) => {
      const value = character.codePointAt(0)!;
      return value >= 0xd800 && value <= 0xdfff;
    })
  )
    errors.push('Password contains invalid Unicode text.');
  const comparable = Array.from(password.toLowerCase())
    .filter((character) => /[\p{L}\p{N}]/u.test(character))
    .join('');
  if (
    /^(?:password|passw0rd|qwerty|welcome|letmein|admin|administrator|changeme|iloveyou)\d*$/.test(
      comparable,
    )
  )
    errors.push('Choose a password that is not commonly used.');
  const parts = [
    context.username ?? '',
    context.email?.split('@', 1)[0] ?? '',
    context.displayName ?? '',
    ...(context.displayName ?? '').split(/[^\p{L}\p{N}]+/u),
  ];
  if (
    parts.some((part) => {
      const identifier = Array.from(part.toLowerCase())
        .filter((character) => /[\p{L}\p{N}]/u.test(character))
        .join('');
      return identifier.length >= 3 && comparable.includes(identifier);
    })
  )
    errors.push('Do not include your username, email name, or display name.');
  if (comparable.includes('lingaasys'))
    errors.push('Do not include the organization name.');
  return errors;
}

export function passwordConfirmationError(
  password: string,
  confirmation: string,
): string | null {
  return password === confirmation ? null : 'Passwords do not match.';
}
