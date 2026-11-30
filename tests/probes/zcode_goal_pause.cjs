// Offline ZCode Desktop 4.0.0.10870 contract probe. Never launch the bundle.
// Usage: node tests/probes/zcode_goal_pause.cjs [Contents/Resources]
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { DatabaseSync } = require('node:sqlite');

const resources = process.argv[2] || '/Applications/ZCode.app/Contents/Resources';

function pinned(bytes, hash) {
  assert.equal(createHash('sha256').update(bytes).digest('hex'), hash, 'Unreviewed ZCode bundle');
  return bytes.toString('utf8');
}

function hostMember() {
  const fd = fs.openSync(path.join(resources, 'app.asar'), 'r');
  function read(position, size) {
    const bytes = Buffer.alloc(size);
    assert.equal(fs.readSync(fd, bytes, 0, size, position), size);
    return bytes;
  }
  try {
    const header = read(0, 16);
    const size = header.readUInt32LE(12);
    assert.ok(size < 16 * 1024 * 1024);
    const entry = JSON.parse(read(16, size)).files.out.files.host.files['index.js'];
    assert.ok(entry.size < 4 * 1024 * 1024);
    return read(8 + header.readUInt32LE(4) + Number(entry.offset), entry.size);
  } finally {
    fs.closeSync(fd);
  }
}

const hostSource = pinned(hostMember(), '1786210866423edbedabd8a1961411b59dafd0a832d3cd2b7f9f934e0ea86c81');
const runtimeSource = pinned(fs.readFileSync(path.join(resources, 'glm', 'zcode.cjs')),
  '0de95ddd65d7712a3beeccc8ee6de53ea0ce96338eb427e52b2717ba2f3afe19');

// Bundler naming helpers delimit Desktop functions. The runtime has adjacent
// declarations. Only named functions selected below are evaluated.
function extract(source, name) {
  const prefix = 'function ' + name + '(';
  const start = source.indexOf(prefix);
  assert.ok(start >= 0, prefix);
  const endPattern = source === hostSource ? '}i(' + name + ',"' : /}(?=(?:async )?function |var )/;
  const tail = source.slice(start);
  const end = typeof endPattern === 'string' ? tail.indexOf(endPattern) : tail.search(endPattern);
  assert.ok(end > 0, name);
  return (source.slice(start - 6, start) === 'async ' ? 'async ' : '') + tail.slice(0, end + 1);
}

function load(source, names, ports) {
  const context = vm.createContext(ports, { codeGeneration: { strings: false, wasm: false } });
  vm.runInContext(names.map(name => extract(source, name)).join('\n'), context, { timeout: 1000 });
  return context;
}

class Rejection extends Error {
  constructor(code, message) { super(message || code); this.code = code; }
}

const rootId = 'synthetic-current';
const workspacePath = '/synthetic-project';
const hostId = 'synthetic-host';
const database = new DatabaseSync(':memory:');
database.exec(`
  CREATE TABLE session (id TEXT PRIMARY KEY, time_updated INTEGER);
  CREATE TABLE session_target (session_id TEXT PRIMARY KEY, target_id TEXT, objective TEXT,
    status TEXT, time_updated INTEGER, tokens_used INTEGER);
`);
database.prepare('INSERT INTO session VALUES (?, 0)').run(rootId);
database.prepare('INSERT INTO session_target VALUES (?, ?, ?, ?, 0, 17)')
  .run(rootId, 'target-1', 'Finish when the dependency is available', 'active');
const statuses = [];
const events = [];
let verdicts = [];
let backgroundRunning = false;
let finishTurn = () => ({ response: 'synthetic' });
let resumed;

const runtime = load(runtimeSource, [
  'xHa', 'Eza', 'ysi', 'P$c', 'iJn', 'Od', 'Nzc', 'NGn', 'AGn', 'V2i', 'Lzc',
  'gWr', 'Tj', 'f9', 'MD', 'yzs', 'pTt', 'nsi', 'Rfc', '_Dt', 'yDt', 'Yii', 'Kai', 'Vxt', 'aMn', 'nNo',
], {
  cu: Rejection, HP: Rejection, QWe: Rejection, G2: Rejection, AbortController,
  _B: (_record, work) => (resumed = work()), ode: () => undefined,
  WC: (_kind, text) => text, V0n: () => 'next', bS: trace => trace, r: fn => fn,
  Jii: (_owner, _request, verify) => verify(),
  xfc: async () => {
    events.push('verify');
    assert.ok(verdicts.length, 'unexpected verifier invocation');
    return verdicts.shift();
  },
  Hmc: 3, xc: { Stop: 'Stop', UserPromptSubmit: 'UserPromptSubmit', PreToolUse: 'PreToolUse' },
});

const owner = {
  sessionId: rootId, rootTraceContext: {}, config: {}, getPlanEnabled: () => false, sessionPersisted: true,
  runtimeTaskRegistry: { all: () => [{ isBackgrounded: true, status: backgroundRunning ? 'running' : 'completed' }] },
  runtimeCommandQueue: { hasPending: () => queue.length > 0 },
  readSessionTargetForContext: async () => readTarget(), recordTargetChanged: async () => {},
  sessionStore: { updateTargetStatus: async ({ status }) => setStatus(status) },
  executeTurnCommand: async () => { events.push('turn'); return finishTurn(); },
  stopActiveForegroundExecution: runtime.ysi,
};
function readTarget() { return runtime.MD(database, { sessionID: rootId }); }
function setStatus(status) {
  statuses.push(status);
  return runtime.gWr(database, { sessionID: rootId, status });
}
const record = { app: {
  runtime: owner, sessionId: rootId, readTarget: async () => readTarget(), updateTargetStatus: async status => setStatus(status),
  setQueueAutoDrain: async enabled => { events.push('queueDrain=' + enabled); },
  continueActiveTarget: ({ abortSignal }) => runtime.yDt.call(owner, { abortSignal }),
} };
const queue = [];
const product = { getRecord: id => id === rootId ? record : undefined, getQueueLength: () => queue.length };

const tasks = [{ taskId: rootId, hostId, workspacePath, status: 'running' }];
const connection = new AbortController();
const host = load(hostSource, [
  'QJ', 'cJ', 'VJ', 'ZJ', 'bSe', 'Du', 'Uc', 'oJ', 'Bve', 'Vh', 'Nf',
  'Kh', 'nJ', 'Wc', 'Df', 'Yd', 'tC', 'eC', 'Kn',
], {
  kC: Symbol('binding'), rJ: new WeakSet(), at: Rejection,
  i: fn => fn, MM: async () => ({ sources: [] }), Nve: '', DM: row => row.workspacePath,
  // Probe uses known valid inputs. RPC wire schema serialization is outside its boundary.
  xk: {}, Ma: {}, _k: {}, kk: {}, Fi: (_schema, value) => value, ss: (_schema, value) => value,
  e1: { safeParse: data => ({ success: true, data }) }, mn: input => input,
  qJ: (_caller, request) => request, XJ: () => ({}),
});

const sent = [];
const service = host.QJ({
  sourceServerId: hostId, projects: { readTree: async () => ({ tasks }) },
  agent: {
    readSession: async () => ({
      runtime: { activeTurnId: owner.activeForegroundExecution ? 'turn-1' : undefined },
      projection: { pendingPermissions: [], status: 'running' },
    }),
    readSessionEvents: async () => [{
      type: 'turn.started', turnId: 'turn-1', sessionId: rootId,
      payload: { foregroundExecutionId: owner.activeForegroundExecution.foregroundExecutionId },
    }],
    async sendConversationCommandV4({ envelope }) {
      sent.push(envelope);
      assert.equal(envelope.type, 'stop');
      try {
        await runtime.P$c(product, envelope);
        return { status: 'accepted' };
      } catch (error) {
        if (error.code !== 'guard.stopTargetChanged') throw error;
        return { status: 'rejected', reasonCode: error.code };
      }
    },
  },
});

function setForeground(id) {
  record.activeAbortController = new AbortController();
  owner.activeForegroundExecution = { foregroundExecutionId: id, controller: new AbortController() };
}

async function probe() {
  assert.equal(runtime.xHa({ sessionId: rootId, workspaceRoot: workspacePath }).ZCODE_SESSION_ID, rootId);
  assert.ok(extract(runtimeSource, 'THa').includes('env:{set:xHa(t)}'));
  assert.ok(runtimeSource.includes('...i.appControlEnabled===!0&&(v==="fork"||!_&&(v==="interactive"||v==="workflow_parent"))?{sessionControl:'));
  assert.ok(runtimeSource.includes('needsApproval:!o,maxOutputBytes:nCt'));
  const caller = { sessionId: rootId, runtimeScope: 'primary' };
  assert.throws(() => runtime.Eza(caller, 'app'), /unavailable/);
  caller.sessionControl = { kind: 'app', context: () => ({ rootSession: { kind: 'app', sessionId: rootId } }) };
  assert.throws(() => runtime.Eza({ ...caller, runtimeScope: 'subagent' }, 'app'), /unavailable/);
  assert.throws(() => runtime.Eza({ ...caller, sessionId: 'other' }, 'app'), /does not match/);
  assert.equal(runtime.Eza(caller, 'app').trusted.rootSession.sessionId, rootId);
  const binding = await service.bind({
    callerSessionId: rootId, workspacePath, sourceServerId: hostId, connectionId: 'local-1',
    signal: connection.signal, assertCurrent() {},
  });
  const read = () => service.control.readSession(binding, { sessionId: rootId, view: 'summary' });
  const interrupt = (id, callerBinding = binding) => service.control.interruptSession(callerBinding, {
    sessionId: rootId, requestId: 'test-' + id, expectedExecutionId: id,
  });

  setForeground('fg-1');
  const { summary } = await read();
  assert.equal(summary.session.sessionId, rootId);
  assert.equal(summary.executionId, 'fg-1');
  assert.ok(summary.availableActions.includes('interruptSession'));
  await assert.rejects(interrupt('fg-1', { ...binding, allowedScopes: [] }), /trusted scope/);
  await assert.rejects(service.control.interruptSession(binding, {
    session: { ...binding.rootSession, sourceServerId: 'unrelated-host' },
    requestId: 'test-foreign', expectedExecutionId: 'fg-1',
  }), /trusted scope/);
  assert.equal(sent.length, 0);
  setForeground('fg-2');
  assert.equal((await interrupt(summary.executionId)).status, 'rejected');
  assert.equal(owner.activeForegroundExecution.controller.signal.aborted, false);
  assert.deepEqual(statuses, []);
  console.log('PASS  current root, binding, scope, advertised summary action and changed foreground fence');

  // Native interaction registry timers run against a deterministic clock.
  const start = runtimeSource.indexOf('j6t=class{');
  const end = runtimeSource.indexOf('});async function M4i(', start);
  assert.ok(start >= 0 && end > start);
  const timers = new Map();
  const registry = vm.runInNewContext('new (' + runtimeSource.slice(start + 4, end) + ')()', {
    r: fn => fn, R4i: 60_000, P4i: 300_000, Date: { now: () => 0 },
    setTimeout: (fn, ms) => { timers.set(ms, fn); return ms; }, clearTimeout: ms => timers.delete(ms),
  }, { timeout: 1000 });
  assert.ok(runtimeSource.includes('R4i=6e4,P4i=3e5'));
  let answer;
  const ask = () => registry.register('question', value => { answer = value; }, { sessionId: rootId, kind: 'askUserQuestion' });
  ask();
  assert.equal(registry.hasPendingForSession(rootId), true);
  timers.get(300_000)();
  assert.equal(JSON.stringify(answer), '{"action":"accept","content":{"answers":{}}}');
  await registry.setAskUserQuestionAutoResolutionEnabled(false);
  ask();
  assert.equal(timers.size, 0);
  assert.equal(registry.hasPendingForSession(rootId), true);
  registry.resolve('question', { action: 'accept', content: { answer: 'restored' } }, rootId);
  assert.equal(registry.hasPendingForSession(rootId), false);
  assert.equal(readTarget().status, 'active');
  console.log('PASS  unanswered AskUserQuestion can auto-resolve empty or remain pending by preference');

  const incomplete = { passed: false, reason: 'Dependency missing', nextAction: 'Ask the user' };
  const passed = { passed: true, reason: 'Fixture completed' };
  const stop = runtime.Vxt('Stop', { continue: false, reason: 'blocker' });
  assert.equal(stop.preventContinuation, undefined);
  assert.equal(runtime.Kai(stop, 0), false);
  const block = runtime.Vxt('Stop', { decision: 'block', reason: 'blocker' });
  assert.equal(runtime.Kai(block, 2), true);
  assert.equal(runtime.Kai(block, 3), false);
  assert.equal(runtime.Vxt('UserPromptSubmit', { decision: 'block' }).preventContinuation, true);
  assert.equal(runtime.Vxt('PreToolUse', { decision: 'block' }).permissionBehavior, 'deny');
  assert.ok(extract(runtimeSource, 'xfc').includes('tools:[]'));
  assert.ok(runtimeSource.includes('if(We("user_prompt_hooks",sn),he.preventContinuation)'));
  assert.ok(runtimeSource.includes('Go=this.createEvent(Je.TurnComplete,{response:Ar,tokenCount:0'));
  assert.ok(extract(runtimeSource, 'Nci').includes('this.shouldContinueAfterStopHooks(o,e.stopHookContinuationCount)'));
  // A hook-blocked prompt and a zero-tool normal reply both return a turn object.
  // Feed that native outer boundary two identical negatives, followed by a pass.
  finishTurn = () => ({ response: 'Prerequisite unchanged' });
  verdicts = [incomplete, incomplete, passed];
  await runtime.yDt.call(owner, { verifyBeforeFirstContinue: true });
  assert.deepEqual(events.splice(0), ['verify', 'turn', 'verify', 'turn', 'verify']);
  assert.equal(readTarget().status, 'complete');
  assert.deepEqual(statuses, ['complete']);
  console.log('PASS  Stop outputs, prompt/tool hooks, repeatable negative verdicts and normal pass');

  setStatus('active');
  statuses.length = 0;
  backgroundRunning = true;
  await runtime.yDt.call(owner, { verifyBeforeFirstContinue: true });
  assert.deepEqual(events, []);
  backgroundRunning = false;
  const exactExecution = (await read()).summary.executionId;
  // Simulate input arriving between ReadSession and a correctly fenced stop.
  queue.push('queued user input');
  assert.equal((await interrupt(exactExecution)).status, 'applied');
  assert.equal(record.activeAbortController.signal.aborted, true);
  assert.equal(owner.activeForegroundExecution.controller.signal.aborted, true);
  assert.deepEqual(queue, ['queued user input']);
  assert.deepEqual(events.splice(0), ['queueDrain=false']);
  assert.deepEqual(statuses, ['paused']);
  queue.shift();
  await runtime.yDt.call(owner, { verifyBeforeFirstContinue: true });
  assert.deepEqual(events, []);
  assert.equal((await interrupt(exactExecution)).status, 'rejected');
  console.log('PASS  running background defers verification, matching stop holds queue, paused goal skips verifier');

  // Exercise the whole outer loop with a stop requested inside a work round.
  // The tool output itself can be lost to cancellation on live IPC.
  setStatus('active');
  statuses.length = 0;
  setForeground('fg-3');
  const activeSignal = owner.activeForegroundExecution.controller.signal;
  finishTurn = async () => {
    const live = (await read()).summary;
    assert.equal((await interrupt(live.executionId)).status, 'applied');
    return { response: 'Handoff recorded before interruption' };
  };
  await runtime.yDt.call(owner, { abortSignal: activeSignal });
  assert.deepEqual(events.splice(0), ['turn']);
  assert.equal(readTarget().status, 'paused');
  assert.deepEqual(statuses, ['paused']);
  console.log('PASS  same-root interrupt during synthetic assistant work prevents the next verifier');

  // Model a completed cancellation cleanup and the user's later Resume action.
  delete record.activeAbortController;
  delete owner.activeForegroundExecution;
  const idBeforeResume = readTarget().targetID;
  finishTurn = () => ({ response: 'Prerequisite restored. Remaining work completed.' });
  verdicts = [passed];
  await runtime.Nzc(product, { sessionId: rootId, commandId: 'user-resume' });
  await resumed;
  assert.deepEqual(events, ['turn', 'verify']);
  assert.deepEqual(statuses, ['paused', 'active', 'complete']);
  assert.equal(readTarget().targetID, idBeforeResume);
  assert.equal(readTarget().tokensUsed, 17);
  assert.equal(readTarget().objective, 'Finish when the dependency is available');
  assert.equal((await read()).summary.availableActions.includes('interruptSession'), false);
  console.log('PASS  resume schedules fresh work on the same target, verifies and completes');

  setStatus('active');
  database.exec(`CREATE TRIGGER reject_pause BEFORE UPDATE OF status ON session_target
    WHEN NEW.status = 'paused' BEGIN SELECT RAISE(ABORT, 'fixture rejected pause'); END`);
  setForeground('fg-storage-error');
  const warnings = [];
  product.logger = { warn: message => warnings.push(message) };
  assert.equal((await interrupt((await read()).summary.executionId)).status, 'applied');
  assert.equal(owner.activeForegroundExecution.controller.signal.aborted, true);
  assert.equal(readTarget().status, 'active');
  assert.deepEqual(warnings, ['v4 stop failed to pause active goal']);
  console.log('PASS  an applied stop can still leave the goal active after a storage failure');
}

probe().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => database.close());
