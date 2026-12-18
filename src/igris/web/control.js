'use strict';
let state=null,session=null,pendingHistory=false,loggedOut=false;
const byId=id=>document.getElementById(id);
const show=(id,value)=>{byId(id).textContent=typeof value==='string'?value:JSON.stringify(value,null,2);};
const retryIds=new Map();
async function api(path,data){let retryKey=null;if(data!==undefined&&['/api/chat','/api/prepare'].includes(path)){retryKey=JSON.stringify([path,data]);if(!retryIds.has(retryKey)&&retryIds.size>=8)throw new Error('Resolve pending transport retries before submitting more tasks.');if(!retryIds.has(retryKey))retryIds.set(retryKey,crypto.randomUUID().replaceAll('-',''));data={...data,request_id:retryIds.get(retryKey)};}const options={credentials:'same-origin',cache:'no-store'};if(data!==undefined){options.method='POST';options.headers={'Content-Type':'application/json','X-IGRIS-CSRF':state.csrf};options.body=JSON.stringify(data);}const response=await fetch(path,options);const value=await response.json();if(loggedOut)throw new Error('Logged out; restart IGRIS manually.');if(retryKey)retryIds.delete(retryKey);if(!response.ok)throw new Error(value.error||'Request failed');return value;}

function summary(view){const rows=[
'Assistant: '+view.igris.state.replaceAll('_',' '),
'Guardian: default deny; '+(view.guardian.tools_profile_configured?'restricted tools configured':'no read-only tools profile'),
'Specialist: '+(view.components.specialists.active||view.components.specialists.status.replaceAll('_',' ')),
'Foreground: '+view.foreground.state.replaceAll('_',' '),
'Ops Pilot: '+(view.components.ops_pilot.lifecycle?.status||view.components.ops_pilot.status).replaceAll('_',' ')+(view.components.ops_pilot.mode?' ('+view.components.ops_pilot.mode.replaceAll('_',' ')+')':'')+((view.components.ops_pilot.last_result?.observation?.health||view.components.ops_pilot.last_result?.health)?'; last probe '+(view.components.ops_pilot.last_result.observation?.health||view.components.ops_pilot.last_result.health):''),
'Voice: separate native interface. Text chat requires a prepared Hermes runtime.',
'Stored conversations: '+view.memory.session_count,
'Free runtime storage: '+(view.resources.disk_free_bytes/(1024**3)).toFixed(1)+' GiB'];
if(view.components.ops_pilot.observed_at)rows.push('Last Ops check: '+new Date(view.components.ops_pilot.observed_at*1000).toLocaleString());
byId('overview').replaceChildren(...rows.map(text=>{const item=document.createElement('li');item.textContent=text;return item;}));}
function featureControls(view) {
  const enabled = view.components.specialists.status !== 'disabled';
  byId('specialist').hidden = !enabled;
  show('role-help', enabled
    ? 'Choose a role, describe the task and review the request. Specialists advise only.'
    : 'For advisory roles, use python3 start.py start on a prepared host.');
  const ops = view.components.ops_pilot;
  const available = Boolean(ops.target_container_id);
  const onDemand = ops.mode === 'on_demand';
  byId('ops').hidden = !available;
  byId('ops-start').hidden = byId('ops-stop').hidden = !available || onDemand;
  show('ops-help', !available
    ? 'Use python3 start.py ops on a prepared Linux x86-64 host for a disposable demo.'
    : onDemand ? 'Approve one read-only probe. The connector stops after the check.'
    : 'Approve the connector start, then approve each read-only probe separately.');
  byId('mode').querySelector('option[value="tools"]').disabled = !view.guardian.tools_profile_configured;
}
function taskSummary(jobs) {
  const items = jobs.slice(-8).reverse().map(job => {
    const item = document.createElement('li');
    const blocked = job.status === 'blocked';
    const status = blocked ? job.status : (job.task?.status || job.status);
    const operation = job.review?.action?.operation || job.kind;
    item.textContent = operation + ': ' + status.replaceAll('_', ' ');
    if (blocked && job.kind === 'chat' && job.result?.mission?.message) {
      item.textContent += ' — ' + job.result.mission.message;
    }
    return item;
  });
  byId('task-summary').replaceChildren(...items);
}

let factFingerprint='';
async function renderFacts(){const enabled=state.memory.semantic_backend!=='disabled';byId('facts-panel').hidden=!enabled;if(!enabled||!session)return;show('fact-status','Lookup backend: '+state.memory.semantic_backend.replaceAll('_',' '));const result=await api('/api/facts/'+session);const fingerprint=JSON.stringify([session,result.facts]);if(fingerprint===factFingerprint)return;factFingerprint=fingerprint;const parent=byId('facts');parent.replaceChildren();for(const fact of result.facts){const article=document.createElement('article');article.className='approval';const title=document.createElement('p');title.textContent=fact.classification+': '+fact.text;const evidence=document.createElement('p');evidence.textContent='Evidence: '+(fact.evidence||'Not verified');const label=document.createElement('label');label.textContent='Proposed correction (invalidates previous factual evidence)';const edit=document.createElement('textarea');edit.maxLength=512;edit.value=fact.text;label.append(edit);article.append(title,evidence,label);for(const kind of ['correct','delete']){const button=document.createElement('button');button.textContent=kind==='correct'?'Prepare correction':'Prepare deletion';button.addEventListener('click',async()=>{try{const argumentsValue={kind,conversation_id:session,id:fact.id,revision:fact.revision};if(kind==='correct')argumentsValue.text=edit.value;await api('/api/prepare',{operation:'memory.manage',arguments:argumentsValue});show('message','Memory change queued for exact approval.');}catch(error){report(error);}});article.append(button);}parent.append(article);}}
function report(error){show('message',error.message||String(error));}
async function history() {
  if (!session || pendingHistory) return;
  const selected = session;
  pendingHistory = true;
  try {
    const result = await api('/api/history/' + selected);
    if (selected !== session || loggedOut) return;
    const rows = result.history.map(row => {
      const node = document.createElement('div');
      const user = row.role === 'user';
      node.className = 'message ' + (user ? 'from-user' : 'from-igris');
      const label = document.createElement('strong');
      label.textContent = user ? 'You' : 'IGRIS';
      const content = document.createElement('p');
      content.textContent = row.content;
      node.append(label, content);
      return node;
    });
    const box = byId('history');
    if (box.dataset.session !== selected || box.dataset.count !== String(rows.length) ||
        box.lastChild?.textContent !== rows.at(-1)?.textContent) {
      box.replaceChildren(...rows);
      box.dataset.session = selected;
      box.dataset.count = String(rows.length);
      box.scrollTop = box.scrollHeight;
    }
    byId('starters').hidden = rows.length > 0;
  } catch (error) { report(error); }
  finally {
    pendingHistory = false;
    if (selected !== session && session && !loggedOut) history();
  }
}
function renderApprovals(){const parent=byId('approvals');parent.replaceChildren();for(const pending of state.pending_approvals||[]){const review=pending.review;const box=document.createElement('div');box.className='approval';const details=document.createElement('pre');details.textContent=JSON.stringify({decision_deadline:new Date(pending.decision_deadline_unix*1000).toISOString(),review},null,2);const label=document.createElement('label');label.textContent='Digest confirmation: '+review.action_sha256.slice(0,12);const input=document.createElement('input');input.autocomplete='off';input.maxLength=12;label.append(input);box.append(details,label);for(const approve of [true,false]){const button=document.createElement('button');button.textContent=approve?'Approve exact action':'Reject';button.addEventListener('click',async()=>{try{await api('/api/decision',{mission_id:review.mission_id,source:pending.source,approve,action_sha256:review.action_sha256,confirmation:input.value});show('message','Decision queued.');await refresh();}catch(error){report(error);}});box.append(button);}parent.append(box);}}
let approvalFingerprint='';
async function refresh(){if(loggedOut)return;try{const nextState=await api('/api/state');if(loggedOut)return;state=nextState;const {csrf,jobs,errors,audit,tool_audit,sessions,pending_approvals,specialist_choices,...publicStatus}=state;show('status',publicStatus);summary(publicStatus);const owner=Boolean(csrf);byId('owner').hidden=!owner;byId('stop').hidden=!owner;byId('logout').hidden=!owner;if(!owner)return;featureControls(publicStatus);chatProgress(jobs);show('jobs',jobs);taskSummary(jobs);show('errors',errors.length?errors:'No recorded errors.');show('audit',{actions:audit,tools:tool_audit});const chooser=byId('session');if(!chooser.options.length||JSON.stringify([...chooser.options].filter(o=>o.value).map(o=>o.value))!==JSON.stringify(sessions.map(s=>s.id))){const blank=document.createElement('option');blank.value='';blank.textContent='New chat';chooser.replaceChildren(blank,...sessions.map((row,index)=>{const option=document.createElement('option');option.value=row.id;option.textContent='Conversation '+(sessions.length-index)+' · '+row.id.slice(0,6);return option;}));if(!sessions.some(s=>s.id===session))session=null;chooser.value=session||'';}
if(!byId('role').options.length)for(const choice of specialist_choices){const option=document.createElement('option');option.value=choice.role;option.textContent=choice.role+' — '+choice.focus;byId('role').append(option);}
const fingerprint=JSON.stringify(pending_approvals);if(fingerprint!==approvalFingerprint){renderApprovals();approvalFingerprint=fingerprint;}await history();await renderFacts();}catch(error){report(error);}finally{schedule();}}
byId('new').addEventListener('click',async()=>{try{const result=await api('/api/session',{});session=result.conversation_id;await refresh();byId('session').value=session;}catch(error){report(error);}});
byId('session').addEventListener('change',()=>{session=byId('session').value||null;byId('history').replaceChildren();byId('starters').hidden=false;show('chat-state','');history();renderFacts().catch(report);});
let activeChat = null;
function setBusy(busy) {
  for (const id of ['send','session','new','language','mode']) byId(id).disabled = busy;
}
function chatProgress(jobs) {
  if (!activeChat) return;
  const job = jobs.find(row => row.id === activeChat.id);
  if (!job) {
    if (Date.now() - activeChat.since > 15000) {
      if (!byId('prompt').value) byId('prompt').value = activeChat.draft;
      show('chat-state','Task status unavailable. Check your history before retrying.');
      activeChat = null;
      setBusy(false);
    }
    return;
  }
  if (['queued','running','awaiting_approval'].includes(job.status)) {
    show('chat-state', job.status === 'awaiting_approval' ?
      'Review the action under Guardian approvals.' : 'IGRIS is working on your question…');
    return;
  }
  if (job.result?.saved) {
    show('chat-state', 'Reply saved. You can ask a follow-up.');
  } else {
    if (!byId('prompt').value) byId('prompt').value = activeChat.draft;
    show('chat-state', job.result?.mission?.message || 'No verified reply. Check the task details.');
  }
  activeChat = null;
  setBusy(false);
}
const starters = {
  interview: 'Interview me for a DevOps role. Ask one realistic AWS or Kubernetes question at a time. Wait for my answer and help me improve it.',
  trouble: 'Help me troubleshoot this incident. Start with a safe diagnostic check and explain what the result means. Symptoms: ',
  explain: 'Explain this in simple words with one practical example: '
};
for (const [id, prompt] of Object.entries(starters)) {
  byId(id).addEventListener('click', () => {
    if (!byId('prompt').value) byId('prompt').value = prompt;
    byId('prompt').focus();
  });
}
byId('prompt').addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!byId('send').disabled) byId('chat').requestSubmit();
  }
});
byId('chat').addEventListener('submit',async event => {
  event.preventDefault();
  if (byId('send').disabled || !state?.csrf) return;
  const draft = byId('prompt').value;
  if (!draft.trim()) return;
  const lang = byId('language').value;
  const mode = byId('mode').value;
  const prompt = lang && mode === 'chat' ? 'Reply in ' + lang + '.\n' + draft : draft;
  if (prompt.length > 4096 || new TextEncoder().encode(prompt).length > 8192) {
    show('chat-state','Please shorten your message.'); return;
  }
  setBusy(true);
  show('chat-state', 'Sending…');
  try {
    if (!session) session = (await api('/api/session',{})).conversation_id;
    const job = await api('/api/chat',{conversation_id:session,prompt,mode});
    activeChat = {id:job.job_id,draft,since:Date.now()};
    if (byId('prompt').value === draft) byId('prompt').value = '';
    await refresh();
  } catch (error) {
    setBusy(false);
    show('chat-state', error.message);
  }
});
byId('specialist').addEventListener('submit',async event=>{event.preventDefault();try{await api('/api/prepare',{operation:'specialists.reason',arguments:{role:byId('role').value,context:byId('context').value}});show('message','Specialist request queued for preparation.');}catch(error){report(error);}});
for(const [id,action] of [['ops-start','start'],['ops','monitor'],['ops-stop','stop']])byId(id).addEventListener('click',async()=>{try{const ops=state.components.ops_pilot;if(!ops.target_container_id)throw new Error('No approved disposable Ops target configured.');await api('/api/prepare',{operation:'ops.lifecycle',arguments:{action,container_id:ops.target_container_id,mode:ops.mode}});show('message','Component action queued for exact owner review.');}catch(error){report(error);}});
byId('cancel-task').addEventListener('click',async()=>{try{const active=state.foreground.active;if(!active)throw new Error('No foreground task is active.');await api('/api/cancel',{task_id:active.task_id});show('message','Cancellation requested; waiting for verified cleanup.');await refresh();}catch(error){report(error);}});
byId('stop').addEventListener('click',async()=>{try{await api('/api/stop',{});show('message','Stop requested. Wait for stopped status; restart is manual.');await refresh();}catch(error){report(error);}});
byId('logout').addEventListener('click',async()=>{try{await api('/api/logout',{});loggedOut=true;activeChat=null;show('chat-state','');clearTimeout(pollTimer);retryIds.clear();document.getElementById('owner').hidden=true;for(const id of ['jobs','errors','audit','facts','task-summary'])byId(id).replaceChildren();for(const id of ['prompt','context','fact-text','fact-evidence'])byId(id).value='';byId('history').replaceChildren();byId('approvals').replaceChildren();show('status','Logged out. Owned work is stopping. Restart IGRIS manually to sign in again.');state=null;session=null;}catch(error){report(error);}});
let pollTimer=null;
function schedule(){clearTimeout(pollTimer);if(loggedOut)return;const active=state?.foreground?.active||state?.jobs?.some(job=>['queued','running','awaiting_approval'].includes(job.status));pollTimer=setTimeout(()=>{if(!document.hidden)refresh();else schedule();},active?2000:10000);}
refresh();

byId('save-fact').addEventListener('submit',async event=>{event.preventDefault();try{if(!session)throw new Error('Create or select a conversation first.');await api('/api/prepare',{operation:'memory.manage',arguments:{kind:'save',conversation_id:session,category:byId('fact-category').value,text:byId('fact-text').value,classification:byId('fact-classification').value,evidence:byId('fact-evidence').value}});show('message','Fact queued for owner review. It is not saved yet.');}catch(error){report(error);}});
