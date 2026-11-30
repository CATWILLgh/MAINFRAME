// Called after zcode_current_contract.cjs verifies the complete runtime hash.
// Extracted discovery code only has access to synthetic files and input.
const assert = require('node:assert/strict');
const nodePath = require('node:path').posix;
const vm = require('node:vm');

module.exports = async function verify400Discovery({ source, region, fn, includes }) {
  const home = '/fixture/home';
  const project = '/fixture/project';
  const storage = `${home}/.zcode`;
  const skillPath = `${storage}/skills/mainframe-synthetic/SKILL.md`;
  const commandPath = `${storage}/commands/mainframe-synthetic.md`;
  const rolePath = `${storage}/agents/synthetic-reader.md`;
  const workspaceSkill = `${project}/.agents/skills/workspace-method/SKILL.md`;
  const workspaceCommand = `${project}/.agents/commands/workspace-workflow.md`;
  const projectRole = `${project}/.zcode/agents/workspace-reader.md`;
  const skillBody = 'Exact synthetic skill body\n\n[Reference](references/fixture.md)';
  const commandBody = 'Exact synthetic command body\n\nKeep this paragraph.';
  const roleBody = 'Use the required skill\n\nReturn the synthetic result.';
  const roleDocument = [
    '---', 'name: synthetic-reader', 'description: Synthetic role',
    'model: custom:fixture-provider:fixture-model', 'thoughtLevel: high', 'color: blue',
    'injectAgentsMd: false', 'tools: [Read, Edit, Write, EnterPlanMode]',
    'disallowedTools:', '  - Edit', '  - Write', 'skills: [mainframe-synthetic]',
    '---', roleBody,
  ].join('\n');
  const fileEntries = [
    [`${storage}/AGENTS.md`, 'synthetic user instructions'],
    [`${project}/AGENTS.md`, 'synthetic workspace instructions'],
    [skillPath, `---\nname: mainframe-synthetic\ndescription: Synthetic method\n---\n${skillBody}`],
    [workspaceSkill, '---\nname: workspace-method\ndescription: Workspace method\n---\nWorkspace skill body'],
    [commandPath, `---\ndescription: Synthetic workflow\nargument-hint: task\nskills: [mainframe-synthetic]\n---\n${commandBody}`],
    [workspaceCommand, 'Workspace command body'],
    [rolePath, roleDocument],
    [projectRole, roleDocument.replace('name: synthetic-reader', 'name: workspace-reader')],
    [`${storage}/v2/agents-state.json`, '{}'],
  ];
  const context = vm.createContext({ Buffer, nodePath, home, project, storage, fileEntries,
    skillPath, commandPath, rolePath }, { codeGeneration: { strings: false, wasm: false } });
  const run = code => vm.runInContext(code, context, { timeout: 1000 });
  const value = async code => JSON.parse(await run(`(async()=>JSON.stringify((await (${code}))??null))()`));

  run(`
    const r=value=>value;
    const files=new Map(fileEntries), dirs=new Set([project+"/.git"]);
    for (const file of files.keys()) {
      for (let dir=nodePath.dirname(file); dir!=="/"; dir=nodePath.dirname(dir)) dirs.add(dir);
    }
    const entry=path=>({name:nodePath.basename(path),size:Buffer.byteLength(files.get(path)??""),
      isFile:()=>files.has(path),isDirectory:()=>dirs.has(path),isSymbolicLink:()=>false});
    const missing=path=>Object.assign(new Error("Missing fixture path"),{code:"ENOENT",path});
    const stat=async path=>{
      if (!files.has(path)&&!dirs.has(path)) throw missing(path);
      return entry(path);
    };
    const fixtureFs={stat,lstat:stat,realpath:async path=>{await stat(path);return path;},
      readFile:async(path,encoding)=>{
        if (!files.has(path)) throw missing(path);
        return encoding?files.get(path):Buffer.from(files.get(path));
      },
      readdir:async path=>{
        if (!dirs.has(path)) throw missing(path);
        return [...dirs,...files.keys()].filter(child=>nodePath.dirname(child)===path).map(entry);
      }};
    const fixtureHome={homedir:()=>home};

    const Yko=fixtureHome,a6=nodePath,s6={existsSync:path=>files.has(path)};
    const ${region('Xko="config.json",Qko=', ';r(fp,')};
    ${fn('fp', 'function Jwa(')}
    ${fn('c6', 'function nxo(')}

    const eae=fixtureFs,Qse=fixtureFs,Qve=fixtureHome,ny=nodePath,wC=nodePath,b7s=".git";
    const q7s=["AGENTS.md"],W7s=100*1024,eqs=new Set(["ENOENT","EISDIR","ENOTDIR"]),Rdt="user_instructions_read_failed";
    async ${fn('ibn', 'async function Tmt(')}
    async ${fn('w7s', 'async function k7s(')}
    ${fn('ebe', 'async function V7s(')}
    ${region('async function V7s(', 'var eae,')}
    const ${region('cbn=class{', ';r(ebe,')};

    const zxo=fixtureFs,dAn=fixtureHome,Ex=nodePath;
    const ${region('Gka=".git",Bxo=', ';r(Vvt,')};
    ${region('async function Vvt(', 'var zxo,')}
    const nke=fixtureFs,mAn=nodePath;
    const ${region('Wye="SKILL.md",', ';r(m4e,')};
    ${fn('m4e', 'var Wye,')}
    ${region('async function _Y(', 'var nke,')}
    const u6=fixtureFs,QE=nodePath;
    ${fn('rke', 'var u6,')}
    const ${region('txa=1024,nxa=', ';r(rke,')};
    const ${region('Z8=class extends Error', '});function wpt(')};
    ${fn('lpi', 'function nyc(')}

    const Gxo=fixtureFs,Jxo=fixtureHome,Ax=nodePath;
    const ${region('Vxo="commands",gxa=', ';r(Kxo,')};
    ${region('async function Kxo(', 'var Gxo,')}
    const d6=fixtureFs,mW=nodePath;
    ${fn('nTo', 'var d6,')}
    const ${region('eTo=".md",xxa=', ';r(nTo,')};
    // Config and plugin preparation are inert in this probe. Command lookup and expansion are native.
    let commandOverrides={};
    const kOi=nodePath,eI=async()=>({config:{commandOverrides}}),w_=async()=>({commandRoots:[]});
    ${fn('see', 'var mWe=')}
    ${region('async function M4t(', 'var kOi,')}
    const yj=[];
    const ${region('D8c=["compress","plan"],M8c=', ';r(N8c,')};
    ${fn('N8c', 'var IOi,')}
    const ${region('L8c=/not found/i,F8c=', ';r(COi,')};
    ${region('async function COi(', 'var L8c,')}
    const ${region('$Bs=/\\$(\\d+)/g,N5r=', ';r(wpt,')};
    ${fn('wpt', 'var $Bs,')}

    const ${region('pLe="custom:"', ';r(xst,')};
    ${fn('xst', 'var pLe,')}
    ${fn('_E', 'var qc,')}
    const ${region('Nks=new Set(', ';r(lie,')};
    ${fn('lie', 'function UIr(')}
    ${fn('m6r', 'var v6r=')}
    const ${region('bFs=new Set(', ';r(ise,')};
    ${fn('ise', 'var bFs,')}
    ${fn('Kan', 'var Ist=')}
    ${fn('Lpn', 'var Npn,')}
    ${fn('Xpi', 'function P$n(')}
    // Record the two migration boundaries without exposing any filesystem writes.
    const migrations=[],V2=nodePath,jWe=fixtureFs;
    const ecn=async path=>{migrations.push(path);return{failures:[]};};
    const Qan=async path=>{migrations.push(path);};
    const _Le=()=>({}),qc={safeParse:()=>({success:false})};
    ${region('async function NOi(', 'function LOi(')}
    ${fn('J8c', 'function K8c(')}
    ${region('async function Z8c(', 'var MOi,')}

    const ZS="ToolSearch",KN="LocalToolSearch",p9="EnterPlanMode",a_="ExitPlanMode";
    const ${region('Qic=[p9,a_]', ';r(p8n,')};
    const RMn="Agent",Sxe="Task",${region('Wja=new Set([RMn,Sxe])', ',Vja=')};
    const ${region('wj="RespondToCoordinator"', ',D8s=')},vV="Explore";
    ${fn('Qze', 'var Xxe=')}
    ${fn('p8n', 'var Qic,')}
    ${fn('T7e', 'function EIe(')}
    ${fn('y8n', 'async function ')}
    ${fn('kP', 'function hze(')}
    ${fn('Kfc', 'async function Xfc(')}
    ${fn('kg', 'var n5=')}
    ${fn('xsi', 'var Nfc,')}
  `);

  const instructions = await value(`ebe({env:{HOME:home}}).resolveContextSources({workingDirectory:project+"/sub",
    userInstructions:{},envInfo:{},projectContext:{},currentDate:"2026-01-01"})`);
  assert.deepEqual(instructions.diagnostics, []);
  assert.equal(instructions.userInstructions.content, 'synthetic user instructions\n\nsynthetic workspace instructions');
  assert.deepEqual(instructions.userInstructions.sources.map(entry => [entry.scope, entry.filePath]), [
    ['user', `${storage}/AGENTS.md`], ['workspace', `${project}/AGENTS.md`],
  ]);
  assert.equal(await value('c6()'), `${storage}/cli/config.json`);
  assert.deepEqual(await value('Hwe()'), { config: {}, diagnostics: [], path: `${storage}/cli/config.json`, loaded: false });

  for (const [component, resolver] of [['skills', 'Vvt'], ['commands', 'Kxo']]) {
    const roots = await value(`${resolver}(project,{homeDirectory:home})`);
    assert.deepEqual(roots.map(({ path, scope, source }) => [path, scope, source]), [
      [`${home}/.zcode/${component}`, 'user', 'zcode'], [`${home}/.agents/${component}`, 'user', 'agents'],
      [`${project}/.zcode/${component}`, 'project', 'zcode'], [`${project}/.agents/${component}`, 'project', 'agents'],
    ]);
  }

  const skill = await value(`(async()=>{
    const snapshot=await rke({homeDirectory:home}).discoverSkills({workingDirectory:project});
    const port=lpi({getSnapshot:()=>snapshot});
    return port.loadSkill({workingDirectory:project,name:"mainframe-synthetic"});
  })()`);
  assert.equal(skill.content, skillBody);
  assert.equal(skill.baseDirectory, nodePath.dirname(skillPath));
  assert.equal(skill.metadata.path, skillPath);
  assert.equal(skill.metadata.description, 'Synthetic method');
  assert.equal(skill.truncated, false);
  const disabledSkills = await value('rke({homeDirectory:home,disabledPaths:[skillPath]}).discoverSkills({workingDirectory:project})');
  assert.deepEqual(disabledSkills.diagnostics, []);
  assert.deepEqual(disabledSkills.skills.map(entry => entry.path), [workspaceSkill]);
  await assert.rejects(value('rke({homeDirectory:home,disabledPaths:[skillPath]}).loadSkill({workingDirectory:project,name:"mainframe-synthetic"})'), /Skill not found/);

  const command = await value('M4t({homeDirectory:home,workingDirectory:project,name:"mainframe-synthetic"})');
  assert.equal(command.content, commandBody);
  assert.equal(command.metadata.path, commandPath);
  assert.equal(command.metadata.argumentHint, 'task');
  assert.deepEqual(command.metadata.skills, ['mainframe-synthetic']);
  const args = { homeDirectory: home, workingDirectory: project };
  const resolveCommand = input => value(`COi(${JSON.stringify(input)},${JSON.stringify(args)})`);
  const expectedPrompt = [
    'Run custom command /mainframe-synthetic.', 'Command source: user/zcode.',
    'Required skills: `mainframe-synthetic`.', 'Before following the command body, call the Skill tool for `mainframe-synthetic`.',
    '', commandBody,
  ].join('\n');
  assert.equal(await resolveCommand('/mainframe-synthetic'), expectedPrompt);
  assert.equal(await resolveCommand('/mainframe-synthetic sample task'), `${expectedPrompt}\n\nUser arguments:\nsample task`);
  assert.equal(await resolveCommand('Please run /mainframe-synthetic'), null);
  run('commandOverrides={[commandPath]:{enable:false}}');
  assert.equal(await resolveCommand('/mainframe-synthetic'), null);
  assert.equal(await resolveCommand('/workspace-workflow'),
    'Run custom command /workspace-workflow.\nCommand source: project/agents.\n\nWorkspace command body');

  const role = await value(`(async()=>{
    const outcome=await NOi({storageRoot:storage,workingDirectory:project});
    const profile=outcome.profiles.find(p=>p.path===rolePath);
    const allowedTools=y8n(profile,{});
    const config={toolDisallowlist:["Blocked"],toolAllowlist:["mcp__tools__get"]};
    const runtime={config,getTools:()=>["Read","Edit","Write","Skill","Agent","Task","Blocked","ExitPlanMode"].map(name=>({name}))};
    const filters={explicit:Kfc.call(runtime,{allowedTools,disallowedTools:profile.disallowedTools},[]),
      wildcard:Kfc.call(runtime,{allowedTools:["*"],disallowedTools:profile.disallowedTools},["mcp__tools__get","mcp__tools__other"])};
    const selection=xsi({profileSelection:profile.modelSelection,parentSelection:{providerId:"parent",modelId:"parent"}});
    files.set(storage+"/v2/agents-state.json",JSON.stringify({disabledAgentIds:["user:user:synthetic-reader"]}));
    const disabled=await NOi({storageRoot:storage,workingDirectory:project});
    return {outcome,profile,allowedTools,filters,selection,migrations,disabled};
  })()`);
  assert.deepEqual(role.outcome.diagnostics, []);
  assert.deepEqual(role.outcome.profiles.map(entry => [entry.source, entry.path]), [['user', rolePath], ['project', projectRole]]);
  assert.deepEqual(role.migrations, [`${storage}/agents`, `${storage}/v2/agents-state.json`, `${storage}/agents`, `${storage}/v2/agents-state.json`]);
  assert.deepEqual(role.disabled.profiles.map(entry => entry.path), [projectRole]);
  assert.equal(role.profile.systemPrompt, roleBody);
  const selection = { providerId: 'fixture-provider', modelId: 'fixture-model', options: { reasoningLevel: 'high' } };
  assert.deepEqual(role.profile.modelSelection, selection);
  assert.deepEqual(role.selection, { hasConcreteModel: true, selection });
  assert.equal(role.profile.color, 'blue');
  assert.equal(role.profile.injectAgentsMd, false);
  assert.deepEqual(role.profile.disallowedTools, ['Edit', 'Write']);
  assert.deepEqual(role.allowedTools, ['Read', 'Skill']);
  assert.deepEqual(role.filters.explicit, ['Read', 'Skill', 'RespondToCoordinator']);
  assert.deepEqual(role.filters.wildcard, ['Read', 'Skill', 'mcp__tools__get', 'RespondToCoordinator']);

  includes(region('function Axo(', 'async function eI('), ['Hwe(e.userConfigPath)']);
  includes(fn('iyc', 'var api,'), ['c.skillOverrides??{}', 'R.enable===!1',
    'k=await Vvt(e.workingDirectory,b)', 'new W3e(b).discoverSkills({workingDirectory:e.workingDirectory,roots:k})']);
  includes(source, ['lpi(u)', 'contextSourcePort:e.contextSourcePort??ebe({env:e.env})',
    'j=u.config.features.skill&&u.config.skills.enabled&&!e.skillPort?Zpi(',
    'skillPort:u.config.features.skill&&u.config.skills.enabled?e.skillPort??ut:void 0',
    'await COi(Xr,{additionalDirectories:e.additionalDirectories',
    'await NOi({logger:h,storageRoot:L,workingDirectory:a', 'subagentProfiles:lt,storageRoot:L']);
  includes(fn('jZo', 'function gsc('), ['allowedTools:y8n(n.profile,e)', 'disallowedTools:n.profile.disallowedTools', 'systemPrompt:n.profile.systemPrompt']);
  const child = region('let c=T7e(n.profile),u=n.profile.injectAgentsMd', 'traceContext:n.traceContext});t.add(ut)');
  includes(child, ['n.profile.injectAgentsMd!==!1?this.contextSourceSnapshot?.userInstructions:void 0',
    'xsi({profileSelection:n.profile.modelSelection', 'Kfc.call(this,n,',
    'modelSelection:kg(b)', 'subagentContext:{agentPrompt:$??"",...u?{userInstructions:u}:{}}', 'toolAllowlist:ie']);
};
