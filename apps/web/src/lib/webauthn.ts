/** Native browser ceremonies. Hybrid/phone QR is controlled by the browser. */
export type Ceremony = {
  challenge_id: string;
  publicKey: Record<string, unknown>;
};
export function decode(value: string): ArrayBuffer {
  const bytes = Uint8Array.from(
    atob(value.replace(/-/g, '+').replace(/_/g, '/')),
    (c) => c.charCodeAt(0),
  );
  return bytes.buffer;
}
export function encode(value: ArrayBuffer): string {
  return btoa(String.fromCharCode(...new Uint8Array(value)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}
export function passkeysAvailable(): boolean {
  return (
    window.location.protocol === 'https:' &&
    window.isSecureContext &&
    typeof PublicKeyCredential !== 'undefined' &&
    Boolean(navigator.credentials)
  );
}
export async function browserCeremony(
  ceremony: Ceremony,
  register: boolean,
): Promise<Record<string, unknown>> {
  if (!passkeysAvailable())
    throw new Error(
      'Passkeys require HTTPS and a compatible browser. Use your recovery code if needed.',
    );
  const options = ceremony.publicKey;
  const descriptors = (items: unknown) =>
    (items as { id: string; type: 'public-key' }[] | undefined)?.map(
      (item) => ({ ...item, id: decode(item.id) }),
    );
  let credential: Credential | null;
  if (register) {
    const user = options.user as {
      id: string;
      name: string;
      displayName: string;
    };
    credential = await navigator.credentials.create({
      publicKey: {
        ...options,
        challenge: decode(options.challenge as string),
        user: { ...user, id: decode(user.id) },
        excludeCredentials: descriptors(options.excludeCredentials),
      } as PublicKeyCredentialCreationOptions,
    });
  } else {
    credential = await navigator.credentials.get({
      publicKey: {
        ...options,
        challenge: decode(options.challenge as string),
        allowCredentials: descriptors(options.allowCredentials),
      } as PublicKeyCredentialRequestOptions,
    });
  }
  if (!credential)
    throw new Error(
      'Verification was cancelled. Your current method is unchanged.',
    );
  const key = credential as PublicKeyCredential;
  const response = key.response;
  const common = { id: key.id, rawId: encode(key.rawId), type: key.type };
  if (register) {
    const attestation = response as AuthenticatorAttestationResponse;
    return {
      ...common,
      response: {
        clientDataJSON: encode(response.clientDataJSON),
        attestationObject: encode(attestation.attestationObject),
      },
    };
  }
  const assertion = response as AuthenticatorAssertionResponse;
  return {
    ...common,
    response: {
      clientDataJSON: encode(response.clientDataJSON),
      authenticatorData: encode(assertion.authenticatorData),
      signature: encode(assertion.signature),
      userHandle: assertion.userHandle ? encode(assertion.userHandle) : null,
    },
  };
}
