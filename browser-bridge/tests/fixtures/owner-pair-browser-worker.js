// Review-only wiring. The installed extension and worker never load this module.
function isolatedOwnerPair(chrome, relayFetch, getRelayConfig, fixture, sha256, newProof, clock) {
  const origin = "https://fixture.invalid";
  const pairKey = "isolatedOwnerPair";
  const state = async () => {
    const data = (await chrome.storage.session.get(pairKey))[pairKey] || {};
    const permission = await chrome.permissions.contains({ origins: [origin + "/*"] });
    const preview = permission ? data.preview : null;
    const receipt = permission ? data.receipt : null;
    const expiresAt = receipt?.expiresAt ?? preview?.expiresAt ?? null;
    const expired = expiresAt !== null && clock() >= expiresAt;
    return {
      status: !permission ? "SITE_PERMISSION_REQUIRED" : expired ? "EXPIRED" :
        receipt ? "PAIRED_READ_ONLY" : preview ? "AWAITING_CONFIRMATION" : "ENABLED_UNPAIRED",
      scope: receipt || preview ? (receipt ? data.approvedScope : preview.scope) : null,
      requestId: receipt?.requestId ?? preview?.requestId ?? null,
      expiresAt
    };
  };
  const post = async (path, body, proof) => {
    const result = await relayFetch(fixture, path, {
      method: "POST", headers: { "X-Bridge-Instance": proof }, body
    });
    if (!result.response.ok || !result.json?.ok) throw new Error("PAIR_RELAY_REFUSED");
    return result.json;
  };
  async function dispatch(action, requestId) {
    const current = await state();
    if (action === "status") return current;
    if (current.status === "SITE_PERMISSION_REQUIRED") return current;
    const config = await getRelayConfig();
    if (config.enabled || config.writeEnabled) throw new Error("ISOLATION_REQUIRED");
    const data = (await chrome.storage.session.get(pairKey))[pairKey] || {};
    if (action === "preview") {
      if (!/^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}$/.test(fixture.baseUrl)
          || !/^[0-9a-f]{64}$/.test(fixture.buildId)) throw new Error("ISOLATION_REQUIRED");
      const proof = data.proof || newProof();
      const pair = { buildId: fixture.buildId, executorId: config.executorId, instanceSha256: await sha256(proof) };
      const preview = await post("/fixture/owner-pair/preview", { pair }, proof);
      if (preview.scope?.onesOrigin !== origin || !/^[0-9a-f]{64}$/.test(preview.requestId)
          || !Number.isSafeInteger(preview.expiresAt)
          || preview.expiresAt <= clock() || preview.expiresAt - clock() > 1800) {
        throw new Error("PAIR_PREVIEW_INVALID");
      }
      await chrome.storage.session.set({ [pairKey]: { proof, pair, preview } });
      return state();
    }
    if (action !== "confirm" || current.status !== "AWAITING_CONFIRMATION"
        || !requestId || requestId !== data.preview.requestId || clock() >= data.preview.expiresAt
        || data.pair.executorId !== config.executorId) throw new Error("PAIR_CONFIRMATION_REQUIRED");
    const { proof, pair, preview } = data;
    const signed = await post("/fixture/owner-pair/confirm", { requestId, pair }, proof);
    const binding = { ...preview.scope, buildId: pair.buildId, executorId: pair.executorId };
    const receipt = await post("/v1/extension/heartbeat", { envelope: signed.envelope, binding }, proof);
    const canonicalBinding = JSON.stringify(Object.fromEntries(Object.entries(binding).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0)));
    if (receipt.status !== "PAIRED_HEARTBEAT_VERIFIED" || receipt.requestId !== requestId
        || receipt.scopeSha256 !== await sha256(canonicalBinding)
        || receipt.expiresAt !== preview.expiresAt || clock() >= receipt.expiresAt
        || !Array.isArray(receipt.allowedJobTypes) || receipt.allowedJobTypes.length) {
      throw new Error("PAIR_RECEIPT_INVALID");
    }
    await chrome.storage.session.set({ [pairKey]: { proof, receipt, approvedScope: preview.scope } });
    return state();
  }
  return dispatch;
}

const pairHex = (bytes) => Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
const pairDigest = async (value) =>
  pairHex(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value))));
const runOwnerPair = isolatedOwnerPair(
  chrome, relayFetch, getRelayConfig, ownerPairFixtureConfig,
  pairDigest, () => pairHex(crypto.getRandomValues(new Uint8Array(32))), () => Math.floor(Date.now() / 1000)
);
let ownerPairBusy = false;
chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (message?.type !== "FIXTURE_OWNER_PAIR" || sender.id !== chrome.runtime.id
      || sender.url !== chrome.runtime.getURL("popup.html")) return false;
  if (ownerPairBusy) {
    respond({ error: "PAIR_BUSY" });
    return false;
  }
  ownerPairBusy = true;
  runOwnerPair(message.action, message.requestId).then(
    respond, (error) => respond({ error: error.message })
  ).finally(() => { ownerPairBusy = false; });
  return true;
});
