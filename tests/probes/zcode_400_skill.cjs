// Offline ZCode Desktop 4.0.0.10870 skill reader probe. Never launch the bundle.
// Usage: node tests/probes/zcode_400_skill.cjs [zcode.cjs] [installed skill directory]
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const bundle = process.argv[2] || '/Applications/ZCode.app/Contents/Resources/glm/zcode.cjs';
const packageDir = process.argv[3] || path.join(__dirname, '../../skills/mainframe-project-harness');
const bytes = fs.readFileSync(bundle);
assert.equal(createHash('sha256').update(bytes).digest('hex'),
  '0de95ddd65d7712a3beeccc8ee6de53ea0ce96338eb427e52b2717ba2f3afe19', 'Unreviewed ZCode bundle');
const source = bytes.toString('utf8');
const region = (start, stop) => {
  const from = source.indexOf(start);
  const to = source.indexOf(stop, from + start.length);
  assert.ok(from >= 0 && to > from, 'Missing reviewed source region ' + start);
  return source.slice(from, to);
};

const entry = fs.readFileSync(path.join(packageDir, 'SKILL.md'), 'utf8');
const reference = fs.readFileSync(path.join(packageDir, 'references/zcode-goals.md'), 'utf8');
const home = '/fixture/home';
const project = '/fixture/project';
const skill = 'mainframe-project-harness';
const directory = home + '/.zcode/skills/' + skill;
const entryPath = directory + '/SKILL.md';
const referencePath = directory + '/references/zcode-goals.md';
const context = vm.createContext({ Buffer, nodePath: path.posix, entry, reference, home, project,
  skill, directory, entryPath, referencePath }, { codeGeneration: { strings: false, wasm: false } });
const run = code => vm.runInContext(code, context, { timeout: 1000 });

run(`
  const files = new Map([[entryPath, entry], [referencePath, reference]]);
  const dirs = new Set([project, project+"/.git", home+"/.zcode/skills", directory, directory+"/references"]);
  const missing = path => Object.assign(new Error("Missing fixture path"), {code:"ENOENT", path});
  const stat = async path => {
    if (!dirs.has(path) && !files.has(path)) throw missing(path);
    return {size:Buffer.byteLength(files.get(path)??""), isFile:()=>files.has(path), isDirectory:()=>dirs.has(path)};
  };
  const reads = [];
  const fixtureFs = {
    stat,
    realpath:async path=>{await stat(path);return path;},
    readFile:async(path,encoding)=>{
      if (!files.has(path)) throw missing(path);
      reads.push(path);
      return encoding ? files.get(path) : Buffer.from(files.get(path));
    },
    readdir:async path=>[...dirs].filter(dir=>nodePath.dirname(dir)===path)
      .map(dir=>({name:nodePath.basename(dir),isDirectory:()=>true,isSymbolicLink:()=>false}))
  };
  const r=value=>value;
  const zxo=fixtureFs,dAn={homedir:()=>home},Ex=nodePath;
  const ${region('Gka=".git",Bxo=', ';r(Vvt,')};
  ${region('async function Vvt(', 'var zxo,')}
  const nke=fixtureFs,mAn=nodePath;
  const ${region('Wye="SKILL.md",', ';r(m4e,')};
  ${region('function m4e(', 'var Wye,')}
  ${region('async function _Y(', 'var nke,')}
  const u6=fixtureFs,QE=nodePath;
  ${region('function rke(', 'var u6,')}
  const ${region('txa=1024,nxa=', ';r(rke,')};
  const ${region('Z8=class extends Error', '});function wpt(')};
  ${region('function mZa(', 'var lZa,')}
  const c_=Symbol(),A_n={parse:input=>input};
  const ${region('lZa=1e5,q7o=2e5,', ',W7o=')};
  const ${region('hZa=r(async(e,t)=>{let{skill:n}=A_n.parse(e)', ';r(H7o,')};
`);

async function main() {
  const result = JSON.parse(await run(`(async()=>{
    const skillPort=rke({homeDirectory:home});
    const discovery=await skillPort.discoverSkills({workingDirectory:project});
    const visible=await hZa({skill},{skillPort,workingDirectory:project});
    const filesRead=reads.slice();
    const resolved=nodePath.resolve(discovery.skills[0].directory,
      /\\]\\((references\\/zcode-goals\\.md)\\)/.exec(visible)[1]);
    const body=await fixtureFs.readFile(resolved,"utf8");
    const disabled=await rke({homeDirectory:home,disabledPaths:[entryPath]}).discoverSkills({workingDirectory:project});
    return JSON.stringify({discovery,visible,filesRead,resolved,body,disabled});
  })()`));
  const { discovery, visible, filesRead, resolved, body, disabled } = result;
  assert.deepEqual(discovery.diagnostics, []);
  assert.equal(discovery.totalDiscovered, 1);
  assert.equal(discovery.skills[0].name, skill);
  assert.equal(discovery.skills[0].scope, 'user');
  assert.equal(discovery.skills[0].path, entryPath);
  assert.equal(discovery.skills[0].description, entry.match(/^description: (.+)$/m)[1]);
  assert.ok(visible.includes(entry.split(/^---$/m)[2].trim()));
  assert.ok(visible.includes('Base directory for this skill: ' + directory));
  assert.ok(!visible.includes('[Skill content truncated]'));
  assert.deepEqual([...new Set(filesRead)], [entryPath]);
  assert.equal(resolved, referencePath);
  assert.equal(body, reference);
  assert.deepEqual(disabled.skills, []);
  console.log('ZCode Desktop 4.0.0.10870 discovered and loaded the skill fixture and resolved its relative Markdown reference.');
}

main().catch(error => { console.error(error); process.exitCode = 1; });
