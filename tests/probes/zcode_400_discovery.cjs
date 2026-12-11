// Called after zcode_current_contract.cjs verifies the complete runtime hash.
// Extracted discovery code only has access to synthetic files and input.
const assert = require('node:assert/strict');
const nodePath = require('node:path').posix;
const vm = require('node:vm');

module.exports = async function verifyZCode4Discovery({ source, slice, names, fragments, includes, hasBuiltInModelDefault }) {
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

    const ${names.configHome}=fixtureHome,${names.configPath}=nodePath,${names.configFs}={existsSync:path=>files.has(path)};
    const ${slice('configPaths')};
    ${slice('readConfig')}
    ${slice('configPath')}

    const ${names.instructionFs}=fixtureFs,${names.gitProbeFs}=fixtureFs,${names.instructionHome}=fixtureHome,${names.instructionPath}=nodePath,${names.gitProbePath}=nodePath,${names.gitDirectory}=".git";
    const ${names.instructionNames}=["AGENTS.md"],${names.maxInstructions}=100*1024,${names.missingInstructionErrors}=new Set(["ENOENT","EISDIR","ENOTDIR"]),${names.instructionReadError}="user_instructions_read_failed";
    async ${slice('findGitRoot')}
    async ${slice('hasGitEntry')}
    ${slice('createContextSource')}
    ${slice('userInstructions')}
    const ${slice('contextSourceClass')};

    const ${names.skillRootFs}=fixtureFs,${names.skillRootHome}=fixtureHome,${names.skillRootPath}=nodePath;
    const ${slice('skillRootConstants')};
    ${slice('skillRoots')}
    const ${names.skillWalkerFs}=fixtureFs,${names.skillWalkerPath}=nodePath;
    const ${slice('skillWalkerConstants')};
    ${slice('skillWalkerFilter')}
    ${slice('skillFiles')}
    const ${names.skillFs}=fixtureFs,${names.skillPath}=nodePath;
    ${slice('createSkillAdapter')}
    const ${slice('skillAdapterClass')};
    const ${slice('skillNotFound')};
    ${slice('catalogSkillPort')}

    const ${names.commandRootFs}=fixtureFs,${names.commandRootHome}=fixtureHome,${names.commandRootPath}=nodePath;
    const ${slice('commandRootConstants')};
    ${slice('commandRoots')}
    const ${names.commandFs}=fixtureFs,${names.commandPath}=nodePath;
    ${slice('createCommandAdapter')}
    const ${slice('commandAdapterClass')};
    // Config and plugin preparation are inert in this probe. Command lookup and expansion are native.
    let commandOverrides={};
    const ${names.commandLookupPath}=nodePath,${names.loadCommandConfig}=async()=>({config:{commandOverrides}}),${names.prepareCommandPlugins}=async()=>({commandRoots:[]});
    ${slice('disabledPaths')}
    ${slice('commandLoad')}
    const ${names.builtInSlashCommands}=[];
    const ${slice('slashCommandNames')};
    ${slice('slashCommandName')}
    const ${slice('slashCommandPattern')};
    ${slice('slashCommandResolver')}
    const ${slice('commandExpansionConstants')};
    ${slice('commandExpansion')}

    const ${slice('customModelPrefix')};
    ${slice('customModelDecode')}
    ${slice('modelPickerParse')}
    const ${slice('legacyModels')};
    ${slice('roleModelParse')}
    ${slice('frontmatter')}
    const ${slice('roleEnums')};
    ${slice('roleParse')}
    ${slice('roleStateId')}
    ${slice('roleRuntimeProfiles')}
    ${slice('runtimeRoleConfig')}
    // Record the two migration boundaries without exposing any filesystem writes.
    const migrations=[],${names.rolePath}=nodePath,${names.roleFs}=fixtureFs;
    const ${names.migrateRoles}=async path=>{migrations.push(path);return{failures:[]};};
    const ${names.migrateRoleState}=async path=>{migrations.push(path);};
    const ${names.parsePluginOverrides}=()=>({}),${names.modelSchema}={safeParse:()=>({success:false})};
    ${slice('roleLoad')}
    ${slice('isRoleStateRecord')}
    ${slice('roleStateReader')}

    const ${names.toolSearch}="ToolSearch",${names.localToolSearch}="LocalToolSearch",${names.enterPlanMode}="EnterPlanMode",${names.exitPlanMode}="ExitPlanMode";
    const ${slice('childPlanTools')};
    const ${names.agentTool}="Agent",${names.taskTool}="Task",${slice('childAgentTools')};
    const ${slice('coordinatorTool')},${names.exploreRole}="Explore";
    ${slice('toolNameAlias')}
    ${slice('childToolDisallowRules')}
    ${slice('isExploreRole')}
    ${slice('roleAllowedTools')}
    ${slice('isAgentTool')}
    ${slice('childToolAllowlist')}
    ${slice('cloneModel')}
    ${slice('childModel')}
    const createContextSource = ${names.createContextSource},
      defaultConfigPath = ${names.defaultConfigPath},
      loadFileConfig = ${names.loadFileConfig},
      resolveSkillRoots = ${names.resolveSkillRoots},
      resolveCommandRoots = ${names.resolveCommandRoots},
      createSkillAdapter = ${names.createSkillAdapter},
      createCatalogSkillPort = ${names.createCatalogSkillPort},
      loadCustomCommand = ${names.loadCustomCommand},
      resolveSlashCommand = ${names.resolveSlashCommand},
      loadRoleProfiles = ${names.loadRoleProfiles},
      resolveRoleTools = ${names.resolveRoleTools},
      resolveChildTools = ${names.resolveChildTools},
      resolveChildModel = ${names.resolveChildModel};
  `);
  // Keep the native decision and constructor argument. The fixture constructor
  // observes that argument without opening a session or running a model.
  run(`
    ${slice('turnModelSelection')}
    const ${names.childRuntimeClass}=class {
      constructor(_id, {modelSelection}) { this.modelSelection=modelSelection; }
    };
    function constructChildModel(n, o, e) {
      const ${names.childExecutionState}={};
      ${slice('childModelDecision')};
      ${slice('childRuntimeModel')}});
      return ${names.childRuntime}.modelSelection;
    }
  `);
  if (hasBuiltInModelDefault) {
    run(`
      ${slice('parseBuiltInInherit')}
      const ${slice('builtInRoleNames')};
      ${slice('defaultChildModel')}
      ${slice('normalizeOfficialModel')}
      const ${slice('officialModelNames')};
      const ${slice('codingPlanAccounts')};
      const ${slice('childModelRuleConstants')};
      const selectionFixture = [Kd.zaiIndividualCodingPlan, nEr[0], nEr[2]];
      const tqe="general-purpose", fUn=()=>"";
      ${slice('builtInExploreProfile')}
      ${slice('normalizeBuiltInProfiles')}
      ${slice('initialProfileReader')}
      ${slice('runtimeRoleOutcome')}
      function readInitialProfiles(W, options) {
        const e={${slice('startupModelArguments')}},o={runtimeConfig:{subagents:options}};
        const j=o.runtimeConfig?.subagents?.builtInModelSelectionOverrides??{};
        const subagents={${slice('initialRuntimeModelConfig')}};
        return gri(W.profiles,subagents)().activeAgents;
      }
      function readRefreshedProfiles(loaded, options) {
        const ml=H7n({kind:"ready",...loaded}),e={runtimeConfig:{subagents:options}},Iu=[];
        ${slice('refreshedProfiles')}
      }
    `);
  }

  const instructions = await value(`createContextSource({env:{HOME:home}}).resolveContextSources({workingDirectory:project+"/sub",
    userInstructions:{},envInfo:{},projectContext:{},currentDate:"2026-01-01"})`);
  assert.deepEqual(instructions.diagnostics, []);
  assert.equal(instructions.userInstructions.content, 'synthetic user instructions\n\nsynthetic workspace instructions');
  assert.deepEqual(instructions.userInstructions.sources.map(entry => [entry.scope, entry.filePath]), [
    ['user', `${storage}/AGENTS.md`], ['workspace', `${project}/AGENTS.md`],
  ]);
  assert.equal(await value('defaultConfigPath()'), `${storage}/cli/config.json`);
  assert.deepEqual(await value('loadFileConfig()'), { config: {}, diagnostics: [], path: `${storage}/cli/config.json`, loaded: false });

  for (const [component, resolver] of [['skills', 'resolveSkillRoots'], ['commands', 'resolveCommandRoots']]) {
    const roots = await value(`${resolver}(project,{homeDirectory:home})`);
    assert.deepEqual(roots.map(({ path, scope, source }) => [path, scope, source]), [
      [`${home}/.zcode/${component}`, 'user', 'zcode'], [`${home}/.agents/${component}`, 'user', 'agents'],
      [`${project}/.zcode/${component}`, 'project', 'zcode'], [`${project}/.agents/${component}`, 'project', 'agents'],
    ]);
  }

  const skill = await value(`(async()=>{
    const snapshot=await createSkillAdapter({homeDirectory:home}).discoverSkills({workingDirectory:project});
    const port=createCatalogSkillPort({getSnapshot:()=>snapshot});
    return port.loadSkill({workingDirectory:project,name:"mainframe-synthetic"});
  })()`);
  assert.equal(skill.content, skillBody);
  assert.equal(skill.baseDirectory, nodePath.dirname(skillPath));
  assert.equal(skill.metadata.path, skillPath);
  assert.equal(skill.metadata.description, 'Synthetic method');
  assert.equal(skill.truncated, false);
  const disabledSkills = await value('createSkillAdapter({homeDirectory:home,disabledPaths:[skillPath]}).discoverSkills({workingDirectory:project})');
  assert.deepEqual(disabledSkills.diagnostics, []);
  assert.deepEqual(disabledSkills.skills.map(entry => entry.path), [workspaceSkill]);
  await assert.rejects(value('createSkillAdapter({homeDirectory:home,disabledPaths:[skillPath]}).loadSkill({workingDirectory:project,name:"mainframe-synthetic"})'), /Skill not found/);

  const command = await value('loadCustomCommand({homeDirectory:home,workingDirectory:project,name:"mainframe-synthetic"})');
  assert.equal(command.content, commandBody);
  assert.equal(command.metadata.path, commandPath);
  assert.equal(command.metadata.argumentHint, 'task');
  assert.deepEqual(command.metadata.skills, ['mainframe-synthetic']);
  const args = { homeDirectory: home, workingDirectory: project };
  const resolveCommand = input => value(`resolveSlashCommand(${JSON.stringify(input)},${JSON.stringify(args)})`);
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
    const outcome=await loadRoleProfiles({storageRoot:storage,workingDirectory:project});
    const profile=outcome.profiles.find(p=>p.path===rolePath);
    const allowedTools=resolveRoleTools(profile,{});
    const config={toolDisallowlist:["Blocked"],toolAllowlist:["mcp__tools__get"]};
    const runtime={config,getTools:()=>["Read","Edit","Write","Skill","Agent","Task","Blocked","ExitPlanMode"].map(name=>({name}))};
    const filters={explicit:resolveChildTools.call(runtime,{allowedTools,disallowedTools:profile.disallowedTools},[]),
      wildcard:resolveChildTools.call(runtime,{allowedTools:["*"],disallowedTools:profile.disallowedTools},["mcp__tools__get","mcp__tools__other"])};
    const selection=resolveChildModel({profileSelection:profile.modelSelection,parentSelection:{providerId:"parent",modelId:"parent"}});
    files.set(storage+"/v2/agents-state.json",JSON.stringify({disabledAgentIds:["user:user:synthetic-reader"]}));
    const disabled=await loadRoleProfiles({storageRoot:storage,workingDirectory:project});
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

  await verifyChildModelSelection(value, hasBuiltInModelDefault, selection);
  includes(slice('configSources'), fragments('configSources'));
  includes(slice('skillCatalog'), fragments('skillCatalog'));
  includes(source, fragments('discoveryStartup'));
  includes(slice('runChild'), fragments('runChild'));
  const child = slice('childProfile');
  includes(child, fragments('childProfile'));
  if (hasBuiltInModelDefault) {
    includes(slice('childFactory'), fragments('builtInModelPolicy'));
    includes(slice('appModelConfig'), fragments('appModelConfig'));
    includes(slice('runtimeAgentDefinitions'), fragments('runtimeAgentDefinitions'));
    includes(slice('dispatchProfileSource'), fragments('dispatchProfileSource'));
  }
};

async function selectionModels(value, hasBuiltInModelDefault) {
  // The pinned build defines the eligible provider and catalog. Use distinct
  // entries to test selection, normalization and fallback without a live model.
  const [providerId, parentId, defaultId] = hasBuiltInModelDefault
    ? await value('selectionFixture')
    : ['fixture-parent-provider', 'parent-model', 'default-model'];
  for (const id of [providerId, parentId, defaultId]) assert.match(id, /\S/);
  assert.notEqual(parentId.toLowerCase(), defaultId.toLowerCase());
  return {
    parentSelection: { providerId, modelId: parentId.toLowerCase() },
    builtInDefault: { providerId, modelId: defaultId },
  };
}

async function verifyChildModelSelection(value, hasBuiltInModelDefault, profileSelection) {
  const { parentSelection, builtInDefault } = await selectionModels(value, hasBuiltInModelDefault);
  const defaultLookup = [{ selection: builtInDefault, options: { completeMissingReasoningLevel: true } }];
  const parent = { result: parentSelection, calls: [] };
  const activeTurn = { providerId: 'fixture-turn-provider', modelId: 'active-turn', options: { reasoningLevel: 'low' } };
  // An override that accidentally inherits the parent provider must fail.
  assert.equal(new Set([parentSelection.providerId, profileSelection.providerId, activeTurn.providerId]).size, 3);
  const resolve = (profileSource, roleName, options = {}) => value(`(async() => {
    const calls=[], input=${JSON.stringify({ parentSelection, profileSource, roleName, ...options })};
    let profile={name:input.roleName,source:"built-in",modelSelection:input.profileSelection};
    if (input.profileSource !== "legacy") {
      files.set(storage+"/v2/agents-state.json", JSON.stringify({
        builtInModelInheritParent: input.inherit ? [input.roleName] : [],
      }));
      const loaded=await loadRoleProfiles({storageRoot:storage,workingDirectory:project});
      const options={builtInModelSelectionOverrides:{[input.roleName]:input.profileSelection}};
      const profiles=input.profileSource === "initial" ? readInitialProfiles(loaded, options) : readRefreshedProfiles(loaded, options).activeAgents;
      profile=profiles.find(candidate=>candidate.name===input.roleName);
    }
    const result=constructChildModel.call({getSessionModelSelection:()=>input.parentSelection},
      {sessionId:"fixture-child",profile}, {model:input.activeTurn}, {
        resolveEffectiveModelSelection(selection, options) {
          calls.push({selection,options});
          return input.unavailable ? {selectionIssue:"model-not-found"} :
            {effectiveSelection:input.providerSelection??selection};
        },
      });
    return {result,calls};
  })()`);
  const defaultWithEffort = { ...builtInDefault, options: { reasoningLevel: 'high' } };
  const explicit = { result: profileSelection, calls: [{ selection: profileSelection }] };
  const commonCases = [
    ['explicit profile model', { profileSelection }, explicit],
    ['parent inheritance', { inherit: true }, parent],
    ['active turn model', { activeTurn }, { result: activeTurn, calls: [] }],
  ];
  const paths = hasBuiltInModelDefault ? {
    profiles: [
      ['initial', 'general-purpose'], ['initial', 'Explore'],
      ['refreshed', 'general-purpose'], ['refreshed', 'Explore'],
    ],
    cases: [
      ['default', {}, { result: builtInDefault, calls: defaultLookup }],
      ['fallback when the default is unavailable', { unavailable: true }, { ...parent, calls: defaultLookup }],
      ['provider-selected configuration', { providerSelection: defaultWithEffort }, { result: defaultWithEffort, calls: defaultLookup }],
      ['explicit override with inherited setting', { inherit: true, profileSelection }, explicit],
      ...commonCases,
    ],
  } : {
    profiles: [['legacy', 'general-purpose'], ['legacy', 'Explore']],
    cases: [['default', {}, parent], ...commonCases],
  };
  for (const [source, role] of paths.profiles) {
    for (const [label, options, expected] of paths.cases) {
      assert.deepEqual(await resolve(source, role, options), expected, `${source} ${role} ${label}`);
    }
  }
}
