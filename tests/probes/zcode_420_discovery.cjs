// The parent probe verifies the complete bundle hash before extracting source.
// The extracted readers use fixture files and inert config and plugin ports.
const assert = require('node:assert/strict');
const nodePath = require('node:path').posix;
const vm = require('node:vm');

module.exports = async function verifyZCode42Discovery({ bindings, source, region, fn, includes, payload }) {
  const home = '/fixture/home';
  const project = '/fixture/project';
  const cwd = `${project}/nested`;
  const storage = `${home}/.zcode`;
  const userRule = `${storage}/AGENTS.md`;
  const projectRule = `${project}/AGENTS.md`;
  const skillName = 'mainframe-synthetic';
  const skillPath = `${storage}/skills/${skillName}/SKILL.md`;
  const workspaceSkill = `${project}/.agents/skills/workspace-method/SKILL.md`;
  const commandPath = `${storage}/commands/${skillName}.md`;
  const workspaceCommand = `${project}/.agents/commands/${skillName}.md`;
  const userInstructions = 'Preserve the synthetic global rule.';
  const workspaceInstructions = 'Apply the synthetic project rule.';
  const skillBody = 'Exact synthetic skill body\n\n[Reference](references/fixture.md)';
  const commandBody = 'Exact synthetic command body\n\nKeep this paragraph.';
  const fileEntries = [
    [userRule, userInstructions],
    [projectRule, workspaceInstructions],
    [skillPath, `---\nname: ${skillName}\ndescription: Synthetic method\n---\n${skillBody}`],
    [workspaceSkill, '---\nname: workspace-method\ndescription: Workspace method\n---\nWorkspace skill body'],
    [commandPath, `---\ndescription: Synthetic workflow\nargument-hint: task\nskills: [${skillName}]\n---\n${commandBody}`],
    [workspaceCommand, 'Workspace command body'],
  ];
  const context = vm.createContext({ Buffer, nodePath, home, project, cwd, fileEntries,
    skillName, skillPath, commandPath }, { codeGeneration: { strings: false, wasm: false } });
  const run = code => vm.runInContext(code, context, { timeout: 1000 });
  const value = async code => JSON.parse(await run(`(async()=>JSON.stringify(await (${code})??null))()`));

  run(`
    const r=value=>value;
    const files=new Map(fileEntries), dirs=new Set([project+"/.git",cwd]);
    for (const file of files.keys()) {
      for (let dir=nodePath.dirname(file); dir!=="/"; dir=nodePath.dirname(dir)) dirs.add(dir);
    }
    const missing=path=>Object.assign(new Error("Missing fixture path"),{code:"ENOENT",path});
    const entry=path=>({name:nodePath.basename(path),size:Buffer.byteLength(files.get(path)??""),
      isFile:()=>files.has(path),isDirectory:()=>dirs.has(path),isSymbolicLink:()=>false});
    const stat=async path=>{
      if (!files.has(path)&&!dirs.has(path)) throw missing(path);
      return entry(path);
    };
    const fs={stat,lstat:stat,realpath:async path=>{await stat(path);return path;},
      readFile:async(path,encoding)=>{
        if (!files.has(path)) throw missing(path);
        return encoding?files.get(path):Buffer.from(files.get(path));
      },
      readdir:async path=>{
        if (!dirs.has(path)) throw missing(path);
        return [...dirs,...files.keys()].filter(child=>nodePath.dirname(child)===path).map(entry);
      }};
    const os={homedir:()=>home};
  `);
  run(bindings?.discovery ?? `
    const NC=nodePath,qae=fs,IKs=".git",Wae=fs,Ybe=os,uy=nodePath,_ft="user_instructions_read_failed";
    const ${region('XKs=["AGENTS.md"]', ',Iwn=')},${region('lZs=new Set(["ENOENT","EISDIR","ENOTDIR"])', ';r(CXr,')};
    const ${region('Iwn=class{', ';r(Xbe,')};
    async ${fn('kwn','async function ggt(')}
    async ${fn('CKs','async function EKs(')}
    ${fn('Xbe','async function cZs(')}
    async ${fn('IXr','async function UU(')}

    const dRo=fs,lOn=os,jx=nodePath,${region('n2a=".git"', ';r(WSt,')};
    async ${fn('WSt','var dRo,')}
    const ${region('$ve="SKILL.md"', ';r(Eje,')};
    ${fn('Eje','var $ve,')}
    const oxe=fs,VSt=nodePath;
    async ${fn('fX','var oxe,')}
    const LB=fs,hA=nodePath,${region('pOn=1024',';r(ixe,')};
    const ${region('IU=class extends Error','});function pmt(')};
    ${fn('ixe','var LB,')}
    ${fn('myi','function OAc(')}

    const _Ro=fs,yRo=os,Bx=nodePath,${region('hRo="commands"', ';r(vRo,')};
    async ${fn('vRo','var _Ro,')}
    const FB=fs,JW=nodePath,${region('xRo=".md"', ';r(IRo,')};
    ${fn('IRo','var FB,JW,')}
    let commandOverrides={};
    const P4i=nodePath,dI=async()=>({config:{commandOverrides}}),P_=async()=>({commandRoots:[]});
    ${fn('Yee','var JVe=')}
    async ${fn('NBt','var P4i,')}
    ${fn('pmt','var Yqs,b9r,')}
    const ${region('Yqs=/\\$(\\d+)/g',';r(pmt,')};
    const dKc=new Set(["init"]),${region('fKc=/not found/i',';r(N4i,')};
    ${fn('pKc','var M4i,')}
    async ${fn('N4i','var fKc,')}
  `);

  const resolveRules = workingDirectory => value(`Xbe({env:{HOME:home}}).resolveContextSources({
    workingDirectory:${JSON.stringify(workingDirectory)},userInstructions:{},envInfo:{},
    projectContext:{},currentDate:"2026-01-01"
  })`);
  const instructions = await resolveRules(cwd);
  assert.deepEqual(instructions.diagnostics, []);
  const rules = instructions.userInstructions;
  assert.deepEqual(rules.sources.map(({ scope, filePath, content }) => [scope, filePath, content]), [
    ['user', userRule, userInstructions], ['workspace', projectRule, workspaceInstructions],
  ]);
  assert.equal(rules.content, `${userInstructions}\n\n${workspaceInstructions}`);
  assert.equal(rules.truncated, false);
  const globalOnly = await resolveRules('/fixture/unrelated');
  assert.deepEqual(globalOnly.userInstructions.sources.map(({ filePath }) => filePath), [userRule]);

  const catalog = await value('ixe({homeDirectory:home}).discoverSkills({workingDirectory:cwd})');
  assert.deepEqual(catalog.skills.map(({ name, path, scope, source }) => [name, path, scope, source]), [
    [skillName, skillPath, 'user', 'zcode'], ['workspace-method', workspaceSkill, 'project', 'agents'],
  ]);
  const skill = await value(`(async()=>{
    const snapshot=await ixe({homeDirectory:home}).discoverSkills({workingDirectory:cwd});
    const port=myi({getSnapshot:()=>snapshot,flush:async()=>{}});
    return port.loadSkill({name:skillName,workingDirectory:cwd});
  })()`);
  assert.equal(skill.content, skillBody);
  assert.equal(skill.baseDirectory, nodePath.dirname(skillPath));
  assert.equal(skill.metadata.path, skillPath);
  assert.equal(skill.metadata.description, 'Synthetic method');
  assert.equal(skill.metadata.safeToAutoLoad, true);
  assert.equal(skill.truncated, false);
  const disabled = await value('ixe({homeDirectory:home,disabledPaths:[skillPath]}).discoverSkills({workingDirectory:cwd})');
  assert.deepEqual(disabled.skills.map(entry => entry.path), [workspaceSkill]);
  await assert.rejects(value('ixe({homeDirectory:home,disabledPaths:[skillPath]}).loadSkill({workingDirectory:cwd,name:skillName})'), /Skill not found/);

  const commands = await value('NBt({homeDirectory:home,workingDirectory:cwd})');
  assert.deepEqual(commands.commands.map(({ name, path, scope, source }) => [name, path, scope, source]), [
    [skillName, commandPath, 'user', 'zcode'],
  ]);
  assert.ok(commands.diagnostics.some(item => item.code === 'custom_command_duplicate_name' && item.path === workspaceCommand));
  const command = await value('LBt({homeDirectory:home,workingDirectory:cwd,name:skillName})');
  assert.equal(command.content, commandBody);
  assert.equal(command.metadata.path, commandPath);
  assert.equal(command.metadata.argumentHint, 'task');
  assert.deepEqual(command.metadata.skills, [skillName]);
  const resolveCommand = invocation => value(`N4i(${JSON.stringify(invocation)},{homeDirectory:home,workingDirectory:cwd})`);
  const bare = [
    `Run custom command /${skillName}.`, 'Command source: user/zcode.',
    `Required skills: \`${skillName}\`.`, `Before following the command body, call the Skill tool for \`${skillName}\`.`,
    '', commandBody,
  ].join('\n');
  assert.equal(await resolveCommand(`/${skillName}`), bare);
  assert.equal(await resolveCommand(`/${skillName} next task`), `${bare}\n\nUser arguments:\nnext task`);
  assert.equal(await resolveCommand('/missing-fixture-command'), null);
  run('commandOverrides={[commandPath]:{enable:false}}');
  assert.equal(await resolveCommand(`/${skillName}`),
    `Run custom command /${skillName}.\nCommand source: project/agents.\n\nWorkspace command body`);

  if (payload) {
    // Replace synthetic files after exercising overrides and disabled entries.
    context.payload = payload;
    run(`
      files.clear(); commandOverrides={};
      files.set(home+"/.zcode/AGENTS.md",payload.instructions);
      for(const [name,body] of Object.entries(payload.skills)){
        const folder=home+"/.zcode/skills/"+name;
        dirs.add(folder); files.set(folder+"/SKILL.md",body);
      }
      for(const [name,body] of Object.entries(payload.commands))
        files.set(home+"/.zcode/commands/"+name+".md",body);
    `);
    const rules = await resolveRules(cwd);
    assert.equal(rules.userInstructions.sources[0].content.trim(), payload.instructions.trim());
    const loaded = await value(`(async()=>{
      const snapshot=await ixe({homeDirectory:home}).discoverSkills({workingDirectory:cwd});
      const port=myi({getSnapshot:()=>snapshot,flush:async()=>{}});
      return Promise.all(snapshot.skills.map(({name})=>port.loadSkill({name,workingDirectory:cwd})));
    })()`);
    assert.equal(loaded.length, 28);
    assert.deepEqual(loaded.map(item=>item.metadata.name).sort(), Object.keys(payload.skills).sort());
    for (const {metadata, content, truncated} of loaded) {
      const expected = payload.skills[metadata.name];
      assert.ok(expected && !truncated, metadata.name);
      const raw = expected.match(/^description: (.+)$/m)[1];
      assert.equal(metadata.description, raw.startsWith('"') ? JSON.parse(raw) : raw, metadata.name);
      assert.equal(content.trim(), expected.slice(expected.indexOf('\n---\n')+5).trim(), metadata.name);
    }
    assert.equal(Object.keys(payload.commands).length, 10);
    for (const [name,text] of Object.entries(payload.commands)) {
      const expansion = await resolveCommand('/'+name);
      assert.ok(expansion?.endsWith(text.slice(text.indexOf('\n---\n')+5).trim()), name);
    }
  }

  if (bindings) return bindings.verifyDiscovery();
  includes(region('async resolveContextSources(t){', 'async resolveEnvironment(t){'), [
    'await eZs({...t.userInstructions,workingDirectory:t.userInstructions.workingDirectory??n,projectRoot:t.userInstructions.projectRoot??i??void 0},o,this.env)',
    'userInstructions:c',
  ]);
  includes(fn('Nli', 'function cpe('), ['await o.resolveContextSources', 'createContextBuilderFromSnapshot(i']);
  includes(fn('Fli', 'async function jli('), ['userInstructions:e.userInstructions', 'skills:this.skillLoadOutcome']);
  includes(fn('tvi', 'var nvi='), ['await fyi(c);return myi(u)']);
  includes(fn('NAc', 'var pyi,'), ['await WSt(e.workingDirectory,b)', 'new SUe(b).discoverSkills',
    'Object.entries(c.skillOverrides??{}).filter(([,A])=>A.enable===!1)']);
  includes(source, ['await N4i(Kn,{additionalDirectories:e.additionalDirectories,env:e.env',
    'h=UOt({userInstructions:this.config.userInstructions']);
};
