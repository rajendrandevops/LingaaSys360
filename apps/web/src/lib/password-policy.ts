/** The server selects role/environment rules. Missing metadata fails strong.
 * Length counts Unicode code points, matching Python len; text is never normalized.
 */
export type PasswordPolicy = {
  min_length: number;
  max_length: number;
  require_categories: boolean;
};
const STRONG_POLICY: PasswordPolicy = {
  min_length: 14,
  max_length: 128,
  require_categories: true,
};
export function passwordRequirements(
  policy: PasswordPolicy = STRONG_POLICY,
): string {
  return `Use ${policy.min_length} to ${policy.max_length} characters. ${policy.require_categories ? 'Include uppercase A–Z, lowercase a–z, a digit 0–9, and ASCII punctuation (for example !, @, or #). ' : 'Character categories are optional. Spaces and Unicode passphrases are allowed. '}Avoid common passwords and your name, username, email name, or organization name.`;
}
export const PASSWORD_REQUIREMENTS = passwordRequirements();

export function passwordPolicyErrors(
  password: string,
  context: {
    username?: string;
    email?: string;
    displayName?: string;
    policy?: PasswordPolicy;
  } = {},
): string[] {
  const policy = context.policy ?? STRONG_POLICY;
  const characters = Array.from(password);
  const errors: string[] = [];
  if (password && /^\s+$/u.test(password))
    errors.push('Password must not contain only whitespace.');
  if (characters.length < policy.min_length)
    errors.push(`Use at least ${policy.min_length} characters.`);
  if (characters.length > policy.max_length)
    errors.push(`Use at most ${policy.max_length} characters.`);
  if (policy.require_categories && !/[A-Z]/.test(password))
    errors.push('Include an uppercase ASCII letter (A–Z).');
  if (policy.require_categories && !/[a-z]/.test(password))
    errors.push('Include a lowercase ASCII letter (a–z).');
  if (policy.require_categories && !/[0-9]/.test(password))
    errors.push('Include an ASCII digit (0–9).');
  if (
    policy.require_categories &&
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
    [
      '123456',
      '1234567',
      '12345678',
      '123456789',
      '1234567890',
      '654321',
      '111111',
      '000000',
      'abc123',
      'abcdef',
    ].includes(comparable) ||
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
