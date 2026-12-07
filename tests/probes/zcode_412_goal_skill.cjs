// Read the sealed 4.1.2.11125 sources and run only selected functions with fixture ports.
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { readHostSource, assertSkillContent } = require('./zcode_desktop_source.cjs');

assert.equal(process.argv.length, 4, 'Usage: node zcode_412_goal_skill.cjs Contents/Resources BUILD');
const [, , resources, build] = process.argv;
assert.equal(build, '4.1.2.11125', `Unreviewed goal and skill contract for ZCode ${build}`);

function pinned(bytes, hash, resource) {
  assert.equal(createHash('sha256').update(bytes).digest('hex'), hash, `Different ZCode ${build} ${resource}`);
  return bytes.toString('utf8');
}

const runtime = pinned(fs.readFileSync(path.join(resources, 'glm', 'zcode.cjs')),
  '4d21a0e0fce9d961c80de5f11045cf56d7ccc890aae76f513f3437901e284b1d', 'runtime');
const host = pinned(readHostSource(resources), '45aef5e2eedfca8f4151effdce22a6ca37540e950a241a7bc745054754b3ce56', 'host');

function slice(source, first, last) {
  const start = source.indexOf(first);
  const end = source.indexOf(last, start + first.length);
  assert.ok(start >= 0 && end > start, `Missing source anchors: ${first} … ${last}`);
  return source.slice(start, end);
}

function run(code, ports) {
  const context = vm.createContext(ports, { codeGeneration: { strings: false, wasm: false } });
  return vm.runInContext(code, context, { timeout: 1000 });
}

async function verifyGoal() {
  const dispatch = slice(host, 'async interruptSession(d,l,u)', ',async renameSession(d,l,u)');
  assert.ok(dispatch.includes('await t(d,l.session,u)'));
  assert.ok(dispatch.includes('"stop",{expectedForegroundExecutionId:l.expectedExecutionId}'));
  assert.ok(dispatch.includes('status:"rejected",reason:f.reasonCode'));
  assert.ok(host.includes('S?.executionId&&k.availableActions.push("interruptSession")'));
  assert.ok(host.includes('await t(r,"interruptSession",s.session)'));
  assert.ok(runtime.includes('hFi={sendText:C9c,stop:E9c}'));
  assert.ok(runtime.includes('GNi={compact:w7c,pauseGoal:T7c,resumeGoal:I7c,sendGoalCommand:x7c}'));
  const verifier = slice(runtime, 'async function hgc(', 'function ggc(');
  assert.ok(verifier.includes('prompt:z_n(e.target),tools:[]'));
  assert.ok(verifier.includes('toolCount:0'));

  class Rejection extends Error {
    constructor(code, message) { super(message || code); this.code = code; }
  }
  const fixture = run(`
    ${slice(runtime, 'function mci(', 'function hci(')}
    ${slice(runtime, 'function Od(', 'var AVe,')}
    ${slice(runtime, 'async function E9c(', 'async function A9c(')}
    ${slice(runtime, 'async function T7c(', 'function m6t(')}
    ${slice(runtime, 'async function HNi(', 'var HP,JJn,GNi,')}
    ${slice(runtime, 'async function Xai(', 'async function Qai(')}
    ${slice(runtime, 'function ZTt(', 'function IFo(')}
    ${slice(runtime, 'async function Gai(', 'async function hgc(')}
    ${slice(runtime, 'async function nMt(', 'async function Yai(')}
    ${slice(runtime, 'async function rMt(', 'var f\$n=')}
    ({ stop:E9c, directPause:T7c, resume:I7c, stopForeground:mci, continueGoal:rMt })
  `, {
    AbortController, JP: Rejection, HP: Rejection, AVe: Rejection,
    vde: () => undefined, bS: trace => trace, GC: (_kind, text) => text, U_n: target => target.objective,
    r: value => value, lr: () => ({}), Wai: (_owner, _request, verify) => verify(),
    hgc: async () => {
      events.push('verify');
      assert.ok(verdicts.length, 'Unexpected fixture verification');
      return verdicts.shift();
    },
    bB: (_record, work) => (resumed = work()), m6t: () => {},
  });
  const root = 'synthetic-current';
  const target = { targetID: 'goal-1', objective: 'Finish after input arrives', status: 'active' };
  const events = [], statuses = [];
  const negative = { passed: false, reason: 'Missing input', nextAction: 'Ask for input' };
  const passed = { passed: true, reason: 'Input used' };
  let verdicts = [], resumed, queued = false, rejectPause = false, backgroundRunning = false;
  let onTurn = async () => {};
  const writeStatus = async status => {
    if (rejectPause && status === 'paused') throw new Error('Rejected fixture write');
    target.status = status;
    statuses.push(status);
    return { ...target };
  };
  const readTarget = async () => ({ ...target });
  const owner = {
    sessionId: root, sessionPersisted: true, rootTraceContext: {}, config: {},
    getPlanEnabled: () => false, runtimeCommandQueue: { hasPending: () => queued },
    runtimeTaskRegistry: { all: () => [{ isBackgrounded: true, status: backgroundRunning ? 'running' : 'completed' }] },
    stopActiveForegroundExecution: fixture.stopForeground,
    sessionStore: { updateTargetStatus: ({ status }) => writeStatus(status) },
    readSessionTargetForContext: readTarget, recordTargetChanged: async () => {},
    executeTurnCommand: async () => { events.push('turn'); await onTurn(); return { response: 'fixture' }; },
  };
  const record = { app: {
    sessionId: root, runtime: owner, readTarget, updateTargetStatus: writeStatus,
    setQueueAutoDrain: async enabled => events.push(`queueDrain=${enabled}`),
    continueActiveTarget: ({ abortSignal }) => fixture.continueGoal.call(owner, { abortSignal }),
  } };
  const warnings = [];
  const product = { getRecord: id => id === root ? record : undefined, getQueueLength: () => Number(queued),
    logger: { warn: message => warnings.push(message) } };
  const interrupt = run(`
    ${slice(host, 'function Mke(', 'i(Mke,')}
    ({ ${dispatch} }).interruptSession
  `, {
    // The pinned host method runs against a synthetic authorized target and runtime transport.
    t: async (_binding, session) => { assert.equal(session.sessionId, root); return { taskId: root }; },
    o: (_binding, requestId, sessionId, type, payload) => ({ requestId, sessionId, type, payload }),
    r: async (_binding, _target, envelope) => {
      assert.equal(envelope.type, 'stop');
      try {
        await fixture.stop(product, envelope);
        return { status: 'accepted' };
      } catch (error) {
        if (error.code !== 'guard.stopTargetChanged') throw error;
        return { status: 'rejected', reasonCode: error.code };
      }
    },
  });
  const foreground = id => {
    record.activeAbortController = new AbortController();
    return owner.activeForegroundExecution = { foregroundExecutionId: id, controller: new AbortController() };
  };
  const stop = id => interrupt({}, { session: { sessionId: root }, requestId: 'fixture-' + id, expectedExecutionId: id }, {});

  verdicts = [negative, negative, passed];
  await fixture.continueGoal.call(owner, { verifyBeforeFirstContinue: true });
  assert.deepEqual(events.splice(0), ['verify', 'turn', 'verify', 'turn', 'verify']);
  assert.equal(target.status, 'complete');
  target.status = 'active';
  backgroundRunning = true;
  await fixture.continueGoal.call(owner, { verifyBeforeFirstContinue: true });
  assert.deepEqual(events, []);
  backgroundRunning = false;

  const current = foreground('new-execution');
  const rejected = await stop('old-execution');
  assert.equal(rejected.status, 'rejected');
  assert.equal(rejected.reason, 'guard.stopTargetChanged');
  assert.equal(current.controller.signal.aborted, false);
  assert.equal(target.status, 'active');
  onTurn = async () => {
    queued = true;
    assert.equal((await stop('new-execution')).status, 'applied');
  };
  await fixture.continueGoal.call(owner, { abortSignal: current.controller.signal });
  assert.equal(current.controller.signal.aborted, true);
  assert.equal(record.activeAbortController.signal.aborted, true);
  assert.equal(target.status, 'paused');
  assert.equal(queued, true);
  assert.deepEqual(events.splice(0), ['turn', 'queueDrain=false']);
  queued = false;
  onTurn = async () => {};
  await fixture.continueGoal.call(owner, { verifyBeforeFirstContinue: true });
  assert.deepEqual(events, []);

  delete owner.activeForegroundExecution;
  delete record.activeAbortController;
  verdicts = [passed];
  await fixture.resume(product, { sessionId: root, commandId: 'fixture-resume' });
  await resumed;
  assert.deepEqual(events.splice(0), ['turn', 'verify']);
  assert.deepEqual(statuses.splice(0), ['complete', 'paused', 'active', 'complete']);
  assert.equal(target.targetID, 'goal-1');

  target.status = 'active';
  const failedPause = foreground('failed-write');
  rejectPause = true;
  assert.equal((await stop('failed-write')).status, 'applied');
  assert.equal(failedPause.controller.signal.aborted, true);
  assert.equal(target.status, 'active');
  assert.deepEqual(warnings, ['v4 stop failed to pause active goal']);
  rejectPause = false;
  foreground('goal-card-pause');
  await fixture.directPause(product, { sessionId: root });
  assert.equal(target.status, 'paused');
  assert.equal(record.activeAbortController.signal.aborted, true);
}

async function verifySkill() {
  const skill = 'mainframe-project-harness';
  const project = '/fixture/project';
  const home = '/fixture/home';
  const directory = `${home}/.zcode/skills/${skill}`;
  const entryPath = `${directory}/SKILL.md`;
  const referencePath = `${directory}/references/zcode-goals.md`;
  const packageDir = path.resolve(__dirname, '../../skills', skill);
  const entry = fs.readFileSync(path.join(packageDir, 'SKILL.md'), 'utf8');
  const reference = fs.readFileSync(path.join(packageDir, 'references/zcode-goals.md'), 'utf8');
  const files = new Map([[entryPath, entry], [referencePath, reference]]);
  const dirs = new Set([project, `${project}/.git`, `${home}/.zcode/skills`, directory]);
  const missing = file => Object.assign(new Error('Missing fixture path'), { code: 'ENOENT', path: file });
  const stat = async file => {
    if (!dirs.has(file) && !files.has(file)) throw missing(file);
    return { size: Buffer.byteLength(files.get(file) ?? ''), isFile: () => files.has(file),
      isDirectory: () => dirs.has(file) };
  };
  const reads = [];
  const fixtureFs = {
    stat,
    realpath: async file => { await stat(file); return file; },
    readFile: async (file, encoding) => {
      if (!files.has(file)) throw missing(file);
      reads.push(file);
      return encoding ? files.get(file) : Buffer.from(files.get(file));
    },
    readdir: async file => [...dirs].filter(dir => path.posix.dirname(dir) === file)
      .map(dir => ({ name: path.posix.basename(dir), isDirectory: () => true, isSymbolicLink: () => false })),
  };
  const result = await run(`
    const r=value=>value, p6=fixtureFs, kIo=fixtureFs, vke=fixtureFs;
    const Px=nodePath, Ebt=nodePath, tA=nodePath, mRn={homedir:()=>home};
    const ${slice(runtime, 'RIa=".git",SIo=', ';r(Cbt,')};
    const ${slice(runtime, 'sve="SKILL.md",ABr=', ';r(U4e,')};
    ${slice(runtime, 'function U4e(', 'var sve,')}
    ${slice(runtime, 'async function Cbt(', 'var kIo,')}
    ${slice(runtime, 'async function RY(', 'var vke,')}
    ${slice(runtime, 'function bke(', 'var p6,')}
    const ${slice(runtime, 'jIa=1024,BIa=', ';r(bke,')};
    const ${slice(runtime, 'tU=class extends Error', '});function aft(')};
    const ${slice(runtime, 'KXa=1e5,E9o=', ',ZXa=')};
    const Cyn={parse:value=>value};
    ${slice(runtime, 'function eQa(', 'async function nQa(')}
    ${slice(runtime, 'function oQa(', 'var KXa,')}
    const ${slice(runtime, 'tQa=r(async(e,t)=>{let{skill:n}=Cyn.parse(e)', ';r(P9o,')};
    (async()=>{
      const skillPort=bke({homeDirectory:home});
      const discovery=await skillPort.discoverSkills({workingDirectory:project});
      const visible=await tQa({skill},{skillPort,workingDirectory:project});
      const disabled=await bke({homeDirectory:home,disabledPaths:[entryPath]}).discoverSkills({workingDirectory:project});
      return JSON.stringify({discovery,visible,disabled});
    })()
  `, { Buffer, nodePath: path.posix, fixtureFs, home, project, skill, entryPath, d_: Symbol() });
  const checked = JSON.parse(result);
  assertSkillContent(checked, { entry, skill, directory, entryPath, filesRead: reads });
  const { discovery, visible } = checked;
  const relative = /\]\((references\/zcode-goals\.md)\)/.exec(visible)[1];
  const resolved = path.posix.resolve(discovery.skills[0].directory, relative);
  assert.equal(resolved, referencePath);
  assert.equal(await fixtureFs.readFile(resolved, 'utf8'), reference);
}

// A pending promise alone does not keep Node alive.
process.exitCode = 1;
verifyGoal().then(verifySkill).then(() => {
  console.log(`ZCode ${build} source-only goal pause, verification, resume and Markdown skill checks passed.`);
  process.exitCode = 0;
}).catch(error => { console.error(error); process.exitCode = 1; });
