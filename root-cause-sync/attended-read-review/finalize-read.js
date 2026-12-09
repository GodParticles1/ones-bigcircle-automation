'use strict';

const INTENT_PROTOCOL = 'ones.attended-read-intent/v1';
const intentDigestPattern = /^[a-f0-9]{64}$/;
const intentUuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

function checkReadBinding(scope, view) {
  if (!view || !intentDigestPattern.test(view.account || '') || !intentDigestPattern.test(view.session || '') ||
      !Number.isInteger(view.windowId) || view.windowId < 0 || view.origin !== scope.origin ||
      !Array.isArray(view.documents) || view.documents.length !== 2 || scope.targets.length !== 2)
    throw Error('ATTENDED_TRUSTED_SESSION_REQUIRED');
  if (!intentDigestPattern.test(scope.expectedAccountSha256 || '') ||
      view.account !== scope.expectedAccountSha256)
    throw Error('ATTENDED_CURRENT_ACCOUNT_UNVERIFIED');
  const documents = view.documents.map((row,i) => {
    const expected = scope.targets[i];
    if (!row || row.id !== expected.id || row.externalKey !== expected.externalKey ||
        row.rowSha256 !== expected.rowSha256 || row.assignee !== view.account || row.windowId !== view.windowId ||
        !Number.isInteger(row.tabId) || row.tabId < 0 || row.frameId !== 0 || !row.documentId)
      throw Error('ATTENDED_BINDING_CHANGED');
    return {id:row.id, externalKey:row.externalKey, rowSha256:row.rowSha256,
      assignee:row.assignee, tabId:row.tabId, documentId:row.documentId, windowId:row.windowId, frameId:0};
  });
  if (new Set(documents.map(row => row.id)).size !== 2 ||
      new Set(documents.map(row => row.tabId)).size !== 2 ||
      new Set(documents.map(row => row.documentId)).size !== 2)
    throw Error('ATTENDED_BINDING_CHANGED');
  return {origin:view.origin,account:view.account,session:view.session,windowId:view.windowId,documents};
}

function createReadIntentRegistration({extensionId,popupUrl,call,readTrustedBinding}) {
  return async (message,sender) => {
    if (message?.type !== 'register-attended-read-intent' ||
        Object.keys(message).sort().join(',') !== 'intentId,scope,type' ||
        sender.id !== extensionId || sender.url !== popupUrl ||
        !intentUuid.test(message.intentId || '') ||
        message.scope?.action !== 'ONES_READ_ROOT_CAUSE' ||
        !Array.isArray(message.scope.targets) || message.scope.targets.length !== 2)
      throw Error('ATTENDED_FINAL_ACTION_REQUIRED');
    if (typeof readTrustedBinding !== 'function')
      throw Error('ATTENDED_TRUSTED_SESSION_REQUIRED');
    const evidence = await readTrustedBinding(message.scope);
    const binding = checkReadBinding(message.scope,evidence);
    const result = await call('register-intent',{intentId:message.intentId,binding});
    if (result.status !== 'WAITING_FOR_CONFIRMATION')
      throw Error('ATTENDED_INTENT_NOT_READY');
    return {status:result.status};
  };
}

function createFinalReadReceiver({extensionId,popupUrl,call,readTrustedBinding,watchRevocation,performRead}) {
  let busy = false;
  return async (message,sender) => {
    if (message?.type !== 'confirm-attended-read-intent' ||
        Object.keys(message).sort().join(',') !== 'intentId,type' ||
        sender.id !== extensionId || sender.url !== popupUrl || busy ||
        !intentUuid.test(message.intentId || '')) throw Error('ATTENDED_FINAL_ACTION_REQUIRED');
    if (typeof readTrustedBinding !== 'function')
      throw Error('ATTENDED_TRUSTED_SESSION_REQUIRED');
    busy = true;
    const intentId = message.intentId;
    let live = true, release, challenge;
    const requireLive = () => {if(!live) throw Error('ATTENDED_SESSION_REVOKED');};
    try {
      const intent = await call('get-intent',{intentId});
      if (intent.protocol !== INTENT_PROTOCOL || intent.status !== 'WAITING_FOR_CONFIRMATION' ||
          intent.intentId !== intentId || intent.scope.action !== 'ONES_READ_ROOT_CAUSE')
        throw Error('ATTENDED_INTENT_NOT_READY');
      const original = checkReadBinding(intent.scope,intent.binding);
      release = watchRevocation(original,()=>{live=false;});
      challenge = (await call('start-final',{intentId})).challenge;
      if (!intentDigestPattern.test(challenge || '')) throw Error('ATTENDED_FINAL_CHALLENGE_REQUIRED');
      requireLive();
      const binding = checkReadBinding(intent.scope,await readTrustedBinding(original));
      requireLive();
      if (JSON.stringify(binding)!==JSON.stringify(original)) throw Error('ATTENDED_BINDING_CHANGED');
      const auth = await call('confirm-final',{intentId,challenge,binding});
      requireLive();
      if (auth.action!=='ONES_READ_ROOT_CAUSE' || !intentDigestPattern.test(auth.grant || '')) throw Error('ATTENDED_READ_GRANT_REQUIRED');
      await call('consume-read',{intentId,grant:auth.grant,binding});
      requireLive();
      const result = await performRead(binding,requireLive);
      requireLive();
      if (!Array.isArray(result) || result.length!==2 || result.some((row,i)=>
          row.id!==binding.documents[i].id || row.documentId!==binding.documents[i].documentId ||
          row.rawState!=='DISPLAYED_BLANK')) throw Error('ATTENDED_BINDING_CHANGED');
      const rows = result.map(({id,documentId,rawState})=>({id,documentId,rawState}));
      await call('complete-read',{intentId,binding,rows});
      return {status:'ATTENDED_PREVIEW_READY',count:rows.length};
    } catch (error) {
      if (challenge) {
        try { await call('revoke-final',{intentId,challenge}); } catch {}
      }
      throw error;
    } finally {
      if (release) release();
      busy = false;
    }
  };
}
if (typeof module !== 'undefined')
  module.exports={checkReadBinding,createReadIntentRegistration,createFinalReadReceiver};
