// Generated package copies are produced by the Analytics and Vault build scripts.
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

// DSH's public runtime anchor supplies the booted package and its Desktop
// authentication provider. Profile packages cannot substitute that provider.
const hostManifest = (() => {
  try { return import.meta.resolve('@deepseek-ai/dsh/package.json'); }
  catch (error) { if (error.code !== 'ERR_MODULE_NOT_FOUND') throw error; }
})();
const hostRequire = hostManifest && createRequire(hostManifest);
export const hasAuthenticationService = hostRequire?.('./package.json').version === '0.2.3-alpha.2';
let desktopAuth;
if (hasAuthenticationService) {
  let providerPath;
  try { providerPath = hostRequire.resolve('@deepseek-ai/dsh-host-authentication-desktop'); }
  catch (error) { if (error.code !== 'MODULE_NOT_FOUND') throw error; }
  if (providerPath) desktopAuth = await import(pathToFileURL(providerPath).href);
}

export function isPrivateUiPeer(connection, peer) {
  if (!peer) return false;
  if (!hasAuthenticationService) return peer === connection.browserPeer;
  const issuer = peer.ctx?.fiber?.parent?.fiber;
  return peer.principal?.kind === 'owner' && issuer?.parent?.fiber?.uid === 0 &&
    typeof desktopAuth?.apply === 'function' && issuer.runtime?.callback === desktopAuth.apply;
}
