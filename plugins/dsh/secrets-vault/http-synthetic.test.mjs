import test from 'node:test';
import assert from 'node:assert/strict';
import {httpOperation} from './operations.js';
// Replace fetch: never network, subprocesses, real credentials or Vault state.
const metadata={kind:'token',allowAgentUse:true,url:'https://synthetic.invalid/'};
const secret={token:'SYNTHETIC-TOKEN'};
test('dispatch starts after local request validation and before a transport failure',async t=>{
 const events=[];
 const dispatch=()=>events.push('dispatch');
 t.mock.method(globalThis,'fetch',async request=>{
  events.push(request.method);
  throw new Error('transport failed');
 });
 const invoke=method=>httpOperation(metadata,secret,{method,url:metadata.url,body:'{}'},undefined,dispatch);
 await assert.rejects(invoke('GET'),TypeError);
 assert.deepEqual(events,[]);
 await assert.rejects(invoke('POST'),/transport failed/);
 assert.deepEqual(events,['dispatch','POST']);
});
test('HTTP combines caller abort and fixed deadline, uses manual redirects and caps response body',async t=>{
 let options,cancelled=false;
 t.mock.method(globalThis,'fetch',async init=>{options=init;return {status:200,body:new ReadableStream({start(controller){controller.enqueue(Buffer.alloc(40000,97));controller.enqueue(Buffer.alloc(40000,98));},cancel(){cancelled=true;}})};});
 let deadline;
 t.mock.method(AbortSignal,'timeout',ms=>{deadline=ms;return new AbortController().signal;});
 const controller=new AbortController();
 const result=await httpOperation(metadata,secret,{url:metadata.url},controller.signal);
 assert.equal(deadline,30000);assert.equal(options.redirect,'manual');assert.equal(result.truncated,true);assert.ok(Buffer.byteLength(result.body)<=65536);assert.equal(cancelled,true);
 controller.abort();assert.equal(options.signal.aborted,true);assert.equal(result.headers,undefined);
});
test('redaction expansion stays within the returned byte limit',async t=>{
 t.mock.method(globalThis,'fetch',async()=>new Response('界'+'x'.repeat(65530)));
 const result=await httpOperation(metadata,{token:'x'},{url:metadata.url});
 assert.equal(result.truncated,true);
 assert.ok(Buffer.byteLength(result.body)<=65536);
 assert.ok(result.body.startsWith('界[REDACTED]'));
 assert.doesNotMatch(result.body,/x|�/);
});
test('raw truncation does not expose a credential split across chunks',async t=>{
 t.mock.method(globalThis,'fetch',async()=>new Response(new ReadableStream({
  start(stream) {
   stream.enqueue(Buffer.from('a'.repeat(65530)+secret.token.slice(0,6)));
   stream.enqueue(Buffer.from(secret.token.slice(6)));
   stream.close();
  }
 })));
 const result=await httpOperation(metadata,secret,{url:metadata.url});
 assert.equal(result.truncated,true);
 assert.match(result.body,/^a+$/);
});
test('a stream error keeps the status but discards partial data',async t=>{
 t.mock.method(globalThis,'fetch',async()=>new Response(new ReadableStream({
  start(stream){stream.error(new Error('synthetic-sensitive-detail'));}
 }),{status:202}));
 assert.deepEqual(await httpOperation(metadata,secret,{url:metadata.url}),{status:202,bodyUnavailable:true});
});
test('HTTP response streaming propagates abort instead of continuing to collect',async t=>{
 const controller=new AbortController();let pending;
 t.mock.method(globalThis,'fetch',async init=>({status:200,body:new ReadableStream({start(stream){init.signal.addEventListener('abort',()=>stream.error(init.signal.reason),{once:true});pending=true;}})}));
 const result=httpOperation(metadata,secret,{url:metadata.url},controller.signal);
 await Promise.resolve();assert.equal(pending,true);controller.abort();await assert.rejects(result,{name:'AbortError'});
});
