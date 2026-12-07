// Shared ZCode 4.x checks. The dispatcher verifies the exact bundle first.
// All filesystem and process operations in extracted functions use fixture ports.
const assert = require('node:assert/strict');
const nodePath = require('node:path');
const vm = require('node:vm');

module.exports = async function verifyZCode4(probe) {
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

async function verifyLifecycle({ slice, names, fragments, includes }, { run, value, asyncValue }) {
  run(`
    const r=value=>value, ${names.coreErrorFactory}=(_,message)=>new Error(message), ${names.coreErrorTypes}={};
    const ${slice('hookEvents')};
    const ${slice('hookToolAliases')};
    const ${slice('hookContinuationLimit')};
    ${slice('hookToolNames')}
    ${slice('hookOutput')}
    ${slice('hookMatcher')}
    ${slice('stopContinuation')}
    ${slice('resumeHiddenReminder')}
    ${slice('resumeSource')}
    async ${slice('sessionLifecycle')}
    const hookEventNames = ${names.hookEventNames},
      matchesHook = ${names.matchesHook},
      matchesAnyHook = ${names.matchesAnyHook},
      hookMatcherToolNames = ${names.hookMatcherToolNames},
      parseHookOutput = ${names.parseHookOutput},
      shouldContinueStop = ${names.shouldContinueStop},
      resumeHookSource = ${names.resumeHookSource},
      runSessionStart = ${names.runSessionStart};
  `);
  const events = ['SessionStart', 'UserPromptSubmit', 'PreToolUse', 'PermissionRequest',
    'PostToolUse', 'PostToolUseFailure', 'Stop'];
  assert.deepEqual(value('Object.keys(hookEventNames)'), events);
  assert.deepEqual(value('Object.values(hookEventNames)'), events);
  for (const [name, matcher, expected] of [
    ['Edit', 'Write|Edit', true], ['MultiEdit', 'Write|Edit', false], ['edit', 'Write|Edit', false],
    ['fork', 'startup|resume|fork', true], ['compact', 'startup|resume|fork', false],
  ]) {
    assert.equal(value(`matchesHook(${JSON.stringify(name)},${JSON.stringify(matcher)})`), expected);
  }
  assert.equal(value('matchesAnyHook({matchValues:hookMatcherToolNames("ApplyPatch")},"Write|Edit")'), true);
  assert.deepEqual(value('hookMatcherToolNames("Agent")'), ['Agent', 'Task']);
  assert.throws(() => run('parseHookOutput("PostToolUse",{hookSpecificOutput:{hookEventName:"PostToolUseFailure"}})'), /wrong event name/);
  const denied = value(`parseHookOutput('PreToolUse',{hookSpecificOutput:{hookEventName:'PreToolUse',
    permissionDecision:'deny',permissionDecisionReason:'bounded'}})`);
  assert.equal(denied.permissionBehavior, 'deny');
  assert.equal(denied.hookPermissionDecisionReason, 'bounded');
  for (const hookEventName of ['PostToolUse', 'PostToolUseFailure']) {
    const output = { hookSpecificOutput: { hookEventName, additionalContext: 'fixture advice' } };
    assert.deepEqual(value(`parseHookOutput("${hookEventName}",${JSON.stringify(output)})`), { additionalContexts: ['fixture advice'] });
  }
  for (const [output, count, expected] of [
    [{additionalContext:'advice'}, 0, false], [{continue:false,systemMessage:'advice'}, 0, false],
    [{continue:true}, 0, false], [{continue:true,additionalContext:'advice'}, 2, true],
    [{decision:'block',reason:'unresolved'}, 2, true], [{decision:'block',reason:'unresolved'}, 3, false],
  ]) {
    assert.equal(value(`shouldContinueStop(parseHookOutput("Stop",${JSON.stringify(output)}),${count})`), expected);
  }
  includes(slice('stopConsumer'), fragments('stopConsumer'));

  assert.equal(value('resumeHookSource([{info:{role:"user",source:"fork"}}])'), 'fork');
  assert.equal(value('resumeHookSource([{info:{role:"user",source:"fork"}},{info:{role:"user"}}])'), 'resume');
  const calls = await asyncValue(`(async()=>{
    const calls=[], runtime={config:{},workingDirectory:"/fixture/project",getMode:()=>"build",
      getSessionModelSelection:()=>null, workspaceHookAdmission:{activate:source=>calls.push(["admit",source])},
      hookRunner:{run:(input,options)=>calls.push([input.hookEventName,input.source,input.cwd,options.matchValue])}};
    for(const source of ["fork","resume","compact","compact"]) await runSessionStart.call(runtime,source,{});
    return calls;
  })()`);
  assert.deepEqual(calls, [
    ['admit', 'fork'], ['SessionStart', 'fork', '/fixture/project', 'fork'],
    ['admit', 'compact'], ['SessionStart', 'compact', '/fixture/project', 'compact'],
    ['admit', 'compact'], ['SessionStart', 'compact', '/fixture/project', 'compact'],
  ]);
  includes(slice('resumeSession'), fragments('resumeSession'));
  includes(slice('compactHook'), fragments('compactHook'));
  includes(slice('compactConsumer'), fragments('compactConsumer'));
}

async function verifyProcessHooks({ slice, names }, { run, value, asyncValue }) {
  // Register through the native process-hook factory. Capture its execution request in memory.
  run(`
    const ${names.hookRunnerClass}=class {constructor(options){this.hooks=options.hooks;}};
    const transcriptOperations=[];
    const ${names.transcriptFs}={
      mkdtemp:async()=>"/fixture/transcript",
      writeFile:async(path,content)=>transcriptOperations.push(["write",path,content]),
      rm:async path=>transcriptOperations.push(["remove",path])
    };
    const ${names.transcriptPath}=nodePath,${names.transcriptTemp}={tmpdir:()=>"/fixture"};
    ${slice('hookTimeout')}
    async ${slice('hookStdin')}
    ${slice('hookCallback')}
    ${slice('hookRegistration')}
    ${slice('coreError')}
    ${slice('hookValuePreview')}
    async ${slice('toolHookDispatch')}
    const tool={name:"Edit",id:"fixture-call"},input={file_path:"example.ts"};
    const runtime={sessionId:"fixture-session",getWorkingDirectory:()=>"/fixture/project/sub",getMode:()=>"build"};
    const active={type:"process",command:"/fixture/bridge",args:["arg with space"],timeoutMs:1250};
    const config={enabled:true,timeoutMs:5000,maxOutputBytes:2048,events:{PreToolUse:[
      {matcher:"Write|Edit",hooks:[{...active,command:"/fixture/disabled",enabled:false},active]}]}};
    const createHookRunner = ${names.createHookRunner},
      runPreToolHook = ${names.runPreToolHook},
      serializeHook = ${names.serializeHook},
      runPostToolHook = ${names.runPostToolHook},
      runFailureHook = ${names.runFailureHook};
  `);
  assert.equal(value('createHookRunner({config:{...config,enabled:false}})??null'), null);
  const execution = await asyncValue(`(async()=>{
    let request;
    const registered=createHookRunner({config,getWorkingDirectory:()=>"/fixture/project",
      executionPort:{run:async invocation=>{
        request=invocation;
        return {status:"completed",exitCode:0,stdout:{text:""},stderr:{text:""}};
      }}});
    const [hook]=registered.hooks;
    const hookRunner={run:(event,options)=>{
      if(!matchesAnyHook(options,hook.matcher))throw new Error("Expected hook match");
      return hook.callback(event,{});
    }};
    await runPreToolHook({...runtime,hookRunner},tool,input,{metadata:{}},"build",{});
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

  // The runtime serializes the post/failure payload asynchronously with a transcript path.
  const posts = await asyncValue(`(async()=>{
    const hookRunner={run:async event=>JSON.parse((await serializeHook(event)).value)};
    const options={...runtime,hookRunner};
    const response={filePath:input.file_path,originalFile:"a",oldString:"a",newString:"b",replaceAll:false};
    return [await runPostToolHook(options,tool,input,response,null,{}),await runFailureHook(options,tool,input,new Error("fixture failure"),{})];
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

function verifyToolExecution({ slice, names, fragments, includes }, { run, value }) {
  run(`
    const ${names.toolPath}={...nodePath,default:nodePath},${names.pathProcess}={platform:"linux"},${names.bashProcess}=${names.pathProcess};
    const ${names.bashFs}={realpathSync:{native:()=>{throw new Error("synthetic path");}}};
    ${slice('toolPath')}
    ${slice('bashCwdPolicy')}
    const cwdRequest={status:"completed",exitCode:0,resolvedCwd:"/fixture/project/sub",workspaceRoot:"/fixture/project"};
    const decideBashCwd = ${names.decideBashCwd};
  `);
  assert.deepEqual(value('decideBashCwd(cwdRequest)'), {nextWorkingDirectory:'/fixture/project/sub'});
  assert.equal(value('decideBashCwd({...cwdRequest,resolvedCwd:"/outside"}).nextWorkingDirectory'), '/fixture/project');
  assert.deepEqual(value('decideBashCwd({...cwdRequest,runtimeScope:"subagent"})'), {});
  includes(slice('bashRequest'), fragments('bashRequest'));
  includes(slice('bashHandler'), fragments('bashHandler'));
  includes(slice('runtimeHookRunner'), fragments('runtimeHookRunner'));

  // A normally returned error-shaped result also dispatches PostToolUseFailure.
  run(`
    const ${slice('bashNonErrorInterpretations')};
    ${slice('isToolResultRecord')}
    ${slice('toolOutputError')}
    ${slice('bashOutputError')}
    ${slice('isBashResultRecord')}
    ${slice('bashMeaningfulResult')}
    ${slice('bashProviderError')}
    const isToolOutputError = ${names.isToolOutputError};
  `);
  assert.equal(value('isToolOutputError("Edit",{filePath:"example.ts"})'), false);
  assert.equal(value('isToolOutputError("Edit",{isError:true})'), true);
  assert.equal(value('isToolOutputError("Bash",{status:"completed",exitCode:0,interrupted:true})'), true);
  assert.equal(value('isToolOutputError("Bash",{status:"failed",exitCode:1,interrupted:false})'), true);
  assert.equal(value('isToolOutputError("Bash",{status:"failed",exitCode:1,interrupted:false,returnCodeInterpretation:"No matches found"})'), false);
  const executor = slice('toolExecutor');
  const stages = fragments('toolExecutor');
  includes(executor, stages);
  const offsets = stages.map(fragment => executor.indexOf(fragment));
  assert.deepEqual(offsets, [...offsets].sort((a,b)=>a-b));
  includes(slice('toolHookResult'), fragments('toolHookResult'));
  includes(slice('toolModelEntry'), fragments('toolModelEntry'));

  includes(slice('writeResponse'), fragments('writeResponse'));
  const editResult = slice('editResponse');
  includes(editResult, fragments('editResponse'));
  assert.doesNotMatch(editResult, /\bcontent:/);
  includes(slice('editHandler'), fragments('editHandler'));
}

function verifyChildBoundary({ slice, fragments, includes }) {
  const schema = slice('agentSchema');
  assert.deepEqual([...schema.matchAll(/\b(\w+):d\./g)].map(match => match[1]), ['description', 'prompt', 'subagent_type', 'run_in_background']);
  const factory = slice('childFactory');
  includes(factory, fragments('childFactory'));
  const child = slice('childConstructor');
  includes(child, fragments('childConstructor'));
  const childMcp = slice('childMcp');
  includes(childMcp, fragments('childMcp'));
  for (const section of [child, slice('childClientPorts'), slice('childExecutionState'), slice('childMcpAccess'), childMcp]) {
    assert.doesNotMatch(section, /\b(?:hooks|hookRunner|workspaceHookSnapshot|workspaceHookAdmission|sessionMailboxPort):/);
  }
}
