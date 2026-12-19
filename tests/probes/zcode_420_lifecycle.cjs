// Complement the 4.2 transport probe. The caller pins the runtime bundle.
const assert = require('node:assert/strict');
const nodePath = require('node:path').posix;
const vm = require('node:vm');

module.exports = async function verifyZCode42Lifecycle({ bindings, source, region, fn, includes }) {
  const context = vm.createContext({ nodePath }, { codeGeneration: { strings: false, wasm: false } });
  const run = code => vm.runInContext(code, context, { timeout: 1000 });
  run(bindings?.lifecycle ?? `
    const r=value=>value, Fr=(_,message)=>new Error(message), Wn={};
    const ${region('kc={SessionStart:', ',GD=')}, C2t={additionalContexts:[]}, wIc=4000;
    const ${region('EFn="Agent",kTe="Task",', ';r(FP,')};
    ${fn('H5e', 'var EFn,')}
    ${fn('VIt', 'var sFn=')}
    ${fn('A6o', 'function lFn(')}
    ${fn('pWa', 'function mWa(')}
    ${fn('fUe', 'function NSt(')}
    async ${fn('tFn', 'var yTe,')}
    ${fn('N6o', 'var _Wa,')}
    ${fn('KIt', 'var j6o=')}
    async ${fn('bEt', 'async function Czo(')}
    async ${fn('qmi', 'async function Wmi(')}
    async ${fn('Vmi', 'function AEe(')}
    ${fn('Qmi', 'var bIc,')}
    const x6o={tmpdir:()=>"/fixture"}, eFn=nodePath;
    const yTe={mkdtemp:async()=>"/fixture/transcript",writeFile:async()=>{},rm:async()=>{}};
    const _9r={safeParse:data=>({success:true,data})};
    const bTe=class {constructor(input){this.hooks=input.hooks;}};
  `);
  if (!bindings) {
    // The actual runner unwraps process diagnostics, maps output, and merges effects.
    includes(region('bTe=class{', 'async runBackgroundHook('), [
      'A6o(n,h.matcher)', '{output:F,diagnostics:M}=pWa(O)', 'B=VIt(t.hookEventName,F);HIt(i,B)',
    ]);
    includes(region('Gqs=d.discriminatedUnion(', ',Jqs='), [
      'hookEventName:d.literal(kc.PreToolUse),permissionDecision:d.enum(["allow","ask","deny"]).optional(),permissionDecisionReason:d.string().optional()',
      'additionalContext:d.string().optional()',
    ]);
    includes(source, ['if(ie.permissionBehavior==="deny"||ie.preventContinuation)',
      'st=z==="guarded"?e.getWorkingDirectory():void 0',
      'workingDirectory:st??e.getWorkingDirectory(),workspaceRoot:e.getWorkspaceRoot()']);
  }
  const lifecycle = JSON.parse(await run(`(async()=>{
    const root="/fixture/project", sub=root+"/sub", requests=[];
    const process={type:"process",command:"/fixture/mainframe"};
    const config={enabled:true,timeoutMs:5000,maxOutputBytes:4096,events:{
      SessionStart:[{matcher:"startup|clear|resume|fork",hooks:[process]}],
      PreToolUse:[{matcher:"Bash",hooks:[process]}], Stop:[{hooks:[process]}],
    }};
    let output="";
    const opts={getWorkingDirectory:()=>root,executionPort:{run:async request=>{
      requests.push(request);
      return {status:"completed",exitCode:0,stdout:{text:output},stderr:{text:""}};
    }}};
    const hooks=KIt({...opts,config}).hooks;
    const disabled=KIt({...opts,config:{...config,enabled:false}});
    const runtime={sessionId:"fixture-session",config:{},workingDirectory:root,
      getMode:()=>"build",getSessionModelSelection:()=>null,
      getWorkingDirectory(){return this.workingDirectory;},
      hookRunner:{async run(event,options){
        const result={additionalContexts:[]};
        for(const hook of hooks){
          if(hook.event!==event.hookEventName||!A6o(options,hook.matcher))continue;
          const {output}=pWa(await hook.callback(event,{}));
          HIt(result,VIt(event.hookEventName,output));
        }
        return result;
      }}};
    for (const event of ["startup","resume","fork"]) {
      await qmi.call({...runtime},event,{});
    }
    runtime.workingDirectory=sub;
    await qmi.call(runtime,"compact",{});
    const pre=()=>bEt(runtime,{name:"Bash",id:"call"},{command:"pwd"},{metadata:{}},"build",{});
    const neutral=await pre();
    output=JSON.stringify({hookSpecificOutput:{hookEventName:"PreToolUse",additionalContext:"fixture advice"}});
    const advice=await pre();
    output=JSON.stringify({hookSpecificOutput:{hookEventName:"PreToolUse",
      permissionDecision:"deny",permissionDecisionReason:"fixture deny",additionalContext:"fixture advice"}});
    const denied=await pre();
    output="";
    await Vmi.call(runtime,"fixture response",1,{},undefined,true);
    return JSON.stringify({disabled:disabled===undefined,neutral,advice,denied,requests});
  })()`));
  assert.equal(lifecycle.disabled, true);
  assert.deepEqual(lifecycle.neutral, { additionalContexts: [] });
  assert.deepEqual(lifecycle.advice, { additionalContexts: ['fixture advice'] });
  assert.deepEqual(lifecycle.denied, {
    additionalContexts: ['fixture advice'], permissionBehavior: 'deny', hookPermissionDecisionReason: 'fixture deny',
  });
  const events = lifecycle.requests.map(request => {
    const event = JSON.parse(request.stdin);
    assert.equal(event.session_id, 'fixture-session');
    assert.equal(request.cwd, event.cwd);
    return event;
  });
  assert.deepEqual(events.map(event => [event.hook_event_name, event.cwd]), [
    ...Array(3).fill(['SessionStart', '/fixture/project']),
    ...Array(3).fill(['PreToolUse', '/fixture/project/sub']),
    ['Stop', '/fixture/project/sub'],
  ]);
  assert.deepEqual(events.slice(0, 3).map(event => event.source), ['startup', 'resume', 'fork']);
  for (const event of events.slice(3, 6)) {
    assert.equal(event.tool_name, 'Bash');
    assert.equal(event.tool_use_id, 'call');
    assert.deepEqual(event.tool_input, { command: 'pwd' });
  }
  assert.equal(events.at(-1).stop_hook_active, true);

  // A handler may return a normally serialized error instead of throwing.
  run(bindings?.failure ?? `
    const ${region('LGa=new Set([', ',FGa=')};
    ${fn('Gm', 'function cCt(')}
    ${fn('BGa', 'function UGa(')}
    ${fn('sEt', 'function rJa(')}
    ${fn('lJa', 'var GGa,')}
    ${fn('pEt', 'function UTe(')}
  `);
  for (const [tool, result, failed] of [
    ['Edit', { filePath: 'fixture' }, false], ['Edit', { isError: true }, true],
    ['Edit', { is_error: true }, true],
    ['Bash', { interrupted: true, status: 'completed', exitCode: 0 }, true],
    ['Bash', { interrupted: false, status: 'failed', exitCode: 1 }, true],
    ['Bash', { interrupted: false, status: 'failed', exitCode: 1, returnCodeInterpretation: 'No matches found' }, false],
  ]) {
    assert.equal(run(`pEt(${JSON.stringify(tool)},${JSON.stringify(result)})`), failed);
  }
  if (!bindings) includes(source, ['let rn=pEt(I.name,ye),Jt=rn?kc.PostToolUseFailure:kc.PostToolUse',
    'cr=rn?await L4n(e,I,q,Fr(Wn.ToolExecutionFailed,Lu(Jn.modelContent??Jn.content)),A,i?.signal):await Ezo(']);
};
