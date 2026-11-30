// Called after the dispatcher verifies the entire 4.0.0.10870 bundle.
// All filesystem and process operations in extracted functions use fixture ports.
const assert = require('node:assert/strict');
const nodePath = require('node:path');
const vm = require('node:vm');

module.exports = async function verify400(probe) {
  const context = vm.createContext({ nodePath }, { codeGeneration: { strings: false, wasm: false } });
  const run = code => vm.runInContext(code, context, { timeout: 1000 });
  const value = code => JSON.parse(run(`JSON.stringify(${code})`));
  const asyncValue = async code => JSON.parse(await run(`(async()=>JSON.stringify(await (${code})))()`));

  const fixture = { run, value, asyncValue };
  await verifyLifecycle(probe, fixture);
  await verifyProcessHooks(probe, fixture);
  verifyToolExecution(probe, fixture);
  verifyChildBoundary(probe);
  await require('./zcode_400_discovery.cjs')(probe);
};

async function verifyLifecycle({ region, fn, includes }, { run, value, asyncValue }) {
  run(`
    const r=value=>value, Mr=(_,message)=>new Error(message), qn={};
    const ${region('xc={SessionStart:', ',RD=')};
    const ${region('RMn="Agent",Sxe="Task"', ';r(kP,')};
    const ${region('Hmc=3,CDt=', ',Gmc=')};
    ${fn('hze', 'var RMn,')}
    ${fn('Vxt', 'var cMn=')}
    ${fn('iNo', 'function dMn(')}
    ${fn('Kai', 'function Zai(')}
    ${fn('DP', 'function TPt(')}
    ${fn('Xmc', 'function nci(')}
    async ${fn('zai', 'async function $ai(')}
  `);
  const events = ['SessionStart', 'UserPromptSubmit', 'PreToolUse', 'PermissionRequest',
    'PostToolUse', 'PostToolUseFailure', 'Stop'];
  assert.deepEqual(value('Object.keys(xc)'), events);
  assert.deepEqual(value('Object.values(xc)'), events);
  for (const [name, matcher, expected] of [
    ['Edit', 'Write|Edit', true], ['MultiEdit', 'Write|Edit', false], ['edit', 'Write|Edit', false],
    ['fork', 'startup|resume|fork', true], ['compact', 'startup|resume|fork', false],
  ]) {
    assert.equal(value(`rNo(${JSON.stringify(name)},${JSON.stringify(matcher)})`), expected);
  }
  assert.equal(value('iNo({matchValues:hze("ApplyPatch")},"Write|Edit")'), true);
  assert.deepEqual(value('hze("Agent")'), ['Agent', 'Task']);
  assert.throws(() => run('Vxt("PostToolUse",{hookSpecificOutput:{hookEventName:"PostToolUseFailure"}})'), /wrong event name/);
  const denied = value(`Vxt('PreToolUse',{hookSpecificOutput:{hookEventName:'PreToolUse',
    permissionDecision:'deny',permissionDecisionReason:'bounded'}})`);
  assert.equal(denied.permissionBehavior, 'deny');
  assert.equal(denied.hookPermissionDecisionReason, 'bounded');
  for (const hookEventName of ['PostToolUse', 'PostToolUseFailure']) {
    const output = { hookSpecificOutput: { hookEventName, additionalContext: 'fixture advice' } };
    assert.deepEqual(value(`Vxt("${hookEventName}",${JSON.stringify(output)})`), { additionalContexts: ['fixture advice'] });
  }
  for (const [output, count, expected] of [
    [{additionalContext:'advice'}, 0, false], [{continue:false,systemMessage:'advice'}, 0, false],
    [{continue:true}, 0, false], [{continue:true,additionalContext:'advice'}, 2, true],
    [{decision:'block',reason:'unresolved'}, 2, true], [{decision:'block',reason:'unresolved'}, 3, false],
  ]) {
    assert.equal(value(`Kai(Vxt("Stop",${JSON.stringify(output)}),${count})`), expected);
  }
  includes(region('let o=await this.runStopHooks(e.modelResponse', 'return e.activeTurn&&'), [
    'if(this.shouldContinueAfterStopHooks(o,e.stopHookContinuationCount))',
    'e.stopHookContinuationCount+=1;let i=kCe(xc.Stop,o.additionalContexts)',
    'await r1(this,e.turnRequestState,i?[i]:[],e.turnTraceContext)',
  ]);

  assert.equal(value('Xmc([{info:{role:"user",source:"fork"}}])'), 'fork');
  assert.equal(value('Xmc([{info:{role:"user",source:"fork"}},{info:{role:"user"}}])'), 'resume');
  const calls = await asyncValue(`(async()=>{
    const calls=[], runtime={config:{},workingDirectory:"/fixture/project",getMode:()=>"build",
      getSessionModelSelection:()=>null, workspaceHookAdmission:{activate:source=>calls.push(["admit",source])},
      hookRunner:{run:(input,options)=>calls.push([input.hookEventName,input.source,input.cwd,options.matchValue])}};
    for(const source of ["fork","resume","compact","compact"]) await zai.call(runtime,source,{});
    return calls;
  })()`);
  assert.deepEqual(calls, [
    ['admit', 'fork'], ['SessionStart', 'fork', '/fixture/project', 'fork'],
    ['admit', 'compact'], ['SessionStart', 'compact', '/fixture/project', 'compact'],
    ['admit', 'compact'], ['SessionStart', 'compact', '/fixture/project', 'compact'],
  ]);
  includes(fn('rci', 'function Qmc('), ['await this.runSessionStartHooks(Xmc(k),t,e?.abortSignal)', 'ADt(this,ge.additionalContexts)']);
  includes(fn('Vai', 'function Hai('), ['runSessionStartHooks("compact",n,o,i)', 'c=kCe(xc.SessionStart,a.additionalContexts)', '{entry:c,hasContext:!0}']);
  includes(fn('Lgc', 'function Fgc('), ['At=await Vai(this,b,t,o.abortSignal,u)', '...At.entry?[At.entry]:[]']);
}

async function verifyProcessHooks({ fn }, { run, value, asyncValue }) {
  // Register through the native process-hook factory. Capture its execution request in memory.
  run(`
    const yxe=class {constructor(options){this.hooks=options.hooks;}};
    const transcriptOperations=[];
    const gxe={
      mkdtemp:async()=>"/fixture/transcript",
      writeFile:async(path,content)=>transcriptOperations.push(["write",path,content]),
      rm:async path=>transcriptOperations.push(["remove",path])
    };
    const nMn=nodePath,eNo={tmpdir:()=>"/fixture"};
    ${fn('j3e', 'function Dvt(')}
    async ${fn('rMn', 'var gxe,')}
    ${fn('dNo', 'var pja,')}
    ${fn('Kxt', 'var mNo=')}
    ${fn('Lp', 'function v5r(')}
    ${fn('LNo', 'var E6=')}
    async ${fn('vIt', 'function rjo(')}
    const tool={name:"Edit",id:"fixture-call"},input={file_path:"example.ts"};
    const runtime={sessionId:"fixture-session",getWorkingDirectory:()=>"/fixture/project/sub",getMode:()=>"build"};
    const active={type:"process",command:"/fixture/bridge",args:["arg with space"],timeoutMs:1250};
    const config={enabled:true,timeoutMs:5000,maxOutputBytes:2048,events:{PreToolUse:[
      {matcher:"Write|Edit",hooks:[{...active,command:"/fixture/disabled",enabled:false},active]}]}};
  `);
  assert.equal(value('Kxt({config:{...config,enabled:false}})??null'), null);
  const execution = await asyncValue(`(async()=>{
    let request;
    const registered=Kxt({config,getWorkingDirectory:()=>"/fixture/project",
      executionPort:{run:async invocation=>{
        request=invocation;
        return {status:"completed",exitCode:0,stdout:{text:""},stderr:{text:""}};
      }}});
    const [hook]=registered.hooks;
    const hookRunner={run:(event,options)=>{
      if(!iNo(options,hook.matcher))throw new Error("Expected hook match");
      return hook.callback(event,{});
    }};
    await vIt({...runtime,hookRunner},tool,input,{metadata:{}},"build",{});
    return {count:registered.hooks.length,event:hook.event,request};
  })()`);
  assert.equal(execution.count, 1);
  assert.equal(execution.event, 'PreToolUse');
  assert.deepEqual(execution.request.command, { mode: 'argv', file: '/fixture/bridge', args: ['arg with space'] });
  assert.equal(execution.request.timeoutMs, 1250);
  assert.equal(execution.request.cwd, '/fixture/project/sub');
  assert.deepEqual(value('transcriptOperations'), [
    ['write', '/fixture/transcript/transcript.jsonl', ''], ['remove', '/fixture/transcript'],
  ]);
  const pre = JSON.parse(execution.request.stdin);
  assert.equal(pre.hook_event_name, 'PreToolUse');
  assert.equal(pre.session_id, 'fixture-session');
  assert.equal(pre.tool_use_id, 'fixture-call');
  assert.equal(pre.tool_name, 'Edit');
  assert.deepEqual(pre.tool_input, {file_path:'example.ts'});

  // 4.0 serializes the post/failure payload asynchronously with a transcript path.
  const posts = await asyncValue(`(async()=>{
    const hookRunner={run:async event=>JSON.parse((await rMn(event)).value)};
    const options={...runtime,hookRunner};
    const response={filePath:input.file_path,originalFile:"a",oldString:"a",newString:"b",replaceAll:false};
    return [await njo(options,tool,input,response,null,{}),await FNn(options,tool,input,new Error("fixture failure"),{})];
  })()`);
  for (const event of posts) {
    assert.equal(event.tool_use_id, 'fixture-call');
    assert.equal(event.session_id, 'fixture-session');
    assert.equal(event.cwd, '/fixture/project/sub');
    assert.equal(event.transcript_path, '/fixture/transcript/transcript.jsonl');
    assert.deepEqual(event.tool_input, pre.tool_input);
  }
  assert.equal(posts[0].hook_event_name, 'PostToolUse');
  assert.deepEqual(posts[0].tool_response, {filePath:'example.ts',originalFile:'a',oldString:'a',newString:'b',replaceAll:false});
  assert.equal(posts[1].hook_event_name, 'PostToolUseFailure');
  assert.equal(posts[1].error, 'fixture failure');
  assert.deepEqual(posts[1].error_details, {message:'fixture failure',type:'Error'});
}

function verifyToolExecution({ region, fn, includes }, { run, value }) {
  run(`
    const pxe={...nodePath,default:nodePath},GMo={platform:"linux"},bzo=GMo;
    const vzo={realpathSync:{native:()=>{throw new Error("synthetic path");}}};
    ${fn('JMo','function q4a(')}
    ${fn('Szo','var vzo,')}
    const cwdRequest={status:"completed",exitCode:0,resolvedCwd:"/fixture/project/sub",workspaceRoot:"/fixture/project"};
  `);
  assert.deepEqual(value('Szo(cwdRequest)'), {nextWorkingDirectory:'/fixture/project/sub'});
  assert.equal(value('Szo({...cwdRequest,resolvedCwd:"/outside"}).nextWorkingDirectory'), '/fixture/project');
  assert.deepEqual(value('Szo({...cwdRequest,runtimeScope:"subagent"})'), {});
  includes(fn('THa', 'function IHa('), ['cwd:zxe(void 0,{operation:"execute",workingDirectory:t.workingDirectory,workspaceRoot:t.workspaceRoot})', 'captureCwdAfterSuccess:e.run_in_background?void 0:!0']);
  includes(fn('m5o', 'function gHa('), ['let o=tje.parse(e),i=t.executionPort', 'I.nextWorkingDirectory&&await t.setWorkingDirectory?.(I.nextWorkingDirectory)']);
  includes(fn('e_c', 'function t_c('), ['executionPort:t.executionPort', 'getWorkingDirectory:r(()=>e.workingDirectory']);

  // A normally returned error-shaped result also dispatches PostToolUseFailure in 4.0.
  run(`
    const ${region('E3a=new Set([', ',A3a=')};
    ${fn('$m','function cTt(')}
    ${fn('dIt','function Fxe(')}
    ${fn('iIt','function K3a(')}
    ${fn('t8a','var B3a,')}
    ${fn('P3a','function Nxe(')}
    ${fn('Nxe','function O3a(')}
  `);
  assert.equal(value('dIt("Edit",{filePath:"example.ts"})'), false);
  assert.equal(value('dIt("Edit",{isError:true})'), true);
  assert.equal(value('dIt("Bash",{status:"completed",exitCode:0,interrupted:true})'), true);
  assert.equal(value('dIt("Bash",{status:"failed",exitCode:1,interrupted:false})'), true);
  assert.equal(value('dIt("Bash",{status:"failed",exitCode:1,interrupted:false,returnCodeInterpretation:"No matches found"})'), false);
  const executor = fn('yza', 'function vza(');
  const stages = ['await vIt(e,k,$,v,j,x,i?.signal)', 'if(ne.permissionBehavior==="deny"||ne.preventContinuation)',
    'a?.finishDenied("policy_denied"),Ut}if(ne.updatedInput', 'nt=await mjo(v.handler,$,At,Te,Re,v,bn)',
    'Mt=dIt(k.name,nt),yr=Mt?xc.PostToolUseFailure:xc.PostToolUse,on=Mt?await FNn(',
    ':await njo(e,k,$,nt,bt.artifactPath,x,i?.signal)', 'wr=on.additionalContexts.filter(fn)',
    '...await Uze(e,yr,k,wr,x)', 'hookAdditionalContexts:Hr',
    'bn=await FNn(e,k,$,Ut,x,i?.signal)', 'await Uze(e,xc.PostToolUseFailure,k,bn.additionalContexts,x)'];
  includes(executor, stages);
  const offsets = stages.map(fragment => executor.indexOf(fragment));
  assert.deepEqual(offsets, [...offsets].sort((a,b)=>a-b));
  includes(fn('eCt', 'var _za,'), ['hookAdditionalContexts:[...t]']);
  includes(fn('BPt', 'function lQ('), ['a.hookAdditionalContexts??[]', 'Nu("tool_hook_context",c)']);

  includes(region('return q9a(t,O)', ',"writeHandler")'), ['type:"update",filePath:n,content:b', 'originalFile:c',
    'type:"create",filePath:n,content:b,structuredPatch:[],originalFile:null']);
  const editResult = region('return Az({filePath:e.inputFilePath,oldString:', '},{detail:');
  includes(editResult, ['oldString:e.actualOldString,newString:e.actualNewString,originalFile:e.originalFile',
    'userModified:!1,replaceAll:e.replaceAll']);
  assert.doesNotMatch(editResult, /\bcontent:/);
  includes(region('if(!p)return o===""?S4n(', ',"editHandler")'), ['originalFile:"",actualOldString:"",actualNewString:i,newContent:i',
    'if(o===""){if(b.trim()!=="")return XL(OD.FILE_EXISTS_NO_OLD_STRING', 'originalFile:b,actualOldString:"",actualNewString:x,newContent:x']);
}

function verifyChildBoundary({ region, fn, includes }) {
  const schema = region('vve=d.object(', ',C_n=Ki(vve)');
  assert.deepEqual([...schema.matchAll(/\b(\w+):d\./g)].map(match => match[1]), ['description', 'prompt', 'subagent_type', 'run_in_background']);
  const factory = fn('zsi', 'function Bsi(');
  includes(factory, ['De=ek({mode:ke', 'Me=bPt({permissionBroker:this.permissionBroker', 'ge=await Xfc.call(this,n,Q)']);
  const child = region('let ut=new L2(n.sessionId,', 'traceContext:n.traceContext});t.add(ut)');
  includes(child, ['taskType:"subagent_child"', 'executionPort:e.executionPort', '...Me', '...De', '...ge.deps']);
  const childMcp = region('async createChildMcpAccess(t,n,o={})', 'beginShutdown()');
  includes(childMcp, ['deps:{mcpPort:void 0}', 'deps:{mcpPort:p.port}']);
  for (const section of [child, fn('bPt', 'function Jsc('), fn('ek', 'var fgn,'), fn('Xfc', 'function Qfc('), childMcp]) {
    assert.doesNotMatch(section, /\b(?:hooks|hookRunner|workspaceHookSnapshot|workspaceHookAdmission|sessionMailboxPort):/);
  }
}
