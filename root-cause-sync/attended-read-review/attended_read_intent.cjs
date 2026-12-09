'use strict';

const protocol = 'ones.attended-read-intent/v1';
const idPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

const accountDigestPattern = /^[a-f0-9]{64}$/;

async function prepareAttendedReadIntent(config, targets, relay) {
  if (!accountDigestPattern.test(config.expectedAccountSha256 || ''))
    throw Error('ATTENDED_APPROVED_ACCOUNT_REQUIRED');
  const relayUrl = new URL(config.relayOrigin);
  if (relayUrl.protocol !== 'http:' || relayUrl.hostname !== '127.0.0.1' ||
      relayUrl.origin !== config.relayOrigin || !relayUrl.port)
    throw Error('ATTENDED_BRIDGE_FINAL_BINDING_REQUIRED');
  const health = await relay('health');
  if (health.bind !== relayUrl.host || health.previewOnly !== true ||
      health.writeEnabled !== false || health.attendedReadIntent !== protocol ||
      health.sessionBindingReady !== true || health.liveReviewAccountBound !== true)
    throw Error('ATTENDED_BRIDGE_FINAL_BINDING_REQUIRED');
  if (!Array.isArray(targets) || targets.length !== 2 || new Set(targets.map(t => t.id)).size !== 2)
    throw Error('ATTENDED_INTENT_SCOPE_CHANGED');
  const selected = targets.map(({id, externalKey, rowSha256}) => ({id, externalKey, rowSha256}));
  const result = await relay('prepare-intent', {action:'ONES_READ_ROOT_CAUSE',origin:config.origin,targets:selected,
    expectedAccountSha256:config.expectedAccountSha256});
  if (result.status !== 'WAITING_FOR_BROWSER' || !idPattern.test(result.intentId) ||
      ['deadline','grant','challenge'].some(field => field in result))
    throw Error('ATTENDED_INTENT_SCOPE_CHANGED');
  return {intentId:result.intentId, status:result.status};
}

async function readAttendedIntentStatus(intentId, relay) {
  if (!idPattern.test(intentId)) throw Error('ATTENDED_INTENT_SCOPE_CHANGED');
  return relay('intent-progress',{intentId});
}

async function readAttendedIntentPreview(intentId, targets, relay, expectedAccountSha256) {
  if (!accountDigestPattern.test(expectedAccountSha256 || ''))
    throw Error('ATTENDED_APPROVED_ACCOUNT_REQUIRED');
  if (!Array.isArray(targets) || targets.length !== 2 || new Set(targets.map(t => t.id)).size !== 2)
    throw Error('ATTENDED_INTENT_SCOPE_CHANGED');
  const progress = await readAttendedIntentStatus(intentId, relay);
  const {reviewedDocuments} = progress;
  if (progress.intentId !== intentId || !Array.isArray(reviewedDocuments))
    throw Error('ATTENDED_DOCUMENT_RECEIPT_UNAVAILABLE');
  if (progress.status !== 'COMPLETE') {
    if (reviewedDocuments.length) throw Error('ATTENDED_BINDING_CHANGED');
    return {state:progress.status, rows:[], submitted:0};
  }
  if (progress.accountSha256 !== expectedAccountSha256)
    throw Error('ATTENDED_CURRENT_ACCOUNT_UNVERIFIED');
  if (reviewedDocuments.length !== targets.length)
    throw Error('ATTENDED_DOCUMENT_RECEIPT_UNAVAILABLE');
  const rows = reviewedDocuments.map((document,i) => {
    const {id,externalKey,rowSha256} = targets[i];
    if (!document || document.id !== id || document.externalKey !== externalKey ||
        document.rowSha256 !== rowSha256 || document.rawState !== 'DISPLAYED_BLANK' ||
        typeof document.documentId !== 'string' || !document.documentId || document.documentId.length > 128)
      throw Error('ATTENDED_BINDING_CHANGED');
    return {id,rawState:'DISPLAYED_BLANK'};
  });
  if (new Set(reviewedDocuments.map(document => document.documentId)).size !== rows.length)
    throw Error('ATTENDED_BINDING_CHANGED');
  return {state:'ATTENDED_PREVIEW_READY',rows,submitted:0};
}

async function runReadIntentPreview(config, rows, emit, relay) {
  const {intentId} = await prepareAttendedReadIntent(config,rows,relay);
  emit({state:'ATTENDED_INTENT_WAITING',batchId:intentId,tickets:rows.map(row=>row.id)});
  const {setTimeout:wait}=require('node:timers/promises');
  for (;;) {
    const result = await readAttendedIntentPreview(intentId,rows,relay,config.expectedAccountSha256);
    if (result.state === 'ATTENDED_PREVIEW_READY') {
      emit({...result,batchId:intentId,rows:rows.map(({id,locator,note})=>({id,locator,note}))});
      return;
    }
    if (result.state === 'REVOKED') throw Error('ATTENDED_INTENT_EXPIRED_OR_USED');
    if (!['WAITING_FOR_BROWSER','WAITING_FOR_CONFIRMATION','VERIFYING','ISSUED','READING'].includes(result.state))
      throw Error('ATTENDED_INTENT_NOT_READY');
    await wait(450);
  }
}

module.exports = {prepareAttendedReadIntent, readAttendedIntentStatus, readAttendedIntentPreview, runReadIntentPreview};
