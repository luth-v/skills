// Load this trusted skill file with functions.exec. No remote text is evaluated.
(async function cookMac(tools, request, dir = '~/.agents/skills/cook/scripts') {
  const quote = s => "'" + String(s).replaceAll("'", "'\\''") + "'"
  async function shell(cmd) {
    let r = await tools.exec_command({cmd, yield_time_ms: 30000, max_output_tokens: 8000})
    let output = r.output
    while (r.session_id) {
      r = await tools.write_stdin({session_id:r.session_id, chars:'', yield_time_ms:30000})
      output += r.output
    }
    if (r.exit_code !== 0) throw Error(output.trim().split('\n').at(-1) || 'command failed')
    return output.trim()
  }
  const transfer = (...args) => shell('python3 -B ' + dir + '/transfer.py ' + args.map(quote).join(' '))
  const api = async (name, args) => {
    const r = await tools['mcp__t3_code__' + name](args)
    if (!r.structuredContent) {
      const raw = r.content?.[0]?.text || name
      let code
      try { code = JSON.parse(raw).code } catch {}
      throw Object.assign(Error(raw), {code})
    }
    return r.structuredContent
  }
  const choose = (local, mac, force) => {
    if (!mac || !(mac.memoryAvailableGb >= 5) || !(mac.diskFreeGb >= 10) ||
        mac.cpuUsedPercent == null || mac.cpuUsedPercent >= 60 ||
        !['cpu','io','disk','memory'].every(k => mac.pressure?.[k] === 'none')) return 'mac busy'
    if (force) return 'mac'
    return local.length === 3 && local.every(x => x &&
      (x.cpuUsedPercent >= 75 || ['elevated','severe'].includes(x.pressure?.memory)))
      ? 'mac' : 'linux has capacity'
  }
  if (request.op === 'simulate') return choose(request.local, request.mac, request.force)
  const fallback = reason => ({route:request.mode === 'mac' ? 'stop' : 'local', reason})
  if (request.mode === 'local') return fallback('forced local')
  const {op, id, threadId, runId} = request
  if (op === 'start') {
    if (!['auto','mac'].includes(request.mode)) throw Error('unknown machine mode')
    let job, target, environmentId
    try {
      if (request.safe !== true || request.model !== 'gpt-6.3-astra' || request.provider !== 'codex')
        return fallback('workspace, provider or task outside scope')
      if (!/^[a-f0-9]{40}$/.test(request.base)) return fallback('invalid base')
      const source = JSON.parse(await transfer('inspect',request.workspace))
      environmentId = source.environmentId
      if (!environmentId) return fallback('outside configured scope')
      const links = (await api('t3_environment_links', {})).links
      if (!links.some(x => x.environmentId === environmentId && x.status === 'reachable' &&
                           x.access !== 'read-only')) return fallback('Mac unavailable')
      const local = []
      if (request.mode !== 'mac') {
        for (let i=0; i<3; i++) {
          if (i) await new Promise(resolve => setTimeout(resolve, 3000))
          local.push((await api('t3_environment_read', {})).machine)
        }
      }
      const mac = (await api('t3_environment_read', {environmentId})).machine
      const decision = choose(local, mac, request.mode === 'mac')
      if (decision !== 'mac') return fallback(decision)
      const running = await api('t3_thread_list', {environmentId,allProjects:true,
        includeSubagents:true,statuses:['preparing','queued','starting','running','waiting']})
      if (running.threads.length) return fallback('Mac occupied')
      const caps = await api('orchestrator_capabilities',{environmentId,search:request.model})
      if (!caps.providers.some(p=>p.providerInstanceId === request.provider &&
          p.models.some(m=>m.id === request.model))) return fallback('model unavailable')
      const key = await shell('python3 -c "import uuid;print(uuid.uuid4().hex[:16])"')
      job = JSON.parse(await transfer('prepare',key,request.workspace,request.handoff,
                                      request.base,request.stage,JSON.stringify(source)))
      let binding = job.project
      if (!binding) {
        const created = await api('t3_project_create', {environmentId,
          title:'cook-'+job.scope+'-'+job.repo.split('/').pop()})
        if (created.commitError || !created.id || !created.workspaceRoot)
          throw Error('Mac project initialization failed')
        binding = {projectId:created.id,macRoot:created.workspaceRoot}
      }
      target = {environmentId,projectId:binding.projectId}
      const project = await api('t3_project_read', target)
      if (!binding.projectId || !binding.macRoot || project.workspaceRoot !== binding.macRoot ||
          project.archivedAt || project.deletedAt || project.scripts?.some(s=>s.runOnWorktreeCreate))
        throw Error('unavailable Mac project')
      await transfer('bind',job.id,target.projectId,binding.macRoot)
    } catch (e) {
      if (job) {
        try { await transfer('close',job.id) }
        finally { await transfer('release',job.id) }
      }
      return fallback(String(e))
    }
    const home = '$HOME/.local/state/cook/' + job.branch
    const message = [
      '!nopii Cook ' + request.stage + ' on the Mac. No nested agents or T3 orchestration tools.',
      'No nested agents and no T3 orchestration tools (delegate_task, task_*, t3_thread_*, create_threads, schedule_task).',
      'Load requested skills with the skill tool or read ~/.agents/skills/<skill>/SKILL.md. Stop if unavailable.',
      'Use only this T3 worktree on branch '+job.branch+'. Before any edits run these commands together:',
      'set -eu; umask 077; d="'+home+'"; mkdir -p "$HOME/.local/state/cook"; mkdir "$d"',
      'cp "$HOME/'+job.path+'" "$d/worker.pyz"',
      'echo "'+job.sha+'  $d/worker.pyz" | shasum -a 256 -c -',
      'python3 "$d/worker.pyz" start',
      'On any setup failure stop. Read the resulting '+home+'/plan.md and repository instructions.',
      job.scope === 'mkr' ? 'Read ~/work/mkr/AGENTS.md for Mekari instructions.' :
        'Use the workspace rules in the handoff and the repository instructions.',
      'Linux input '+job.sourceRef+' at '+job.base+'. Mac HEAD is only an isolation base.',
      'Your checkout is the handoff WORKSPACE. The index is the synced input tree '+job.tree+
        '. Do not restore, reset, checkout, commit, push, or edit outside this worktree.',
      request.stage === 'fix' ? 'Fix must-fix findings only. Report Fixed by file and Leftovers.' :
        'Implement the handoff scope only. Report any open questions.',
      'Source "$HOME/.local/share/mkr-worker/activate.sh" before checks. Run applicable tests. Clean your generated artifacts only.',
      'Check all changed and untracked files for secrets or unrelated data before export. Stop if any. No publishing.',
      'Run python3 "'+home+'/worker.pyz" finish in one terminal call with max_output_tokens 120000.',
      'Do not retype the patch. Report test results, changed files, questions and the printed SHA256. Leave work intact for pickup.'
    ].join('\n')
    const launch = {...target,clientRequestId:job.branch,title:'Cook · '+job.branch,
      generateTitle:false, message,modelSelection:{instanceId:request.provider,model:request.model,
        options:{reasoningEffort:request.effort || 'high'}},
      workspaceStrategy:{type:'worktree',branch:job.branch,baseRef:'HEAD',startFromOrigin:false}}
    // An ambiguous launch is never permission to run a second builder.
    try {
      const r = await api('t3_thread_launch', launch)
      return {route:'mac',id:job.id,environmentId,threadId:r.threadId,runId:r.runId,link:r.link}
    } catch (e) {
      if (e.code === 'invalid_request') {
        try { await transfer('close', job.id) }
        finally { await transfer('release', job.id) }
        return fallback(String(e))
      }
      return {route:'reconcile',id:job.id,reason:String(e),launch}
    }
  }
  if (!threadId || !/^[a-f0-9]{16}$/.test(id)) throw Error('missing job identity')
  const record = JSON.parse(await shell('cat ~/.local/state/cook/mac/'+id+'.json'))
  const {environmentId,projectId,macRoot} = record
  const thread = {environmentId, threadId}
  if (op === 'collect') {
    if (record.result) return record.result
    let cursor, patch
    do {
      const r = await api('t3_thread_read',{...thread,view:'activity',limit:40,maxCharsPerItem:20000,beforePosition:cursor})
      if (!runId || r.recentRuns.find(x=>x.runId===runId)?.status !== 'completed' ||
          r.thread.projectId !== projectId || r.thread.branch !== record.branch)
        throw Error('wrong or incomplete worker')
      for (const item of [...r.items].reverse()) {
        if (item.type !== 'command_execution' || item.runId !== runId ||
            !item.text?.includes('COOK_PATCH '+id+' ')) continue
        let text = item.text, offset = item.nextTextOffset
        while (offset != null && text.length < 130000) {
          const more = (await api('t3_thread_read',{...thread,view:'activity',itemId:item.itemId,
            textOffset:offset,maxCharsPerItem:20000})).items[0]
          if (more.nextTextOffset === offset) throw Error('missing output')
          text += more.text
          offset = more.nextTextOffset
        }
        patch = text.match(new RegExp('^COOK_PATCH '+id+' ([a-f0-9]{64}) ([A-Za-z0-9+/=]+)$','m'))
        if (patch) break
      }
      cursor = r.earlierPosition
    } while (!patch && cursor != null)
    if (!patch) throw Error('no complete patch; preserve worker')
    const report = await api('t3_thread_read',{...thread,limit:10,maxCharsPerItem:20000})
    if (!report.items.some(i => i.type === 'assistant_message' && i.runId === runId &&
        i.text?.toLowerCase().includes(patch[1]))) throw Error('missing matching SHA in worker report')
    return JSON.parse(await transfer('apply',id,patch[1],patch[2]))
  }
  if (op === 'close') return transfer('close',id)
  if (op === 'clean') {
    const r = await api('t3_thread_read',{...thread,limit:1})
    if (!record.result || r.thread.branch !== record.branch || r.thread.projectId !== projectId)
      throw Error('not the collected worktree')
    return api('t3_thread_send',{...thread,clientRequestId:'clean-'+id,
      message:'!nopii Linux verified and applied the result. Cleanup only. Run python3 "$HOME/.local/state/cook/cook-'+id+
        '/worker.pyz" clean '+record.result.sha+'. On failure preserve everything. On success show git status --porcelain --ignored, verify clean and HEAD is an ancestor of the primary checkout HEAD, then from '+quote(macRoot)+
        ' run git worktree remove on your exact worktree (no force), delete only your merged branch with git branch -d '+record.branch+
        ', remove only this job’s worker.pyz, plan.md and state.json, and verify removal. No other edits or agents.'})
  }
  if (op === 'retire') {
    const r = await api('t3_thread_read',{...thread,limit:1})
    if (r.thread.branch !== 'cook-'+id || r.thread.projectId !== projectId) throw Error('wrong worker')
    if (request.verifiedClean !== true) throw Error('verify cleanup before archive')
    await api('t3_thread_organize',{...thread,action:'archive'})
    return transfer('release',id)
  }
  throw Error('unknown operation')
})
