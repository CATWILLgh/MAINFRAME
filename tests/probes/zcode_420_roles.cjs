// The caller pins the runtime hash. Evaluate extracted functions with synthetic ports only.
const assert = require('node:assert/strict');
const nodePath = require('node:path').posix;
const vm = require('node:vm');

module.exports = async function verifyZCode42Roles({ bindings, source, region, fn, includes, payload }) {
  const context = vm.createContext({ nodePath }, { codeGeneration: { strings: false, wasm: false } });
  const run = script => vm.runInContext(script, context, { timeout: 1000 });
  const value = async script => JSON.parse(await run(`(async()=>JSON.stringify(await (${script})))()`));
  run(`
    const r=value=>value, Fr=(_,message)=>new Error(message), Wn={};
    const storage="/fixture/home/.zcode", workspace="/fixture/project", extra="/fixture/additional";
    const userRole=storage+"/agents/synthetic-reader.md";
    const projectRole=workspace+"/.zcode/agents/workspace-reader.markdown";
    const extraRole=extra+"/.zcode/agents/additional-reader.md";
    const statePath=storage+"/v2/agents-state.json";
    const roleBody="Read the synthetic files.\\n\\nReturn the bounded result.";
    const document=[
      "---","name: synthetic-reader","description: Synthetic role","model: custom:fixture-provider:fixture-model",
      "thoughtLevel: high","color: blue","injectAgentsMd: false","permissionMode: plan",
      "tools: [Read, Edit, Write, EnterPlanMode]","disallowedTools:","  - Edit","  - Write",
      "skills: [mainframe-synthetic]","---", roleBody
    ].join("\\n");
    const files=new Map([
      [userRole,document],[projectRole,document.replace("name: synthetic-reader","name: workspace-reader")],
      [extraRole,document.replace("name: synthetic-reader","name: additional-reader")],
      [storage+"/agents/ignored.txt",document],
      [statePath,"{}"]
    ]);
    const migrations=[], reads=[];
    const d2=nodePath, aun=async path=>{migrations.push(path);return{failures:[]};},
      sun=async path=>{migrations.push(path);};
    const yHe={
      readFile:async path=>{reads.push(path);if(!files.has(path))throw Error("Missing fixture");return files.get(path);},
      readdir:async path=>[...files.keys()].filter(file=>nodePath.dirname(file)===path).map(file=>({
        name:nodePath.basename(file),isFile:()=>true
      }))
    };
  `);
  run(bindings?.roles ?? `
    const wFe="custom:", $c={safeParse:()=>({success:false})};
    const ${region('zAs=new Set(', ';r(Zie,')};
    ${region('function rct(', 'var wFe,')}
    ${fn('Zie', 'function eAr(')}
    ${region('function F8r(', 'var $8r=')}
    const ${region('KUs=new Set(', ';r(Kse,')};
    ${region('function Kse(', 'var KUs,')}
    const ${region('nAr=["general-purpose","Explore"]', ';r(eun,')};
    ${region('function eun(', 'var ict,')}
    ${fn('Hmn', 'var idt,')}
    ${region('function rvi(', 'var W9n=')}

    async ${fn('q4i', 'function W4i(')}
    ${fn('TKc', 'function IKc(')}
    async ${fn('CKc', 'var $4i,')}

    const H9="EnterPlanMode", h_="ExitPlanMode", C5="Explore", EFn="Agent", kTe="Task",
      gL="LocalToolSearch", iw="ToolSearch";
    const ${region('KWa=new Set([EFn,kTe])', ',ZWa=')};
    const ${region('a_c=[H9,h_]', ';r(d5n,')};
    const ${region('Wj="RespondToCoordinator"', ',zWs=')};
    ${fn('FP','function H5e(')}
    ${region('function A$e(', 'var rIe=')}
    ${region('function d5n(', 'var a_c,')}
    ${fn('n9e','function DCe(')}
    ${fn('v5n','async function Bde(')}
    ${region('function kTc(', 'async function ITc(')}
    ${fn('h_c','function g_c(')}

    const ${region('Zd={zaiIndividualCodingPlan:', ';r(Jie,')};
    const ${region('Q1r=["GLM-5.4"', ',Qln=Q1r;')};
    const ${region('sTc="GLM-5.3-Flash"', ';r(lTc,')};
    ${fn('xFe','var Q1r,')}
    ${fn('Zh','var F5=')}
    ${region('function lTc(', 'var sTc,')}
  `);

  const result = await value(`(async()=>{
    const args={storageRoot:storage,workingDirectory:workspace,additionalDirectories:[workspace,extra,extra]};
    const initial=await q4i(args);
    files.set(statePath,JSON.stringify({disabledAgentIds:["user:user:synthetic-reader"]}));
    const disabled=await q4i(args);
    const profile=initial.profiles[0], allowedTools=v5n(profile,{});
    const runtime={config:{toolDisallowlist:["Blocked"],toolAllowlist:["mcp__tools__get"]},
      getTools:()=>["Read","Bash","Edit","Write","Skill","Agent","Task","Blocked","ExitPlanMode"].map(name=>({name}))};
    const explicit=kTc.call(runtime,{allowedTools,disallowedTools:profile.disallowedTools},[]);
    const wildcard=kTc.call(runtime,{allowedTools:["*"],disallowedTools:profile.disallowedTools},
      ["mcp__tools__get","mcp__tools__other"]);
    const reviewer=Kse({source:"user",content:[
      "---","name: synthetic-reviewer","description: Review only","disallowedTools:","  - Edit","  - Write",
      "---","","Required method: load the assigned skill before substantive work."
    ].join("\\n")}).profile;
    const inherited=kTc.call(runtime,{allowedTools:v5n(reviewer,{}),disallowedTools:reviewer.disallowedTools},
      ["mcp__tools__get","mcp__tools__other"]);
    const withMcp=servers=>Kse({source:"user",content:document.replace("skills: [mainframe-synthetic]",
      "skills: [mainframe-synthetic]\\nmcpServers: "+servers)});
    const named=h_c(initial.profiles,"Synthetic_Reader");
    return {initial,disabled,migrations,reads,allowedTools,explicit,wildcard,inherited,
      validMcp:withMcp("[fixture]"),invalidMcp:withMcp("[{unsafe: true}]"),named};
  })()`);
  const userPath = '/fixture/home/.zcode/agents/synthetic-reader.md';
  const projectPath = '/fixture/project/.zcode/agents/workspace-reader.markdown';
  const extraPath = '/fixture/additional/.zcode/agents/additional-reader.md';
  const statePath = '/fixture/home/.zcode/v2/agents-state.json';
  assert.deepEqual(result.initial.diagnostics, []);
  assert.deepEqual(result.initial.profiles.map(({ source, path, name }) => [source, path, name]), [
    ['user', userPath, 'synthetic-reader'],
    ['project', projectPath, 'workspace-reader'],
    ['project', extraPath, 'additional/additional-reader'],
  ]);
  assert.deepEqual(result.disabled.profiles.map(profile => profile.path), [projectPath, extraPath]);
  assert.deepEqual(result.migrations, ['/fixture/home/.zcode/agents', statePath, '/fixture/home/.zcode/agents', statePath]);
  assert.deepEqual(result.reads, [
    statePath, userPath, projectPath, extraPath, statePath, userPath, projectPath, extraPath,
  ]);
  const model = { providerId: 'fixture-provider', modelId: 'fixture-model', options: { reasoningLevel: 'high' } };
  assert.deepEqual(result.initial.profiles[0], {
    name: 'synthetic-reader', description: 'Synthetic role', source: 'user',
    systemPrompt: 'Read the synthetic files.\n\nReturn the bounded result.',
    path: userPath, modelSelection: model, color: 'blue',
    permissionMode: 'plan', injectAgentsMd: false, tools: ['Read', 'Edit', 'Write', 'EnterPlanMode'],
    disallowedTools: ['Edit', 'Write'], skills: ['mainframe-synthetic'],
  });
  assert.equal(result.initial.profiles[1].permissionMode, undefined);
  assert.deepEqual(result.validMcp.profile.mcpServers, ['fixture']);
  assert.equal(result.invalidMcp.diagnostic.code, 'agent_invalid_mcp_servers');
  assert.equal(result.invalidMcp.profile, undefined);
  assert.equal(result.named.profile.name, 'synthetic-reader');
  assert.deepEqual(result.allowedTools, ['Read', 'Skill']);
  assert.deepEqual(result.explicit, ['Read', 'Skill', 'RespondToCoordinator']);
  assert.deepEqual(result.wildcard, ['Read', 'Bash', 'Skill', 'mcp__tools__get', 'RespondToCoordinator']);
  assert.deepEqual(result.inherited, result.wildcard);
  if (payload) {
    assert.equal(Object.keys(payload.agents).length, 7);
    for (const [name, content] of Object.entries(payload.agents)) {
      context.roleText = content;
      const parsed = await value('Kse({source:"user",content:roleText}).profile');
      assert.equal(parsed?.name, name);
      assert.equal(parsed.skills, undefined);
      assert.equal(parsed.systemPrompt.trim(), content.slice(content.indexOf('\n---\n')+5).trim(), name);
    }
  }
  await verifyModelSelection(value, model);
  if (bindings) return bindings.verifyRoles();
  verifyRoleLinkage({ source, region, fn, includes });
};

async function verifyModelSelection(value, profileSelection) {
  const result = await value(`(()=>{
    const parentSelection={providerId:Zd.zaiIndividualCodingPlan,modelId:"glm-5.4"};
    const profileSelection=${JSON.stringify(profileSelection)};
    const calls=[];
    const resolveSelection=(selection, options)=>{
      calls.push({selection,options});
      return {effectiveSelection:selection};
    };
    const resolve=overrides=>bfi({parentSelection,applyDefaultModelRule:true,resolveSelection,...overrides});
    return {parentSelection,preferred:resolve({}),inherited:resolve({applyDefaultModelRule:false}),
      explicit:resolve({profileSelection}),fallback:resolve({resolveSelection:()=>({selectionIssue:"model-not-found"})}),
      turnOverride:resolve({profileSelection,overrideSelection:{providerId:"turn",modelId:"override"}}),calls};
  })()`);
  const defaultSelection = { providerId: result.parentSelection.providerId, modelId: 'GLM-5.3-Flash' };
  assert.deepEqual(result.preferred, { hasConcreteModel: true, selection: defaultSelection });
  assert.deepEqual(result.inherited, { hasConcreteModel: false, selection: result.parentSelection });
  assert.deepEqual(result.fallback, result.inherited);
  assert.deepEqual(result.explicit, { hasConcreteModel: true, selection: profileSelection });
  assert.deepEqual(result.turnOverride, { hasConcreteModel: true, selection: { providerId: 'turn', modelId: 'override' } });
  assert.deepEqual(result.calls, [
    { selection: defaultSelection, options: { completeMissingReasoningLevel: true } }, { selection: profileSelection },
  ]);
}

function verifyRoleLinkage({ source, region, fn, includes }) {
  includes(source, [
    'W=q?q9n(q):await q4i({logger:h,storageRoot:M,workingDirectory:a',
    'let ia=await e.readSubagentRuntimeConfig(Kn),ml=q9n(ia)',
    'return{activeAgents:DCe([...e.runtimeConfig?.subagents?.profiles??[],...ml.profiles,...Cu]',
    'o.getAgentDefinitions??gci(this.config.subagents?.profiles??[]',
    'k=r(()=>e.getAgentDefinitions?.().activeAgents??b,"getProfiles")',
    'let{profile:M,request:z}=m5n(k(),O)',
  ]);
  includes(fn('hri', 'function '), [
    'allowedTools:v5n(n.profile,e)', 'disallowedTools:n.profile.disallowedTools',
    'permissionMode:n.profile.permissionMode', 'systemPrompt:n.profile.systemPrompt',
  ]);
  includes(region('let u=n9e(n.profile),p=n.profile.injectAgentsMd', 'let Qt=new n2(n.sessionId,'), [
    'bfi({profileSelection:n.profile.modelSelection',
    'applyDefaultModelRule:n.profile.source==="built-in"&&n.profile.inheritParentModel!==!0',
    'he=kTc.call(this,n,ie.snapshot?.tools.map', 'ETc(n,he,ie)',
    'wTc(this.getPlanEnabled()?"plan":this.config.mode,n.permissionMode,n.profile.permissionModeRestrictOnly===!0)',
    'ATc(this.skillPort,n.profile.skills,st)', 'ge=vDt({permissionBroker:this.permissionBroker',
  ]);
  // Role skills restrict both listing and loading, including supporting methods.
  includes(fn('ATc', 'async function zfi('), ['t&&t.length>0?new Set(t):void 0']);
  includes(region('gqn=class{static{r(this,"FilteredSkillPort")', ';r(zfi,'), [
    'o.skills.filter(a=>this.isAllowedSkill(a))', 'await this.resolveAllowedSkillRequestName(t,n)',
    'if(!o)throw new IU(t.name)',
  ]);
  const child = region('let Qt=new n2(n.sessionId,', 'traceContext:n.traceContext});t.add(Qt)');
  includes(child, [
    'modelSelection:Zh(k)', 'subagentContext:{agentPrompt:B??"",...p?{userInstructions:p}:{}}',
    'toolAllowlist:he', 'subagents:{backgroundBashMaxMs:this.config.subagents?.backgroundBashMaxMs,enabled:!1',
    '...ge', 'coordinatorResponsePort:Ofi(', 'executionPort:e.executionPort', '...ie.deps',
  ]);
  includes(fn('$ri', 'var qri='), [
    'e.requestPermission({...n,sessionId:t.parentSessionId,origin:n.origin??yDt(t,n.turnId)},o)',
  ]);
  assert.doesNotMatch(child, /\b(?:hooks|hookRunner|workspaceHookSnapshot|workspaceHookAdmission):/);
}
