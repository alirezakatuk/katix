// Face ID / Touch ID (WebAuthn platform authenticator) helpers.
const b2u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const u2b = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (s.length % 4)) % 4)), (c) => c.charCodeAt(0));
export const supported = () => !!(window.PublicKeyCredential && navigator.credentials && window.isSecureContext);
export async function createCredential(opts) {
  const pk = { ...opts, challenge: u2b(opts.challenge), user: { ...opts.user, id: u2b(opts.user.id) }, excludeCredentials: (opts.excludeCredentials || []).map((c) => ({ ...c, id: u2b(c.id) })) };
  const cred = await navigator.credentials.create({ publicKey: pk });
  return { id: b2u(cred.rawId), clientDataJSON: b2u(cred.response.clientDataJSON), attestationObject: b2u(cred.response.attestationObject) };
}
export async function getAssertion(opts) {
  const pk = { challenge: u2b(opts.challenge), rpId: opts.rpId, timeout: opts.timeout, userVerification: opts.userVerification, allowCredentials: opts.allowCredentials.map((c) => ({ ...c, id: u2b(c.id) })) };
  const a = await navigator.credentials.get({ publicKey: pk });
  return { id: b2u(a.rawId), clientDataJSON: b2u(a.response.clientDataJSON), authenticatorData: b2u(a.response.authenticatorData), signature: b2u(a.response.signature) };
}
