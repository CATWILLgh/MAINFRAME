import test from 'node:test';
import assert from 'node:assert/strict';
import {runProcess,sshOperation} from './operations.js';

// Only a disposable Node child runs. Never load a key or launch OpenSSH.
test('invalid SSH setup fails before dispatch',async()=>{
 const target={kind:'ssh-key',allowAgentUse:true,host:'host',username:'user'};
 for(const field of ['host','username']){
  for(const value of ['','-bad','with spaces',null]){
   await assert.rejects(sshOperation({...target,[field]:value},{},{command:'id'}),/valid SSH host/);
  }
 }
 let started=false;
 await assert.rejects(sshOperation(target,{},{command:'id'},undefined,()=>{started=true;}),/private key/);
 assert.equal(started,false);
});

test('only a successfully started process signals dispatch',async()=>{
 let starts=0;
 const opts={env:{},onSpawn:()=>starts++};
 await assert.rejects(runProcess('/nonexistent-mainframe-synthetic/process',[],opts));
 assert.equal(starts,0);
 const result=await runProcess(process.execPath,['-e','process.exit(1)'],opts);
 assert.equal(starts,1);
 assert.equal(result.exitCode,1);
});
