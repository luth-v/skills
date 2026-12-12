const fs = require('node:fs')
const assert = require('node:assert/strict')
const test = require('node:test')
const route = eval(fs.readFileSync(__dirname + '/../scripts/route.js','utf8'))
const mac = {cpuUsedPercent:3, memoryAvailableGb:6,diskFreeGb:100,
  pressure:{cpu:'none',memory:'none',io:'none',disk:'none'}}
const sample = (load, overrides={},force=false) => route({}, {op:'simulate',
  local:load.map(cpuUsedPercent=>({cpuUsedPercent})),mac:{...mac,...overrides},force})
test('requires sustained pressure, not a spike', async()=>{
  assert.equal(await sample([75,90,95]),'mac')
  assert.equal(await sample([88,63,95]),'linux has capacity')
  assert.equal(await sample([80]),'linux has capacity')
  assert.equal(await sample([0],{},true),'mac')
  assert.equal(await route({}, {op:'simulate',local:Array(3).fill({pressure:{memory:'elevated'}}),mac}),'mac')
})
test('even forced jobs respect worker capacity',async()=>{
  for(const bad of [{memoryAvailableGb:4.9},{diskFreeGb:9},{cpuUsedPercent:60},
    {pressure:{...mac.pressure,io:'severe'}},{memoryAvailableGb:undefined}])
    assert.equal(await sample([90,90,90],bad,true),'mac busy')
})
test('force local does not probe the other machine',async()=>{
  assert.equal((await route({}, {op:'start',mode:'local'})).route,'local')
})
const request={op:'start',mode:'auto',workspace:'/mkr/repo/.worktrees/test',base:'a'.repeat(40),
  provider:'codex',model:'gpt-6.3-astra',safe:true}
const fake={exec_command:async({cmd})=>cmd.includes('/slop/other/') ? {exit_code:1,output:'outside scope'} :
    {exit_code:0,output:'{"repo":"/mkr/repo","environmentId":"mac"}'},
  mcp__t3_code__t3_environment_links:async()=>({structuredContent:{links:[]}})}
test('offline and unapproved jobs do not launch',async()=>{
  assert.equal((await route(fake,request)).route,'local')
  assert.equal((await route(fake,{...request,mode:'mac'})).route,'stop')
  assert.match((await route(fake,{...request,workspace:'/slop/other/.worktrees/test'})).reason,/scope/)
  assert.match((await route(fake,{...request,safe:false})).reason,/scope/)
})
test('checksum handover refuses results from a different branch', async()=>{
  const mock = {...fake,
    exec_command: async()=>({exit_code:0,output:'{"branch":"cook-123","projectId":"project"}'}),
    mcp__t3_code__t3_thread_read:async()=>({structuredContent:{
      thread:{branch:'wrong-branch',projectId:'project'},
      recentRuns:[{runId:'run',status:'completed'}]}})}
  await assert.rejects(route(mock,{op:'collect',id:'abcd1234abcd1234',threadId:'thread',runId:'run'}),/wrong or incomplete/)
})
test('invalid request releases the slot, ambiguous launch preserves it',async()=>{
  for(const code of ['invalid_request','timeout']){
    const calls=[]
    const wrapped=structuredContent=>async()=>({structuredContent})
    const mock={
      exec_command:async({cmd})=>{
        calls.push(cmd)
        let output=''
        const source={repo:'/amy/repo',scope:'amy',environmentId:'mac'}
        if(cmd.includes("'inspect'")) output=JSON.stringify(source)
        if(cmd.includes('uuid')) output='abcd1234abcd1234'
        if(cmd.includes("'prepare'")) output=JSON.stringify({...source,project:code==='timeout'?{projectId:'p',macRoot:'/mac/repo'}:null,id:'abcd1234abcd1234',branch:'cook-abcd1234abcd1234'})
        return {exit_code:0,output}
      },
      mcp__t3_code__t3_environment_links:wrapped({links:[{environmentId:'mac',status:'reachable',access:'full-access'}]}),
      mcp__t3_code__t3_environment_read:wrapped({machine:mac}),
      mcp__t3_code__t3_project_create:async args=>{
        calls.push('create')
        assert.deepEqual(args,{title:'cook-amy-repo',environmentId:'mac'})
        return {structuredContent:{id:'p',workspaceRoot:'/mac/repo'}}
      },
      mcp__t3_code__t3_project_read:wrapped({workspaceRoot:'/mac/repo'}),
      mcp__t3_code__t3_thread_list:wrapped({threads:[]}),
      mcp__t3_code__orchestrator_capabilities:wrapped({providers:[{providerInstanceId:'codex',models:[{id:request.model}]}]}),
      mcp__t3_code__t3_thread_launch:async()=>({content:[{text:JSON.stringify({code})}]})
    }
    const result=await route(mock,{...request,mode:'mac'})
    assert.equal(calls.includes('create'),code==='invalid_request')
    assert.ok(calls.some(c=>c.includes("'bind'")))
    if(result.launch) {
      assert.equal(result.launch.workspaceStrategy.baseRef,'HEAD')
      assert.ok(result.launch.message.startsWith('!nopii'))
      assert.ok(!result.launch.message.includes('work/mkr/AGENTS'))
    }
    assert.equal(result.route,code==='invalid_request'?'stop':'reconcile')
    assert.equal(calls.some(c=>c.includes("'release'")),code==='invalid_request')
  }
})
