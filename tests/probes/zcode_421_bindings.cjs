// Reviewed landmarks for ZCode 4.2.1.11467. The parent checks the bundle digest.
// Keep the original functions intact and expose them to the shared 4.2 fixtures.
const assert = require('node:assert/strict');

module.exports = ({ source, region, fn, includes }) => {
  const common = `
    const r=value=>value, Fr=(_,message)=>new Error(message), $n={};
    const ${region('kc={SessionStart:', ',sM=')};
    const ${region('Y4n="Agent",ZTe="Task",', ';r(HP,')};
    const ${region('eAc=3,zNt=', ',$Nt=')};
    ${fn('E$e','var Y4n,')}
    ${fn('UCt','var A4n=')}
    ${fn('KUe','function Rwt(')}
    async ${fn('x4n','var VTe,')}
    ${fn('WCt','var w8o=')}
    async ${fn('d1t','async function S$o(')}
    async ${fn('i0i','async function s0i(')}
    const GTe=class {constructor(input){this.hooks=input.hooks;}};
    const C6o=d8o,H5e=E$e,VIt=UCt,KIt=WCt,tFn=x4n,bEt=d1t,qmi=i0i;
  `;
  const hooks = common + `
    ${fn('sAc','function ')}
    ${fn('f0i','function ')}
    async ${fn('w$o','function k$o(')}
    ${fn('W8o','var g6=')}
    ${fn('v8o','function _8o(')}
    const files=[], requests=[], options=[];
    const k4n=nodePath,c8o={tmpdir:()=>"/fixture"};
    const VTe={mkdtemp:async()=>"/fixture/transcript",
      writeFile:async(path,body)=>files.push(["write",path,body]),rm:async path=>files.push(["remove",path])};
    const _8o=(event,response)=>response, sO=()=>false, Up=()=>false;
    const Ymi=f0i,IIc=sAc,Ezo=w$o,L4n=aBn;
  `;
  const lifecycle = common + `
    ${fn('f8o','function O4n(')}
    ${fn('UHa','function $Ha(')}
    ${fn('v8o','var VHa,')}
    async ${fn('a0i','function l1e(')}
    ${fn('h0i','var eAc,')}
    const k4n=nodePath,c8o={tmpdir:()=>"/fixture"};
    const VTe={mkdtemp:async()=>"/fixture/transcript",writeFile:async()=>{},rm:async()=>{}};
    const XWr={safeParse:data=>({success:true,data})};
    const A6o=f8o,pWa=UHa,HIt=zCt,Vmi=a0i;
  `;
  const failure = `
    const ${region('xZa=new Set([', ',TZa=')};
    ${fn('Zm','function rEt(')}
    ${fn('CZa','function EZa(')}
    ${fn('z5o','var NZa,')}
    ${fn('YEt','function VZa(')}
    ${fn('r1t','function gIe(')}
    const pEt=r1t;
  `;
  const shell = `
    const CGo={platform:"linux"},zTe={normalize:nodePath.normalize,default:path};
    const IGo={realpathSync:{native:()=>{throw new Error("Synthetic path");}}};
    ${fn('n8o','function wHa(')}
    ${fn('EGo','var IGo,')}
    const HWo=EGo, cwdResult={status:"completed",exitCode:0,resolvedCwd:"/fixture/project/sub",workspaceRoot:"/fixture/project"};
  `;

  function verifyHooks() {
    includes(region('GTe=class{', 'async runBackgroundHook('), [
      'f8o(n,h.matcher)', '{output:N,diagnostics:D}=UHa(O)', 'j=UCt(t.hookEventName,N);zCt(i,j)',
    ]);
    includes(region('SVs=d.discriminatedUnion(', ',XWr='), [
      'hookEventName:d.literal(kc.PreToolUse),permissionDecision:d.enum(["allow","ask","deny"]).optional(),permissionDecisionReason:d.string().optional()',
      'additionalContext:d.string().optional()',
    ]);
    includes(region('let o=await this.runStopHooks(e.modelResponse','return e.activeTurn&&'), [
      'if(this.shouldContinueAfterStopHooks(o,e.stopHookContinuationCount))',
      'e.stopHookContinuationCount+=1;let i=l1e(kc.Stop,o.additionalContexts)',
      'await qI(this,e.turnRequestState,i?[i]:[],e.turnTraceContext)',
    ]);
    includes(source, ['await this.runSessionStartHooks(sAc(k),t,e?.abortSignal)',
      'return qNt(this,de.additionalContexts)', 'Ke=await l0i(this,b,t,o.abortSignal,l)', '...Ke.entry?[Ke.entry]:[]']);
    includes(region('un=qe("context_initialization")','if(h!==null)'), [
      'await this.ensureContextInitialized(E,Me)', 'runSessionStartHooks("startup",E,W,Me)',
      'qNt(this,at.additionalContexts)',
    ]);
    includes(fn('l0i','function '), ['runSessionStartHooks("compact",n,o,i)', 'l1e(kc.SessionStart,a.additionalContexts)']);
    const executor = region('let ge=await d1t(e,T,$,k,z,E,i?.signal)', 'let Ke=Date.now()-ve,be=await aBn');
    const stages = ['if(ge.permissionBehavior==="deny"||ge.preventContinuation)', 'finishDenied("policy_denied"),It',
      'gt=z==="guarded"?e.getWorkingDirectory():void 0',
      'workingDirectory:gt??e.getWorkingDirectory(),workspaceRoot:e.getWorkspaceRoot()',
      'at=await oWo(k.handler,$,ye,Be,Xe,k,be)', 'let Kt=r1t(T.name,at),mr=Kt?kc.PostToolUseFailure:kc.PostToolUse',
      'Ln=Kt?await aBn(e,T,$,Fr($n.ToolExecutionFailed,wu(en.modelContent??en.content)),E,i?.signal):await w$o(e,T,$,at,en.artifactPath,E,i?.signal)',
      'lo=Ln.additionalContexts.filter(kr)', 'await r7e(e,mr,T,lo,E)', 'hookAdditionalContexts:Fo'];
    includes(executor, stages);
    const offsets = stages.map(fragment=>executor.indexOf(fragment));
    assert.deepEqual(offsets, [...offsets].sort((a,b)=>a-b));
    includes(source, ['await aBn(e,T,$,It,E,i?.signal)',
      'status:"async_launched",isAsync:!0,agentId:t.agentId', 'status:"completed",agentId:n.agentId',
      '(a.hookAdditionalContexts??[]).map(c=>_u("tool_hook_context",c))']);
    includes(region('type:"update",filePath:n,content:E', ',"writeHandler")'), [
      'originalFile:p', 'type:"create",filePath:n,content:E,structuredPatch:[],originalFile:null']);
    const edit = region('return O5({filePath:e.inputFilePath', '},{detail:');
    includes(edit, ['oldString:e.actualOldString,newString:e.actualNewString,originalFile:e.originalFile',
      'userModified:!1,replaceAll:e.replaceAll']);
    assert.doesNotMatch(edit, /\bcontent:/);
    includes(region('if(!h)return o===""?f8n(', ',"editHandler")'), [
      'originalFile:"",actualOldString:"",actualNewString:i,newContent:i',
      'if(o===""){if(k.trim()!=="")return XP(pI.FILE_EXISTS_NO_OLD_STRING',
      'originalFile:k,actualOldString:"",actualNewString:T,newContent:T']);
    const schema = region('Vbe=d.object(', ',dSn=zi(Vbe)');
    assert.deepEqual([...schema.matchAll(/\b(\w+):d\./g)].map(match=>match[1]),
      ['description','prompt','subagent_type','run_in_background']);
    includes(fn('Kcc','function '), ['cwd:SIe(void 0,{operation:"execute",workingDirectory:t.workingDirectory,workspaceRoot:t.workspaceRoot})',
      'captureCwdAfterSuccess:e.run_in_background?void 0:!0']);
    includes(fn('SJo','function jcc('), ['if(k.kind==="backgrounded")',
      'let T=EGo({status:x.status,exitCode:x.exitCode,resolvedCwd:x.resolvedCwd',
      'T.nextWorkingDirectory&&await t.setWorkingDirectory?.(T.nextWorkingDirectory)']);
    assert.equal(region('aPo="config.json",cPo=', ';r(hp,'), 'aPo="config.json",cPo="~/.zcode/cli"');
    includes(fn('bxe','function '), ['(0,KB.join)(hp(t.baseDir??cPo),t.configFileName??aPo)']);
    includes(fn('mOc','function '), ['e.config.hooks?.enabled||t.workspaceHookSnapshot',
      'executionPort:t.executionPort', 'getWorkingDirectory:r(()=>e.workingDirectory']);
  }

  const discovery = `
    const XC=nodePath,sce=fs,eXs=".git",ace=fs,xSe=os,yy=nodePath,fmt="user_instructions_read_failed";
    const ${region('IXs=["AGENTS.md"]', ',Kkn=')},${region('FXs=new Set(["ENOENT","EISDIR","ENOTDIR"])', ';r(deo,')};
    const ${region('Kkn=class{', ';r(TSe,')};
    async ${fn('Hkn','async function d0t(')}
    async ${fn('tXs','async function nXs(')}
    ${fn('TSe','async function LXs(')}
    async ${fn('ueo','async function oz(')}

    const KPo=fs,ODn=os,Kx=nodePath,${region('RLa=".git"', ';r(Bwt,')};
    async ${fn('Bwt','var KPo,')}
    const ${region('fbe="SKILL.md"', ';r(dBe,')};
    ${fn('dBe','var fbe,')}
    const Pxe=fs,Uwt=nodePath;
    async ${fn('PX','var Pxe,')}
    const XB=fs,AA=nodePath,${region('NDn=1024',';r(Oxe,')};
    const ${region('WU=class extends Error','});function aht(')};
    ${fn('Oxe','var XB,AA,')}
    ${fn('Mbi','function gDc(')}

    const tOo=fs,nOo=os,Zx=nodePath,${region('QPo="commands"', ';r(rOo,')};
    async ${fn('rOo','var tOo,')}
    const QB=fs,hV=nodePath,${region('cOo=".md"', ';r(uOo,')};
    ${fn('uOo','var QB,hV,')}
    let commandOverrides={};
    const QBi=nodePath,xI=async()=>({config:{commandOverrides}}),j_=async()=>({commandRoots:[]});
    ${fn('fte','var zHe=')}
    ${fn('aht','var TVs,')}
    async ${fn('Y6t','var QBi,')}
    const ${region('TVs=/',';r(aht,')};
    const QXc=new Set(["init"]),${region('tQc=/not found/i',';r(r6i,')};
    ${fn('eQc','var n6i,')}
    async ${fn('r6i','var tQc,')}
    const Xbe=TSe,ixe=Oxe,myi=Mbi,NBt=Y6t,LBt=X6t,N4i=r6i;
  `;
  function verifyDiscovery() {
    includes(source, [
      'sessionLifecycleRestart:"session/lifecycle/restart"',
      'this.run(t,"restart",async()=>{await this.assertExists(t),await this.host.validateActivation(t,n),this.host.assertCanStop(t),await this.release(t,()=>this.host.release(t)),await this.activate(t,()=>this.host.activate(t,n))}',
    ]);
    includes(region('case so.sessionLifecycleRestart:', 'case so.sessionResume:'), [
      'i=bT(this.context)', 'await i.restart(n,o)',
    ]);
    includes(fn('bT', 'function z3t('), [
      'await SGe(e,{sessionId:t,workspace:n},{reusePersistedMessages:!0,persistedMessages:o})',
    ]);
    includes(fn('SGe', 'async function d5i('), [
      '_=await UQn(e,{...t,mode:h,model:void 0', 'await _.app.resume({persistedMessages:p})',
    ]);
    includes(region('async resolveContextSources(t){', 'async resolveEnvironment(t){'), [
      'await EXs({...t.userInstructions,workingDirectory:t.userInstructions.workingDirectory??n,projectRoot:t.userInstructions.projectRoot??i??void 0},o,this.env)',
      'userInstructions:c',
    ]);
    includes(fn('npi', 'function Ppe('), ['await o.resolveContextSources', 'createContextBuilderFromSnapshot(i']);
    includes(source, ['userInstructions:e.userInstructions', 'skills:this.skillLoadOutcome']);
    includes(fn('SSi', 'var wSi='), ['await Dbi(c);return Mbi(l)']);
    includes(fn('vDc', 'var Obi,'), ['await Bwt(e.workingDirectory,b)', 'new rze(b).discoverSkills',
      'Object.entries(c.skillOverrides??{}).filter(([,E])=>E.enable===!1)']);
    includes(source, ['await r6i(Hn,{additionalDirectories:e.additionalDirectories,env:e.env',
      'h=XDt({userInstructions:this.config.userInstructions']);
  }
  const roles = `
    const n4e="custom:", $c={safeParse:()=>({success:false})};
    const ${region('uOs=new Set(', ';r(pse,')};
    ${fn('Zct','var n4e,')}
    ${fn('pse','function PRr(')}
    ${fn('_zr','var wzr=')}
    const ${region('w$s=new Set(', ';r(dae,')};
    ${fn('dae','var w$s,')}
    const ${region('DRr=["general-purpose","Explore"]',';r(gdn,')};
    ${fn('gdn','var Xct,')}
    ${fn('dgn','var Qdt,')}
    ${fn('kSi','var SVn=')}
    const Kse=dae,w2=d2,kdn=aun,wdn=sun,dGe=yHe;
    async ${fn('d6i','function p6i(')}
    ${fn('fQc','function mQc(')}
    async ${fn('hQc','var u6i,')}
    const pW="EnterPlanMode",w_="ExitPlanMode",G5="Explore",Y4n="Agent",ZTe="Task",
      CL="LocalToolSearch",hw="ToolSearch";
    const ${region('kGa=new Set([Y4n,ZTe])', ',xGa=')};
    const ${region('Wbc=[pW,w_]', ';r($$n,')};
    const ${region('sB="RespondToCoordinator"', ',hGs=')};
    ${fn('HP','function E$e(')}
    ${fn('oqe','var YIe=')}
    ${fn('$$n','var Wbc,')}
    ${fn('Z9e','function hEe(')}
    ${fn('Z$n','async function cpe(')}
    ${fn('l1c','async function p1c(')}
    ${fn('Xbc','function Qbc(')}
    const ${region('Yd={zaiIndividualCodingPlan:', ';r(use,')};
    const ${region('RRr=["GLM-5.4"', ',hdn=RRr;')};
    const ${region('HEc="GLM-5.3-Flash"', ';r(KEc,')};
    ${fn('o4e','var RRr,')}
    ${fn('eg','var r$=')}
    ${fn('KEc','var HEc,')}
    const q4i=d6i,v5n=Z$n,kTc=l1c,h_c=Xbc,Zd=Yd,bfi=zhi;
  `;

  function verifyRoles() {
    includes(source, [
      'W=$?bVn($):await d6i({logger:h,storageRoot:D,workingDirectory:a',
      'let ia=await e.readSubagentRuntimeConfig(Hn),fl=bVn(ia)',
      'return{activeAgents:hEe([...e.runtimeConfig?.subagents?.profiles??[],...fl.profiles,...Eu]',
      'o.getAgentDefinitions??Rui(this.config.subagents?.profiles??[]',
      'k=r(()=>e.getAgentDefinitions?.().activeAgents??b,"getProfiles")',
      'let{profile:D,request:z}=V$n(k(),O)',
    ]);
    includes(fn('Mii','function '), [
      'allowedTools:Z$n(n.profile,e)', 'disallowedTools:n.profile.disallowedTools',
      'permissionMode:n.profile.permissionMode', 'systemPrompt:n.profile.systemPrompt',
    ]);
    includes(region('let l=Z9e(n.profile),p=n.profile.injectAgentsMd', 'let un=new f2(n.sessionId,'), [
      'zhi({profileSelection:n.profile.modelSelection',
      'applyDefaultModelRule:n.profile.source==="built-in"&&n.profile.inheritParentModel!==!0',
      'ie=await p1c.call(this,n,Y)', 'ge=l1c.call(this,n,ie.snapshot?.tools.map', 'm1c(n,ge,ie)',
      'c1c(this.getPlanEnabled()?"plan":this.config.mode,n.permissionMode,n.profile.permissionModeRestrictOnly===!0)',
      'Ie=Sk({mode:', 'h1c(this.skillPort,n.profile.skills,ot)', 'he=DMt({permissionBroker:this.permissionBroker',
    ]);
    includes(fn('h1c','async function cgi('), ['t&&t.length>0?new Set(t):void 0']);
    includes(region('J9n=class{static{r(this,"FilteredSkillPort")', ';r(cgi,'), [
      'o.skills.filter(a=>this.isAllowedSkill(a))', 'await this.resolveAllowedSkillRequestName(t,n)',
      'if(!o)throw new WU(t.name)',
    ]);
    const child = region('let un=new f2(n.sessionId,', 'traceContext:n.traceContext});t.add(un)');
    includes(child, [
      'taskType:"subagent_child"', '...Ie', 'modelSelection:eg(k)', 'subagentContext:{agentPrompt:j??"",...p?{userInstructions:p}:{}}',
      'toolAllowlist:ge', 'subagents:{backgroundBashMaxMs:this.config.subagents?.backgroundBashMaxMs,enabled:!1',
      '...he', 'coordinatorResponsePort:Qhi(', 'executionPort:e.executionPort', '...ie.deps',
    ]);
    includes(fn('asi','var csi='), [
      'e.requestPermission({...n,sessionId:t.parentSessionId,origin:n.origin??OMt(t,n.turnId)},o)',
    ]);
    const hookPorts = /\b(?:hooks|hookRunner|workspaceHookSnapshot|workspaceHookAdmission|sessionMailboxPort):/;
    for (const section of [child,fn('Sk','function '),fn('p1c','function '),fn('DMt','function '),
      region('async createChildMcpAccess(t,n,o={})','beginShutdown()')]) {
      assert.doesNotMatch(section, hookPorts);
    }
  }
  return { hooks, lifecycle, failure, shell, verifyHooks, discovery, verifyDiscovery, roles, verifyRoles };
};
