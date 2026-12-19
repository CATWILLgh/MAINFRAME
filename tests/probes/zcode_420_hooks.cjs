// Called after zcode_current_contract.cjs verifies the complete runtime hash.
// Execute only extracted hook functions with synthetic filesystem and process ports.
const assert = require('node:assert/strict');
const path = require('node:path');
const vm = require('node:vm');

module.exports = async function verifyZCode42Hooks({ bindings, source, region, fn, includes }) {
  const context = vm.createContext({ nodePath: path.posix, path },
    { codeGeneration: { strings: false, wasm: false } });
  const run = code => vm.runInContext(code, context, { timeout: 1000 });
  const value = code => JSON.parse(run(`JSON.stringify(${code})`));
  const asyncValue = async code => JSON.parse(await run(`(async()=>JSON.stringify(await (${code})))()`));
  run(bindings?.hooks ?? `
    const r=value=>value, Fr=(_,message)=>new Error(message), Wn={};
    const ${region('kc={SessionStart:', ',GD=')}, bIc=3, C2t={additionalContexts:[]};
    const ${region('EFn="Agent",kTe="Task",', ';r(FP,')};
    ${fn('H5e', 'var EFn,')}
    ${fn('VIt', 'var sFn=')}
    ${fn('Ymi', 'function Xmi(')}
    ${fn('GP', 'function ')}
    ${fn('IIc', 'function ')}
    async ${fn('qmi', 'async function Wmi(')}
    const files=[], requests=[], options=[];
    const eFn=nodePath,x6o={tmpdir:()=>"/fixture"};
    const yTe={mkdtemp:async()=>"/fixture/transcript",
      writeFile:async(path,body)=>files.push(["write",path,body]),rm:async path=>files.push(["remove",path])};
    const bTe=class {constructor(input){this.hooks=input.hooks;}};
    const D6o=(event,response)=>response;
    ${fn('fUe', 'function NSt(')}
    async ${fn('tFn', 'function T6o(')}
    ${fn('T6o', 'function k6o(')}
    ${fn('N6o', 'function D6o(')}
    ${fn('KIt', 'var j6o=')}
    async ${fn('bEt', 'async function ')}
    async ${fn('Ezo', 'async function L4n(')}
    async ${fn('L4n', 'function Azo(')}
    const s3o=()=>"", Fp=()=>false;
  `);
  await verifyLifecycle({ run, value, asyncValue });
  await verifyProcess({ asyncValue });
  await verifyDelegation({ asyncValue });
  verifyShell({ bindings, run, value, fn, region, includes });
  if (bindings) return bindings.verifyHooks();
  verifyLinkage({ source, region, fn, includes });
};

async function verifyLifecycle({ run, value, asyncValue }) {
  assert.deepEqual(value('Object.keys(kc)'), ['SessionStart', 'UserPromptSubmit', 'PreToolUse',
    'PermissionRequest', 'PostToolUse', 'PostToolUseFailure', 'Stop']);
  assert.deepEqual(value('Object.values(kc)'), value('Object.keys(kc)'));
  for (const [candidate, matcher, expected] of [['Edit','Write|Edit',true], ['edit','Write|Edit',false],
    ['MultiEdit','Write|Edit',false], ['fork','startup|resume|fork',true], ['compact','startup|resume|fork',false]]) {
    assert.equal(value(`C6o(${JSON.stringify(candidate)},${JSON.stringify(matcher)})`), expected);
  }
  assert.deepEqual(value('H5e("ApplyPatch")'), ['ApplyPatch', 'Write', 'Edit']);
  assert.deepEqual(value('H5e("Agent")'), ['Agent', 'Task']);
  assert.throws(() => run('VIt("PostToolUse",{hookSpecificOutput:{hookEventName:"PostToolUseFailure"}})'),
    /wrong event name/);
  assert.deepEqual(value('VIt("PreToolUse",{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:"fixture"}})'),
    { additionalContexts: [], permissionBehavior: 'deny', hookPermissionDecisionReason: 'fixture' });
  for (const event of ['PostToolUse', 'PostToolUseFailure']) {
    assert.deepEqual(value(`VIt("${event}",{hookSpecificOutput:{hookEventName:"${event}",additionalContext:"fixture"}})`),
      { additionalContexts: ['fixture'] });
  }
  for (const [output, count, expected] of [
    [{additionalContext:'advice'}, 0, false], [{continue:false,systemMessage:'advice'}, 0, false],
    [{continue:true}, 0, false], [{continue:true,additionalContext:'advice'}, 2, true],
    [{decision:'block',reason:'unresolved'}, 2, true], [{decision:'block',reason:'unresolved'}, 3, false],
  ]) {
    assert.equal(value(`Ymi(VIt("Stop",${JSON.stringify(output)}),${count})`), expected);
  }
  assert.equal(value('IIc([{info:{role:"user",source:"fork"}}])'), 'fork');
  assert.equal(value('IIc([{info:{role:"user",source:"fork"}},{info:{role:"user"}}])'), 'resume');
  const sessionCalls = await asyncValue(`(async()=>{
    const calls=[], runtime={config:{},workingDirectory:"/fixture/project",getMode:()=>"build",
      getSessionModelSelection:()=>null, workspaceHookAdmission:{activate:source=>calls.push(["admit",source])},
      hookRunner:{run:(input,opts)=>calls.push([input.hookEventName,input.source,input.cwd,opts.matchValue])}};
    for (const source of ["fork","resume","compact","compact"]) await qmi.call(runtime,source,{});
    return calls;
  })()`);
  assert.deepEqual(sessionCalls, [
    ['admit','fork'], ['SessionStart','fork','/fixture/project','fork'],
    ['admit','compact'], ['SessionStart','compact','/fixture/project','compact'],
    ['admit','compact'], ['SessionStart','compact','/fixture/project','compact'],
  ]);
}

async function verifyProcess({ asyncValue }) {
  const response = { filePath: 'fixture.ts', originalFile: 'old', oldString: 'old', newString: 'new', replaceAll: false };
  const fixture = await asyncValue(`(async()=>{
    const process={type:"process",command:"/fixture/mainframe",args:["argument with space"],timeoutMs:1250},
      eventNames=["PreToolUse","PostToolUse","PostToolUseFailure"],
      events=Object.fromEntries(eventNames.map(name=>[name,[{matcher:"Write|Edit",hooks:[
        {...process,enabled:false},process]}]]));
    const runner=KIt({config:{enabled:true,timeoutMs:5000,maxOutputBytes:2048,events},
      getWorkingDirectory:()=>"/fixture/project",
      executionPort:{run:async request=>requests.push(request)}});
    const runtime={sessionId:"session",getWorkingDirectory:()=>"/fixture/project/sub",getMode:()=>"build",
      hookRunner:{run:(event,opts)=>{
        options.push(opts);
        const hook=runner.hooks.find(h=>h.event===event.hookEventName && C6o(event.toolName,h.matcher));
        return hook.callback(event,{});
      }}};
    const tool={name:"Edit",id:"call"}, input={file_path:"fixture.ts"};
    await bEt(runtime,tool,input,{metadata:{}},"build",{});
    await Ezo(runtime,tool,input,${JSON.stringify(response)},null,{});
    await L4n(runtime,tool,input,new Error("fixture failure"),{});
    return {hookCount:runner.hooks.length,requests,files,options};
  })()`);
  assert.equal(fixture.hookCount, 3);
  assert.equal(fixture.requests.length, 3);
  const events = fixture.requests.map(request => {
    assert.deepEqual(request.command, {mode:'argv',file:'/fixture/mainframe',args:['argument with space']});
    assert.equal(request.cwd, '/fixture/project/sub');
    assert.equal(request.timeoutMs, 1250);
    const payload = JSON.parse(request.stdin);
    assert.equal(payload.session_id, 'session');
    assert.equal(payload.tool_use_id, 'call');
    assert.equal(payload.transcript_path, '/fixture/transcript/transcript.jsonl');
    assert.deepEqual(payload.tool_input, {file_path:'fixture.ts'});
    return payload;
  });
  assert.deepEqual(events.map(event=>event.hook_event_name), ['PreToolUse','PostToolUse','PostToolUseFailure']);
  assert.deepEqual(events[1].tool_response, response);
  assert.deepEqual(events[2].error_details, {message:'fixture failure',type:'Error'});
  assert.deepEqual(fixture.files.map(operation=>operation[0]), ['write','remove','write','remove','write','remove']);
  assert.deepEqual(fixture.options.map(item=>item.matchValues), [['Edit'],['Edit'],['Edit']]);
}

async function verifyDelegation({ asyncValue }) {
  for (const [name, status] of [['Agent', 'async_launched'], ['Task', 'completed']]) {
    const event = await asyncValue(`(async()=>{
      const runtime={sessionId:"parent",turnId:"turn",getMode:()=>"build",
        getWorkingDirectory:()=>"/fixture/project",hookRunner:{run:async(event,opts)=>{
          if(!opts.matchValues.some(tool=>C6o(tool,"Agent|Task"))) return null;
          const payload=await tFn(event);
          await payload.cleanup();
          return JSON.parse(payload.value);
        }}};
      return Ezo(runtime,{name:"${name}",id:"call"},{prompt:"fixture"},
        {status:"${status}",agentId:"worker"},null,{});
    })()`);
    assert.equal(event.hook_event_name, 'PostToolUse');
    assert.equal(event.session_id, 'parent');
    assert.equal(event.turnId, 'turn');
    assert.equal(event.tool_use_id, 'call');
    assert.equal(event.tool_name, name);
    assert.deepEqual(event.tool_response, {status, agentId:'worker'});
  }
}

function verifyLinkage({ source, region, fn, includes }) {
  includes(region('let o=await this.runStopHooks(e.modelResponse', 'return e.activeTurn&&'), [
    'if(this.shouldContinueAfterStopHooks(o,e.stopHookContinuationCount))',
    'e.stopHookContinuationCount+=1;let i=AEe(kc.Stop,o.additionalContexts)',
    'await vE(this,e.turnRequestState,i?[i]:[],e.turnTraceContext)',
  ]);
  includes(source, ['await this.runSessionStartHooks(IIc(k),t,e?.abortSignal)',
    'return A2t(this,pe.additionalContexts)', 'wt=await Gmi(this,b,t,o.abortSignal,u)', '...wt.entry?[wt.entry]:[]']);
  includes(region('Qt=We("context_initialization")', 'if(h!==null)'), [
    'await this.ensureContextInitialized(A,Le)', 'runSessionStartHooks("startup",A,W,Le)',
    'A2t(this,at.additionalContexts)',
  ]);
  includes(fn('Gmi', 'function '), ['runSessionStartHooks("compact",n,o,i)', 'AEe(kc.SessionStart,a.additionalContexts)']);
  const executor = region('let ie=await bEt(e,I,q,k,z,A,i?.signal)', 'let wt=Date.now()-Ie,et=await L4n');
  const stages = ['if(ie.permissionBehavior==="deny"||ie.preventContinuation)', 'finishDenied("policy_denied"),Qt',
    'ye=await Bzo(k.handler,q,xe,Le,ge,k,et)', 'Jt=rn?kc.PostToolUseFailure:kc.PostToolUse',
    'await Ezo(e,I,q,ye,Jn.artifactPath,A,i?.signal)', 'await g$e(e,Jt,I,Nr,A)', 'hookAdditionalContexts:co'];
  includes(executor, stages);
  const offsets = stages.map(fragment=>executor.indexOf(fragment));
  assert.deepEqual(offsets, [...offsets].sort((a,b)=>a-b));
  includes(source, ['await L4n(e,I,q,Qt,A,i?.signal)',
    'status:"async_launched",isAsync:!0,agentId:t.agentId',
    'status:"completed",agentId:n.agentId',
    '(a.hookAdditionalContexts??[]).map(c=>xu("tool_hook_context",c))']);
  includes(region('type:"update",filePath:n,content:b', ',"writeHandler")'), [
    'originalFile:c', 'type:"create",filePath:n,content:b,structuredPatch:[],originalFile:null']);
  const edit = region('return l5({filePath:e.inputFilePath', '},{detail:');
  includes(edit, ['oldString:e.actualOldString,newString:e.actualNewString,originalFile:e.originalFile',
    'userModified:!1,replaceAll:e.replaceAll']);
  assert.doesNotMatch(edit, /\bcontent:/);
  includes(region('if(!p)return o===""?v6n(', ',"editHandler")'), [
    'originalFile:"",actualOldString:"",actualNewString:i,newContent:i',
    'if(o===""){if(b.trim()!=="")return SF(KD.FILE_EXISTS_NO_OLD_STRING',
    'originalFile:b,actualOldString:"",actualNewString:x,newContent:x']);
  const schema = region('vbe=d.object(', ',Wvn=Gi(vbe)');
  assert.deepEqual([...schema.matchAll(/\b(\w+):d\./g)].map(match=>match[1]),
    ['description','prompt','subagent_type','run_in_background']);
  const child = region('let Qt=new n2(n.sessionId,', 'traceContext:n.traceContext});t.add(Qt)');
  includes(child, ['taskType:"subagent_child"', 'executionPort:e.executionPort', '...Te', '...ie.deps']);
  includes(region('let ie=await ITc.call(this,n,ee)', 'let Qt=new n2(n.sessionId,'),
    ['Te=lk({mode:', 'ie=await ITc.call(this,n,ee)']);
  const hookPorts = /\b(?:hooks|hookRunner|workspaceHookSnapshot|workspaceHookAdmission|sessionMailboxPort):/;
  for (const section of [child, fn('lk','function '), fn('ITc','function '),
    region('async createChildMcpAccess(t,n,o={})', 'beginShutdown()')]) {
    assert.doesNotMatch(section, hookPorts);
  }
  includes(fn('R1c','function P1c('), ['e.config.hooks?.enabled||t.workspaceHookSnapshot',
    'executionPort:t.executionPort', 'getWorkingDirectory:r(()=>e.workingDirectory']);
}

function verifyShell({ bindings, run, value, fn, region, includes }) {
  run(bindings?.shell ?? `
    const VWo={platform:"linux"}, mTe={normalize:nodePath.normalize,default:path};
    const WWo={realpathSync:{native:()=>{throw new Error("Synthetic path");}}};
    ${fn('$It','function ')}
    ${fn('y6o','function ')}
    ${fn('HWo','var WWo,')}
    const cwdResult={status:"completed",exitCode:0,resolvedCwd:"/fixture/project/sub",workspaceRoot:"/fixture/project"};
  `);
  assert.deepEqual(value('HWo(cwdResult)'), { nextWorkingDirectory:'/fixture/project/sub' });
  assert.equal(value('HWo({...cwdResult,resolvedCwd:"/fixture/project-other"}).nextWorkingDirectory'),
    '/fixture/project');
  assert.deepEqual(value('HWo({...cwdResult,runtimeScope:"subagent"})'), {});
  assert.deepEqual(value('HWo({...cwdResult,exitCode:1})'), {});
  if (bindings) return;
  includes(fn('Poc','function '), [
    'cwd:WTe(void 0,{operation:"execute",workingDirectory:t.workingDirectory,workspaceRoot:t.workspaceRoot})',
    'captureCwdAfterSuccess:e.run_in_background?void 0:!0',
  ]);
  includes(fn('BVo','function woc('), [
    'if(k.kind==="backgrounded")', 'let I=HWo({status:x.status,exitCode:x.exitCode,resolvedCwd:x.resolvedCwd',
    'I.nextWorkingDirectory&&await t.setWorkingDirectory?.(I.nextWorkingDirectory)',
  ]);
  const config = region('kAo="config.json",xAo=', ';r(fp,');
  assert.equal(config, 'kAo="config.json",xAo="~/.zcode/cli"');
  includes(fn('Gke','function '), ['(0,DB.join)(fp(t.baseDir??xAo),t.configFileName??kAo)']);
}
