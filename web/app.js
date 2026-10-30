import {audioSummary,mountAudioContext,mountAudioEditor,mountAudioReview} from './audio-workspace.js';

const app=document.querySelector('#app');
const $=(s,root=document)=>root.querySelector(s);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pretty=v=>JSON.stringify(v,null,2),chars=v=>[...v].length,base='/api/v2/owner';
let token='',tasks=[],selected=null,creating=false,createKind='text.replace',guest=null,toastTimer;
let disposers=[];
const labels={'text.replace':'Text replacement','json.fields':'Field edits','audio.record':'Audio recording'};
const kindLabel=k=>labels[k]||k;
const base64=bytes=>{let s='';for(let i=0;i<bytes.length;i+=0x8000)s+=String.fromCharCode(...bytes.subarray(i,i+0x8000));return btoa(s);};
function toast(message){const el=$('#toast');el.textContent=message;el.classList.add('visible');clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove('visible'),3500);}
async function api(path,{owner=false,body,...options}={}){
  const url=new URL(path,location.origin);if(url.origin!==location.origin)throw new Error('Requests must stay on this workspace server.');
  const headers=new Headers(options.headers||{});if(owner)headers.set('Authorization',`Bearer ${token}`);
  if(body!==undefined){headers.set('Content-Type','application/json');options.body=JSON.stringify(body);}
  const response=await fetch(url,{...options,headers,cache:'no-store'});
  if(!response.ok){let data;try{data=await response.json();}catch{data={error:`Request failed (${response.status}).`};}const error=new Error(data.error||'Request failed.');error.code=data.code;error.status=response.status;throw error;}return response;
}
const json=async(path,options)=>(await api(path,options)).json();
const errorHTML=m=>`<div class="error" role="alert">${esc(m)}</div>`;
function setError(root,message){let el=$('.local-error',root);if(!el){el=document.createElement('div');el.className='local-error';root.prepend(el);}el.innerHTML=message?errorHTML(message):'';}
function disposePage(){disposers.forEach(f=>{try{f();}catch{}});disposers=[];}
function keep(resource){if(typeof resource==='function')disposers.push(resource);else if(resource?.dispose)disposers.push(()=>resource.dispose());}
function pill(status){return `<span class="pill ${['open','pending','accepted','applied','prepared'].includes(status)?'green':''}">${esc(status)}</span>`;}
function helpers(owner,root,changed=()=>{},newDraft=()=>{}){return {esc,base64,api:path=>api(path,{owner}),error:m=>setError(root,m),changed,newDraft};}
function linkWarning(link){return ['localhost','127.0.0.1','[::1]'].includes(new URL(link,location.origin).hostname)?'This localhost link works only on this computer. Another device needs an accessible HTTPS address.':'Anyone with this link can view the shared context and contribute until it expires or is closed.';}
const codeBlock=v=>`<pre class="content-code">${esc(pretty(v))}</pre>`;
function textCompare(before,after){return `<div class="comparison"><div><span class="meta-label">BEFORE</span><div class="text-content">${esc(before)}</div></div><div><span class="meta-label">AFTER</span><div class="text-content">${esc(after)}</div></div></div>`;}
function fieldTable(fields,values=null){return `<div class="field-table">${fields.map(f=>`<div class="field-table-row"><div><strong>${esc(f.label||f.path)}</strong></div><div class="field-value">${esc(pretty(f.value))}${values?`<span class="change-arrow">→</span><strong>${esc(pretty(values[f.path]))}</strong>`:''}</div></div>`).join('')}</div>`;}

const renderers={
  'audio.record':{summary:audioSummary,context:mountAudioContext,editor:mountAudioEditor,review:mountAudioReview},
  'text.replace':{
    summary:c=>`${chars(c.text)} characters`,
    context:(task,root)=>{root.innerHTML=`<div class="text-content source-passage">${esc(task.context.text)}</div>`;},
    editor:(task,root,h)=>{
      const original=task.context.text,limit=task.context.max_length;
      root.innerHTML=`<details class="source-context"><summary>Original passage</summary><div class="text-content">${esc(original)}</div></details><label class="field"><span>Your replacement</span><textarea class="prose-editor" aria-label="Your replacement">${esc(original)}</textarea></label><p class="hint" data-count></p>`;
      const input=$('textarea',root),counter=$('[data-count]',root);const update=()=>{counter.textContent=`${chars(input.value)} / ${limit} characters`;h.changed();};input.oninput=update;counter.textContent=`${chars(input.value)} / ${limit} characters`;
      return {ready:()=>true,dirty:()=>input.value!==original,collect:()=>{if(chars(input.value)>limit)throw new Error(`Keep the replacement within ${limit} Unicode characters.`);return {result:{replacement:input.value},assets:{}};},lock:v=>input.disabled=v,freeze:(v=true)=>input.readOnly=v};
    },
    review:(task,sub,root)=>{root.innerHTML=textCompare(task.context.text,sub.result.replacement);return {options:()=>({})};}
  },
  'json.fields':{
    summary:c=>`${c.fields.length} ${c.fields.length===1?'field':'fields'}`,
    context:(task,root)=>{root.innerHTML=fieldTable(task.context.fields);},
    editor:mountFieldsEditor,
    review:(task,sub,root)=>{root.innerHTML=fieldTable(task.context.fields,sub.result.values);return {options:()=>({})};}
  }
};
const fallback={
  summary:()=> 'Structured contribution',
  context:(task,root)=>{root.innerHTML=codeBlock(task.context);},
  editor:(task,root,h)=>{root.innerHTML=`<details class="source-context"><summary>Shared context</summary>${codeBlock(task.context)}</details><details class="source-context"><summary>Result schema</summary>${codeBlock(task.result_schema)}</details><label class="field"><span>Your JSON result</span><textarea class="json-editor" spellcheck="false">{}</textarea></label>`;const input=$('textarea',root);input.oninput=h.changed;return {ready:()=>true,dirty:()=>input.value!=='{}',collect:()=>{let result;try{result=JSON.parse(input.value);}catch{throw new Error('The result must be valid JSON.');}return {result,assets:{}};},lock:v=>input.disabled=v,freeze:(v=true)=>input.readOnly=v};},
  review:(task,sub,root)=>{root.innerHTML=codeBlock(sub.result);return {options:()=>({})};}
};
const renderer=task=>renderers[task.workspace]||fallback;

function mountFieldsEditor(task,root,h){
  const fields=task.context.fields;
  root.innerHTML=fields.map((f,index)=>{const s=f.schema,id=`field-${index}`;let control;
    if(s.enum){const selected=s.enum.findIndex(v=>JSON.stringify(v)===JSON.stringify(f.value));control=`<select id="${id}" required><option value="" ${selected<0?'selected':''}>Choose a value</option>${s.enum.map((v,i)=>`<option value="${i}" ${i===selected?'selected':''}>${esc(typeof v==='string'?v:pretty(v))}</option>`).join('')}</select>`;}
    else if(s.type==='boolean')control=`<div class="boolean-control"><input id="${id}" type="checkbox" ${f.value===true?'checked':''}><label for="${id}">${esc(f.label||f.path)}</label></div>`;
    else if(s.type==='number'||s.type==='integer')control=`<input id="${id}" type="number" ${s.minimum!==undefined?`min="${s.minimum}"`:''} ${s.maximum!==undefined?`max="${s.maximum}"`:''} step="${s.type==='integer'?'1':'any'}" value="${esc(f.value??'')}" required>`;
    else if(s.type==='null')control=`<input id="${id}" value="null" readonly>`;
    else control=`<textarea id="${id}" rows="2">${esc(f.value??'')}</textarea>`;
    const constraints=[s.minLength?`At least ${s.minLength} characters`:null,s.maxLength!==undefined?`Up to ${s.maxLength} characters`:null,s.minimum!==undefined?`Min ${s.minimum}`:null,s.maximum!==undefined?`Max ${s.maximum}`:null].filter(Boolean);
    return `<div class="field scoped-field">${s.type==='boolean'&&!s.enum?'':`<label for="${id}">${esc(f.label||f.path)}</label>`}${control}${constraints.length?`<p class="hint">${esc(constraints.join(' · '))}</p>`:''}<p class="hint field-original" data-original="${index}" hidden>Original: ${esc(pretty(f.value))}</p></div>`;
  }).join('');
  const updateOriginals=()=>{fields.forEach((f,index)=>{const input=$(`#field-${index}`,root),s=f.schema;let value;if(s.enum)value=input.value===''?undefined:s.enum[Number(input.value)];else if(s.type==='boolean')value=input.checked;else if(s.type==='null')value=null;else if(s.type==='number'||s.type==='integer')value=input.value===''?undefined:Number(input.value);else value=input.value;$(`[data-original="${index}"]`,root).hidden=pretty(value)===pretty(f.value);});};
  const changed=()=>{updateOriginals();h.changed();};root.addEventListener('input',changed);root.addEventListener('change',changed);updateOriginals();
  function collect(){const values=Object.create(null);fields.forEach((f,index)=>{const input=$(`#field-${index}`,root),s=f.schema;let value;
    if(s.enum){if(input.value==='')throw new Error(`Choose a value for ${f.label||f.path}.`);value=s.enum[Number(input.value)];}
    else if(s.type==='boolean')value=input.checked;else if(s.type==='null')value=null;
    else if(s.type==='number'||s.type==='integer'){if(input.value==='')throw new Error(`Enter a number for ${f.label||f.path}.`);value=Number(input.value);if(!Number.isFinite(value)||(s.type==='integer'&&!Number.isInteger(value)))throw new Error(`Enter a valid ${s.type} for ${f.label||f.path}.`);}
    else{value=input.value;if(chars(value)<(s.minLength??0)||chars(value)>(s.maxLength??100000))throw new Error(`Check the character limit for ${f.label||f.path}.`);}
    if(s.minimum!==undefined&&value<s.minimum||s.maximum!==undefined&&value>s.maximum)throw new Error(`The value for ${f.label||f.path} is outside its allowed range.`);values[f.path]=value;
  });return {result:{values},assets:{}};}
  const original=JSON.stringify(Object.fromEntries(fields.map(f=>[f.path,f.value])));
  return {ready:()=>true,dirty:()=>{try{return JSON.stringify(collect().result.values)!==original;}catch{return true;}},collect,lock:v=>root.querySelectorAll('input,textarea,select').forEach(el=>el.disabled=v),freeze:(v=true)=>root.querySelectorAll('input,textarea,select').forEach(el=>el.disabled=v)};
}

async function loadHealth(){try{const health=await json('/api/health');$('#connection').textContent=health.local_only?'Local workspace':'Connected';}catch{$('#connection').textContent='The workspace server is unavailable.';}}
function ownerShell(){
  disposePage();
  app.innerHTML=`<section class="intro"><h1>Workspace</h1><button class="button primary" id="new-task">＋ New invitation</button></section><div class="owner-grid"><aside class="sidebar"><div class="panel"><div class="panel-head"><h3>Invitations</h3><button class="button subtle small" id="refresh">↻ Refresh</button></div><div class="task-list">${tasks.length?tasks.map(t=>`<button class="task-row ${selected?.id===t.id&&!creating?'selected':''}" data-task="${esc(t.id)}"><strong>${esc(t.title)}</strong><span class="task-meta">${esc(kindLabel(t.kind))} · ${esc(t.status)}</span></button>`).join(''):'<p class="empty-sidebar">No invitations yet.</p>'}</div></div><p class="sidebar-note">Keep your owner URL private.</p></aside><section class="panel" id="workspace"></section></div>`;
  $('#new-task').onclick=()=>{creating=true;ownerShell();};$('#refresh').onclick=()=>refreshOwner().catch(e=>setError(app,e.message));
  document.querySelectorAll('[data-task]').forEach(button=>button.onclick=async()=>{try{selected=await json(`${base}/tasks/${button.dataset.task}`,{owner:true});creating=false;ownerShell();}catch(e){setError(app,e.message);}});
  if(creating)renderCreate();else if(selected)renderDetail();else renderWelcome();
}
async function refreshOwner(){const data=await json(`${base}/tasks`,{owner:true});tasks=data.tasks;if(selected)selected=await json(`${base}/tasks/${selected.id}`,{owner:true});ownerShell();}
function demoButtons(){return `<div class="demo-grid">${Object.keys(labels).map(kind=>`<button type="button" class="button" data-demo="${kind}">${kind==='audio.record'?'♫':kind==='text.replace'?'Aa':'{ }'} ${esc(kindLabel(kind))}</button>`).join('')}</div>`;}
function wireDemos(root){root.querySelectorAll('[data-demo]').forEach(button=>button.onclick=async()=>{button.disabled=true;try{selected=await json(`${base}/demo`,{owner:true,method:'POST',body:{kind:button.dataset.demo}});creating=false;await refreshOwner();}catch(e){setError(root,e.message);button.disabled=false;}});}
function renderWelcome(){const root=$('#workspace');root.innerHTML=`<div class="empty-room"><h2>Try an example</h2>${demoButtons()}<p class="hint">The audio example uses a synthetic guide.</p></div>`;wireDemos(root);}
const sampleFields=[{path:'/nodes/door/label',label:'Door label',value:'Unknown',schema:{type:'string',enum:['Entrance','Exit'],maxLength:40}},{path:'/nodes/door/traversable',label:'Can someone pass through?',value:false,schema:{type:'boolean'}}];
function renderCreate(draft={}){
  const root=$('#workspace');root.innerHTML=`<div class="panel-body"><div class="form-title"><h2>New invitation</h2></div><form id="create-form"><label class="field"><span>Contribution type</span><select name="kind">${Object.keys(labels).map(kind=>`<option value="${kind}" ${kind===createKind?'selected':''}>${esc(labels[kind])}</option>`).join('')}</select></label><label class="field"><span>Title</span><input name="title" maxlength="140" required value="${esc(draft.title||'')}" placeholder="A little help with this part"></label><label class="field"><span>Brief</span><textarea name="instructions" maxlength="4000" placeholder="What would you like your collaborator to do?">${esc(draft.instructions||'')}</textarea></label><div id="create-specific"></div><p class="hint">No source file attached. Acceptance creates a new result file.</p><div class="form-actions"><button type="button" class="button" id="cancel-create">Cancel</button><button type="submit" class="button primary">Create invitation ↗</button></div></form><details class="create-demos"><summary>Examples</summary>${demoButtons()}</details></div>`;
  const specific=$('#create-specific');
  if(createKind==='text.replace')specific.innerHTML='<label class="field"><span>Passage to share</span><textarea class="prose-editor" name="text" required placeholder="Paste only the passage your collaborator should see."></textarea></label><label class="field"><span>Maximum replacement length · Unicode characters</span><input name="max_length" type="number" min="1" max="100000" value="2000" required></label>';
  else if(createKind==='json.fields')specific.innerHTML=`<label class="field"><span>Invited fields · JSON</span><textarea class="json-editor" name="fields" spellcheck="false" required>${esc(pretty(sampleFields))}</textarea><p class="hint">Each field defines path, current value, a scalar schema, and an optional label. Only these paths will be editable.</p></label>`;
  else specific.innerHTML='<div class="form-grid"><label class="field"><span>Tempo · BPM</span><input name="bpm" type="number" min="20" max="300" value="120" required></label><label class="field"><span>Beats per bar</span><input name="beats" type="number" min="1" max="12" value="4" required></label><label class="field"><span>Bars</span><input name="bars" type="number" min="1" max="128" value="4" required></label></div><label class="field file-field"><span>PCM WAV guide</span><input name="guide" type="file" accept=".wav,audio/wav" required><p class="hint">Up to 60 seconds. Guide duration must match the musical grid within 100 ms. A one-bar count-in is added.</p></label>';
  $('#cancel-create').onclick=()=>{creating=false;ownerShell();};$('[name=kind]').onchange=e=>{const form=$('#create-form');createKind=e.target.value;renderCreate({title:form.elements.title.value,instructions:form.elements.instructions.value});};wireDemos(root);
  $('#create-form').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,button=$('[type=submit]',form),data=new FormData(form);button.disabled=true;setError(root,'');
    try{let config,assets={};if(createKind==='text.replace')config={text:data.get('text'),max_length:Number(data.get('max_length'))};
      else if(createKind==='json.fields'){try{config={fields:JSON.parse(data.get('fields'))};}catch{throw new Error('Field definitions must be valid JSON.');}}
      else{const file=data.get('guide');if(!file?.size)throw new Error('Choose a nonempty PCM WAV guide.');if(file.size>25*1024*1024)throw new Error('The guide must be at most 25 MiB.');config={bpm:Number(data.get('bpm')),beats_per_bar:Number(data.get('beats')),bars:Number(data.get('bars')),count_in_bars:1};assets={'guide.wav':{data_base64:base64(new Uint8Array(await file.arrayBuffer())),media_type:'audio/wav'}};}
      selected=await json(`${base}/tasks`,{owner:true,method:'POST',body:{kind:createKind,adapter_version:1,title:data.get('title'),instructions:data.get('instructions'),config,assets}});creating=false;await refreshOwner();toast('Invitation ready.');
    }catch(e){setError(root,e.message);button.disabled=false;}
  };
}

function renderDetail(){
  const task=selected,root=$('#workspace'),link=new URL(task.guest_url,location.origin).href;
  root.innerHTML=`<div class="panel-body"><div class="detail-title"><div><h2>${esc(task.title)}</h2>${task.instructions?`<p>${esc(task.instructions)}</p>`:''}</div>${pill(task.status)}</div><div class="section-title invitation-title"><h3>Invitation link</h3>${task.status==='open'?'<button class="button subtle small" id="revoke">Close invitation</button>':''}</div><div class="link-field"><input id="guest-link" readonly aria-label="Recipient link" value="${esc(link)}"><button class="button small" id="copy-link">Copy link ↗</button></div><p class="hint">${esc(linkWarning(link))}</p><p class="hint">Expires ${esc(new Date(task.expires_at).toLocaleString())}.</p><section class="shared-context"><div class="section-title"><h3>Shared content</h3><span class="source-status">${task.source_binding?'Source attached':'New result file'}</span></div><div id="owner-context"></div></section><section class="submissions"><div class="section-title"><h3>Contributions${task.submissions.length?` (${task.submissions.length})`:''}</h3></div><div id="contributions">${task.submissions.length?'':'<p class="hint">No contributions yet.</p>'}</div></section></div>`;
  $('#copy-link').onclick=async()=>{try{await navigator.clipboard.writeText(link);toast('Invitation link copied.');}catch{$('#guest-link').select();toast('Select and copy the invitation link.');}};
  if($('#revoke'))$('#revoke').onclick=async()=>{if(!confirm('Close this invitation? The link will stop working; existing contributions remain available.'))return;try{selected=await json(`${base}/tasks/${task.id}/revoke`,{owner:true,method:'POST',body:{}});await refreshOwner();}catch(e){setError(root,e.message);}};
  const contextRoot=$('#owner-context');Promise.resolve(renderer(task).context(task,contextRoot,helpers(true,contextRoot))).then(cleanup=>{if(contextRoot.isConnected)keep(cleanup);else if(typeof cleanup==='function')cleanup();}).catch(e=>setError(contextRoot,e.message));
  task.submissions.forEach(sub=>renderContribution(task,sub,$('#contributions')));
}
function renderContribution(task,sub,parent){
  const root=document.createElement('article');root.className='submission';parent.append(root);let preview=null,revision=0;
  root.innerHTML=`<div class="submission-top"><div><h3>${esc(sub.contributor)}</h3><span class="hint">${esc(new Date(sub.created_at).toLocaleString())}</span></div>${pill(sub.status)}</div>${sub.note?`<p class="note">${esc(sub.note)}</p>`:''}<div class="contribution-content"></div><div class="local-error"></div><div class="review-preview"></div>${sub.status==='pending'?'<div class="actions review-actions"><button class="button small" data-preview>Preview return</button><button class="button primary small" data-accept disabled>Accept & return</button><button class="button subtle small" data-reject>Reject</button></div>':''}<div class="application-receipt"></div>`;
  const invalidate=()=>{revision++;preview=null;$('.review-preview',root).innerHTML='';$('.contribution-content',root).hidden=false;const accept=$('[data-accept]',root);if(accept)accept.disabled=true;};
  const view=renderer(task).review(task,sub,$('.contribution-content',root),helpers(true,root,invalidate));keep(view);
  if(sub.status==='pending'){
    $('[data-preview]',root).onclick=async event=>{const button=event.currentTarget,requestedRevision=revision;button.disabled=true;setError(root,'');try{const prepared=await json(`${base}/tasks/${task.id}/submissions/${sub.id}/preview`,{owner:true,method:'POST',body:{options:view.options()}});if(requestedRevision!==revision)return;preview=prepared;renderPreview(preview,$('.review-preview',root),task);$('.contribution-content',root).hidden=['text.replace','json.fields'].includes(preview.summary.kind);$('[data-accept]',root).disabled=false;}catch(e){invalidate();setError(root,e.message);}finally{button.disabled=false;}};
    const decide=async decision=>{root.querySelectorAll('.review-actions button').forEach(b=>b.disabled=true);setError(root,'');try{const payload={decision,note:''};if(decision==='accepted'){if(!preview)throw new Error('Create a preview before accepting.');payload.preview_id=preview.id;}const result=await json(`${base}/tasks/${task.id}/submissions/${sub.id}/review`,{owner:true,method:'POST',body:payload});await refreshOwner();toast(decision==='rejected'?'Contribution rejected.':result.application?.status==='applied'?'Contribution accepted. New files are ready.':'Contribution accepted; the return needs attention.');}catch(e){setError(root,e.message);root.querySelectorAll('.review-actions button').forEach(b=>b.disabled=false);$('[data-accept]',root).disabled=!preview;}};
    $('[data-accept]',root).onclick=()=>decide('accepted');$('[data-reject]',root).onclick=()=>decide('rejected');
  }
  if(sub.application)renderReceipt(sub.application,$('.application-receipt',root));
}
function outputList(outputs,receipt=false){return `<ul class="output-list">${(outputs||[]).map(o=>`<li>${receipt?`<span class="output-state">${o.published?'Published':'Not published'}</span>`:''}<code>${esc(o.path)}</code><details class="output-details"><summary>File details</summary><p>${esc(o.media_type)} · ${Number(o.size).toLocaleString()} bytes</p><p>SHA-256</p><code>${esc(o.sha256)}</code></details></li>`).join('')}</ul>`;}
function renderPreview(preview,root,task){
  const s=preview.summary;let detail='';if(s.kind==='text.replace')detail=textCompare(s.before,s.after);
  else if(s.kind==='json.fields')detail=fieldTable(s.changes.map(c=>({path:c.path,label:task.context.fields?.find(f=>f.path===c.path)?.label,value:c.before})),Object.fromEntries(s.changes.map(c=>[c.path,c.after])));
  else if(s.action)detail=`<p>${esc(s.delivery||s.action)}</p>${s.alignment_offset_ms!==undefined?`<p class="hint">Alignment: ${esc(s.alignment_offset_ms)} ms. The complete raw take is retained.</p>`:''}`;else detail=codeBlock(s);
  root.innerHTML=`<section class="prepared-preview"><h3>Preview</h3>${detail}${s.scope?.other_values_preserved?'<p class="hint">JSON formatting will be normalized.</p>':''}<h3 class="output-heading">Files to create</h3>${outputList(preview.outputs)}</section>`;
}
function renderReceipt(receipt,root){
  root.innerHTML=`<section class="export-result"><div class="section-title"><h3>Returned files</h3>${pill(receipt.status)}</div>${receipt.error?errorHTML(receipt.error):''}${outputList(receipt.outputs,true)}<p class="hint">${receipt.status==='applied'?'Open the new files in your application to check the result.':'The return is not confirmed complete. Your contribution is saved.'}</p>${receipt.status!=='applied'?'<button class="button small" data-recover>Check and recover</button>':''}</section>`;
  const recover=$('[data-recover]',root);if(recover)recover.onclick=async()=>{recover.disabled=true;try{await json(`${base}/operations/${receipt.operation_id}/recover`,{owner:true,method:'POST',body:{}});await refreshOwner();toast('Return status refreshed.');}catch(e){setError(root,e.message);recover.disabled=false;}};
}

async function initGuest(capability){
  const task=await json(`/api/v2/guest/${encodeURIComponent(capability)}`);disposePage();guest={task,capability,contributor:'',note:'',key:crypto.randomUUID(),frozen:null,submitting:false,submitted:false,editor:null};const g=guest;
  app.innerHTML=`<section class="guest"><div class="guest-intro"><h1>${esc(task.title)}</h1>${task.instructions?`<p>${esc(task.instructions)}</p>`:''}</div><div class="panel"><div class="panel-head"><span class="step-label">${esc(renderer(task).summary(task.context))}</span>${pill(task.status)}</div><div class="panel-body"><div id="guest-error" class="local-error"></div><div id="guest-editor"></div><div id="guest-submit"></div></div></div><p class="privacy-note">Your contribution is shared with the owner and stored on this server.</p></section>`;
  const h=helpers(false,$('.panel-body'),()=>renderGuestSubmit(),()=>{g.key=crypto.randomUUID();g.frozen=null;renderGuestSubmit();});g.editor=renderer(task).editor(task,$('#guest-editor'),h);keep(g.editor);renderGuestSubmit();
}
function renderGuestSubmit(){
  const g=guest;if(!g||g.submitted||!$('#guest-submit'))return;const ready=g.editor?.ready()??false;
  $('#guest-submit').innerHTML=`<form class="guest-form" id="submit-form"><label class="field"><span>Your name</span><input name="contributor" maxlength="100" required ${g.frozen?'readonly':''} value="${esc(g.contributor)}"></label><label class="field"><span>Note · optional</span><textarea name="note" maxlength="4000" ${g.frozen?'readonly':''}>${esc(g.note)}</textarea></label><button class="button primary" type="submit" ${!ready||g.submitting?'disabled':''}>${g.submitting?'Sending…':g.frozen?'Retry contribution ↗':'Send contribution ↗'}</button>${g.frozen?'<p class="hint retry-note">Retry sends this contribution without creating a duplicate.</p>':''}</form>`;
  $('#submit-form').oninput=e=>{if(e.target.name==='contributor')g.contributor=e.target.value;if(e.target.name==='note')g.note=e.target.value;};$('#submit-form').onsubmit=submitGuest;
}
async function submitGuest(event){
  event.preventDefault();const g=guest;if(g.submitting)return;g.submitting=true;const root=$('.panel-body');setError(root,'');
  try{if(!g.frozen){g.contributor=event.currentTarget.elements.contributor.value.trim();g.note=event.currentTarget.elements.note.value.trim();if(!g.contributor)throw new Error('Please add your name.');const content=await g.editor.collect();g.frozen={submission_key:g.key,contributor:g.contributor,note:g.note,result:content.result,assets:content.assets};}
    g.submitting=true;g.editor.lock?.(true);g.editor.freeze?.();renderGuestSubmit();
    const result=await json(`/api/v2/guest/${encodeURIComponent(g.capability)}/submissions`,{method:'POST',body:g.frozen});g.submitted=true;disposePage();
    app.innerHTML=`<section class="guest"><div class="guest-intro"><h1>${esc(g.task.title)}</h1></div><div class="panel"><div class="done-card"><div class="done-icon" aria-hidden="true">✓</div><h2>Contribution sent</h2><p>${pill(result.status)}</p><p>You can close this tab.</p><details class="submission-details"><summary>Submission details</summary><code>${esc(result.id)}</code></details></div></div></section>`;
  }catch(e){g.submitting=false;g.editor.lock?.(false);if([400,413].includes(e.status)){g.frozen=null;g.editor.freeze?.(false);}else if(g.frozen)g.editor.freeze?.();setError(root,e.message+(g.frozen?' Your contribution is retained here for retry.':''));renderGuestSubmit();}
}
window.addEventListener('beforeunload',event=>{if(guest&&!guest.submitted&&(guest.frozen||guest.editor?.dirty())){event.preventDefault();event.returnValue='';}});
window.addEventListener('pagehide',disposePage);
async function boot(){
  const incoming=new URLSearchParams(location.hash.slice(1)).get('owner');if(incoming){token=incoming;try{sessionStorage.setItem('coat-owner-token',incoming);}catch{}history.replaceState(null,'',location.pathname+location.search);}else try{token=sessionStorage.getItem('coat-owner-token')||'';}catch{}
  await loadHealth();const match=location.pathname.match(/^\/c\/([^/]+)\/?$/);
  try{if(match){await initGuest(decodeURIComponent(match[1]));return;}if(!token){app.innerHTML='<section class="fatal"><h1>Open your owner link.</h1><p>Use the private URL printed by <code>python3 -m coat serve</code>. For a collaborator’s task, open their invitation link.</p></section>';return;}await refreshOwner();}
  catch(e){app.innerHTML=`<section class="fatal"><h1>Unable to open this workspace.</h1>${errorHTML(e.message)}<p>${match?'The invitation may have expired or been closed. Ask the owner for a fresh link.':'Open the private owner URL from the server terminal and check that it is running.'}</p><button class="button" id="retry">Try again</button></section>`;$('#retry').onclick=()=>location.reload();}
}
boot();
