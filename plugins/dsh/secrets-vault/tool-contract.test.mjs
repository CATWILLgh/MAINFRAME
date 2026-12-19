import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import path from 'node:path';
import {readFile} from 'node:fs/promises';
import {hasAuthenticationService, isPrivateUiPeer} from './private-ui.js';
import {ownedEffects} from './test-effects.mjs';

// Pure Host fixture; no clipboard, network, process or credential store access.
async function fixture({httpOperation=async()=>({status:200}),sshOperation=async()=>({exitCode:0})}={}) {
 const source=(await readFile(new URL('./index.js',import.meta.url),'utf8')).split('export const inject')[1];
 const owner=ownedEffects(),peer={},calls=[],notifications=[];let tool,route,prompt;
 const rows=Array.from({length:105},(_,i)=>({id:String(i),metadata:{name:`Synthetic ${i}`,kind:'token',allowAgentUse:true,url:'https://synthetic.invalid/',tags:['fixture']},revision:1,updated:String(i),created:String(i)}));
 Object.assign(rows[104].metadata,{kind:'ssh-key',host:'synthetic.invalid',username:'fixture'});
 const store={status:async()=>({exists:true,unlocked:true}),list:async()=>{calls.push('list');return rows;},listPage:async options=>{calls.push(['page',options]);return {records:rows.slice(options.offset||0,(options.offset||0)+(options.limit||100)),total:105,nextOffset:(options.offset||0)+(options.limit||100)<105?(options.offset||0)+(options.limit||100):null};},getMetadata:async id=>{calls.push('metadata');return rows.find(r=>r.id===id);},internalGet:async()=>{calls.push('secret');return {token:'SYNTHETIC-SECRET'};},save:async()=>({id:'saved'}),updateMetadata:async()=>({id:'updated'}),dispose:async()=>{}};
 const ctx={...owner,connection:{browserPeer:peer,admit:()=>({peer}),fetch:{register:value=>{route=value;return()=>{};}}},tools:{register:value=>{tool=value;return()=>{};}},systemPrompt:{section:value=>{prompt=value.text;return()=>{};}},agents:{get:id=>({inject:message=>notifications.push({id,message})})}};
 vm.runInNewContext('const inject'+source.replace(/export /g,'')+';apply(ctx,{profileDirectory:"/synthetic-unused"});',{ctx,hasAuthenticationService,isPrivateUiPeer,path,process:{env:{}},Response,URL,Buffer,VaultStore:class{constructor(){return store;}},RecoveryStore:class{status(){return {}; }},httpOperation,sshOperation,importClipboard:async()=>({id:'saved'})});
 const ui=async args=>(await route.fetch(new Request('http://synthetic.invalid/api/secrets-vault/ui',{method:'POST',headers:{'x-secrets-vault-ui':'1','content-type':'application/json'},body:JSON.stringify(args)}))).json();
 return {tool,calls,ui,notifications,prompt,store,agents:ctx.agents,dispose:owner.dispose};
}
test('Vault access requires task authority for remote effects',async t=>{
 const f=await fixture();t.after(f.dispose);
 assert.match(f.prompt,/task authority/i);
 assert.match(f.prompt,/profile/i);
 assert.match(f.tool.description,/remote effects/i);
});
test('ownership and recovery messages require permission before Host changes',async t=>{
 const f=await fixture();t.after(f.dispose);
 for(const code of ['VAULT_BUSY','VAULT_OWNERSHIP_LOST','VAULT_UNCERTAIN_COMMIT','VAULT_DISPOSED','VAULT_EXTERNAL_CHANGE']){
  f.store.status=async()=>{throw Object.assign(new Error('synthetic-private'),{code});};
  const {error}=await f.tool.execute({action:'status'},{});
  assert.equal(error.code,code);
  assert.match(error.message,/permission|authorized/i);
  assert.doesNotMatch(error.message,/synthetic-private/);
  if(code==='VAULT_BUSY'||code==='VAULT_OWNERSHIP_LOST')assert.match(error.message,/verify.*owner/i);
 }
});
test('remote failures preserve HTTP evidence and distinguish uncertain writes from vault errors',async t=>{
 let attempts=0;
 const f=await fixture({httpOperation:async(_row,_secret,_args,_signal,dispatch)=>{
  dispatch();
  if (++attempts===1) return {status:503,body:'Unavailable'};
  if (attempts===3) return {status:202,bodyUnavailable:true};
  throw Object.assign(new Error('synthetic-sensitive-detail'),{code:'EIO'});
 }});
 t.after(f.dispose);
 const args={action:'http',method:'POST',id:'0',url:'https://synthetic.invalid/'};
 const response=await f.tool.execute(args,{});
 assert.equal(response.status,503);
 assert.equal(response.body,'Unavailable');
 const uncertain=await f.tool.execute(args,{});
 assert.equal(uncertain.ok,false);
 assert.equal(uncertain.error.code,'VAULT_REMOTE_UNCONFIRMED');
 assert.doesNotMatch(JSON.stringify(uncertain),/synthetic-sensitive-detail|SYNTHETIC-SECRET/);
 const partial=await f.tool.execute(args,{});
 assert.equal(partial.status,202);
 assert.equal(partial.ok,false);
 assert.equal(partial.error.code,'VAULT_REMOTE_UNCONFIRMED');
 assert.equal(attempts,3);
});
test('SSH distinguishes local failure, interrupted execution and a returned exit status',async t=>{
 let step=0;
 const f=await fixture({sshOperation:async(_row,_secret,_args,_signal,dispatch)=>{
  if(++step===1)throw new Error('synthetic-sensitive-detail');
  dispatch();
  if(step===2)return {exitCode:null,truncated:true,output:'synthetic-sensitive-detail'};
  if(step===3)return {exitCode:255,truncated:false,output:'synthetic-sensitive-detail'};
  return {exitCode:1,truncated:false,output:'failed'};
 }});
 t.after(f.dispose);
 const args={action:'ssh',id:'104',command:'synthetic'};
 const local=await f.tool.execute(args,{});
 assert.equal(local.ok,false);
 assert.equal(local.error.code,'VAULT_REMOTE_NOT_STARTED');
 const interrupted=await f.tool.execute(args,{});
 assert.equal(interrupted.ok,false);
 assert.equal(interrupted.error.code,'VAULT_REMOTE_UNCONFIRMED');
 assert.equal(interrupted.exitCode,null);
 assert.equal(interrupted.truncated,true);
 assert.doesNotMatch(JSON.stringify([local,interrupted]),/synthetic-sensitive-detail|SYNTHETIC-SECRET/);
 const transport=await f.tool.execute(args,{});
 assert.equal(transport.exitCode,255);
 assert.equal(transport.error.code,'VAULT_REMOTE_UNCONFIRMED');
 assert.doesNotMatch(JSON.stringify(transport),/synthetic-sensitive-detail/);
 const returned=await f.tool.execute(args,{});
 assert.equal(returned.exitCode,1);
 assert.equal(returned.output,'failed');
});
test('discovery delegates bounded paging and metadata lookups avoid full catalog clones',async()=>{
 const f=await fixture();
 const page=await f.tool.execute({action:'list',offset:100,limit:5,query:'Synthetic'},{});
 assert.equal(page.records.length,5);assert.equal(page.records[0].id,'100');assert.equal(page.nextOffset,null);assert.equal(page.total,105);
 assert.equal(JSON.stringify(page).includes('SYNTHETIC-SECRET'),false);
 await f.tool.execute({action:'http',id:'0',url:'https://synthetic.invalid/'},{});
 assert.equal(f.calls.includes('list'),false);assert.ok(f.calls.includes('metadata'));await f.dispose();
});
test('save notifies the preparing agent with ID, access status and lookup only',async t=>{
 const f=await fixture();t.after(f.dispose);
 await f.tool.execute({action:'prepare',name:'Prepared',kind:'password'},{agent:{id:'trusted-session'}});
 const state=await f.ui({op:'status'});assert.equal(state.pendingRequest.sessionId,'trusted-session');
 for(const allowAgentUse of [false,true]){
  const record={...state.pendingDraft,allowAgentUse,url:'https://synthetic.invalid/',description:'untrusted'.repeat(900),tags:['private-tag'],secret:{password:'synthetic-private'}};
  const saved=await f.ui({op:'save',sessionId:state.pendingRequest.sessionId,record});
  assert.equal(saved.ok,true);
  const {id,message}=f.notifications.at(-1);
  assert.equal(id,'trusted-session');
  const notice=message.content[0].text;
  assert.ok(notice.length<256);
  assert.ok(notice.includes(JSON.stringify(saved.id)));
  assert.match(notice,allowAgentUse?/enabled/:/disabled/);
  assert.match(notice,/list.*query/);
  assert.doesNotMatch(JSON.stringify(message),/synthetic-private|untrusted|private-tag|synthetic.invalid|Prepared/);
 }
 await f.tool.execute({action:'prepare'},{});assert.equal((await f.ui({op:'status'})).pendingRequest.sessionId,undefined);
});
test('a failed optional notice cannot turn a completed save into a failed write',async t=>{
 const f=await fixture();t.after(f.dispose);
 const fail=()=>{throw new Error('recipient unavailable');};
 let saves=0;
 f.store.save=async()=>({id:String(++saves)});
 for(const lookup of [fail,()=>({inject:fail}),()=>({inject:async()=>fail()})]){
  f.agents.get=lookup;
  const record={kind:'token',name:'synthetic',secret:{token:'fixture'}};
  const reply=await f.ui({op:'save',sessionId:'recipient',record});
  assert.equal(reply.ok,true);
  assert.equal(reply.id,String(saves));
 }
 assert.equal(saves,3);
});
test('shared Host queue blocks metadata behind remote use and releases it after caller abort',async()=>{
 let started,release;const entered=new Promise(resolve=>{started=resolve;});
 const f=await fixture({httpOperation:async(_row,_secret,_args,signal)=>{started();await new Promise((resolve,reject)=>{release=resolve;signal.addEventListener('abort',()=>reject(signal.reason),{once:true});});return {status:200};}});
 const controller=new AbortController();const remote=f.tool.execute({action:'http',id:'0',url:'https://synthetic.invalid/'},{signal:controller.signal});
 await entered;let finished=false;const list=f.tool.execute({action:'list'},{}).then(value=>{finished=true;return value;});
 await new Promise(resolve=>setImmediate(resolve));assert.equal(finished,false);assert.equal(f.calls.some(x=>Array.isArray(x)&&x[0]==='page'),false);
 controller.abort();await assert.rejects(remote,{name:'AbortError'});assert.equal((await list).records.length,100);release();await f.dispose();
});
test('closed eight-action contract rejects malformed and action-inapplicable fields before effects',async()=>{
 const f=await fixture();assert.equal(f.tool.parameters.additionalProperties,false);assert.equal(f.tool.parameters.properties.action.enum.length,8);
 for(const args of [
  null,[],{}, {action:'toString'},
  {action:'http'},{action:'http',id:'0',url:'http://synthetic.invalid'},
  {action:'http',id:'0',url:'https://elsewhere.invalid'},
  {action:'http',id:'0',url:'https://synthetic.invalid',body:'x'.repeat(65537)},
  {action:'http',id:'0',url:'https://synthetic.invalid',body:'{}'},
  {action:'http',id:'0',url:'https://synthetic.invalid',method:'GET',body:''},
  {action:'http',id:'0',url:'https://synthetic.invalid',method:'HEAD',body:'{}'},
  {action:'http',id:'0',url:'https://synthetic.invalid',method:'POST',body:'{invalid syntax'},
  {action:'list',query:'a\0b'},
  {action:'ssh',id:'0'},{action:'ssh',id:'0',command:'x'.repeat(16385)},
  {action:'update_metadata',id:'0',url:'https://unapproved.invalid'},
  {action:'prepare',port:0},{action:'prepare',port:65536},{action:'prepare',port:1.5},
  {action:'prepare',sessionId:'forged-session'},{action:'status',id:'0'},
  {action:'list',offset:-1},{action:'list',limit:101},{action:'list',limit:0},{action:'list',offset:1.5},{action:'list',query:'x'.repeat(257)},
 ]) {
  f.calls.length=0;const result=await f.tool.execute(args,{});
  assert.equal(result.ok,false,JSON.stringify(args));assert.match(result.error.code,/^VAULT_(INVALID_ARGUMENTS|SCOPE_DENIED)$/);
  assert.equal(f.calls.includes('secret'),false);
 }
 const missing=await f.tool.execute({action:'http',id:'absent',url:'https://synthetic.invalid/'},{});assert.equal(missing.error.code,'VAULT_NOT_FOUND');
 await f.dispose();
});
