"use strict";
const $ = id => document.getElementById(id);
let token = "", session = null, rows = [], agents = [], selected = null, busy = false;
let draft=null, draftAgent=null, draftDirty=false, presets=[];
let epoch=0, sessionDeadline=0, expiryTimer=null, requests=new AbortController();
function notice(text, error=false) { $("status").textContent=text; $("status").classList.toggle("error",error); }
function element(tag,text,cls) {const e=document.createElement(tag); if(text!==undefined)e.textContent=text; if(cls)e.className=cls; return e;}
function expiryCheck(){
  if(session&&performance.now()>=sessionDeadline){reset("Session expired. Connect using a valid token.");return false;}
  return true;
}
function scheduleExpiry(){
  if(expiryCheck()&&session)expiryTimer=setTimeout(scheduleExpiry,Math.max(1,Math.ceil(sessionDeadline-performance.now())));
}
async function api(path,body={}) {
  const generation=epoch;
  if(!expiryCheck())throw new Error("Session expired.");
  const response=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","Authorization":"Bearer "+token},body:JSON.stringify(body),cache:"no-store",credentials:"omit",signal:requests.signal});
  const data=await response.json();
  if(generation!==epoch||!expiryCheck())throw new Error("Session changed.");
  if(response.status===403){reset("Session expired or permission denied. Connect again.");throw new Error("Session unavailable.");}
  if(!response.ok)throw new Error(response.status===409?"Operation unavailable.":"Request failed ("+response.status+").");
  return data.data;
}
const allowed = op => session?.operations.includes(op);
function reset(message="",focus=true) {
  epoch++;requests.abort();requests=new AbortController();clearTimeout(expiryTimer);expiryTimer=null;sessionDeadline=0;
  token="";session=null;rows=[];agents=[];selected=null;draft=null;draftAgent=null;draftDirty=false;presets=[];busy=false;
  $("mailPanel").hidden=true;$("mailNav").hidden=true;$("mailList").replaceChildren();$("mailForm").reset();$("mailRecipient").replaceChildren();$("presetSelect").replaceChildren();$("sampleList").replaceChildren();
  $("memoryPanel").hidden=true;$("memoryNav").hidden=true;$("memorySearchForm").reset();$("memoryModeLabel").hidden=true;$("memoryMode").disabled=true;$("memoryMatches").replaceChildren();
  $("comparisonForm").hidden=true;$("comparisonResult").replaceChildren();$("compareFirst").replaceChildren();$("compareSecond").replaceChildren();
  $("monitorPanel").hidden=true;$("monitorNav").hidden=true;$("resourceMetrics").replaceChildren();$("eventList").replaceChildren();
  $("draftPanel").hidden=true;$("editorNav").hidden=true;$("draftList").replaceChildren();$("draftAgentForm").reset();
  $("recoveryPanel").hidden=true;$("runningList").replaceChildren();
  $("workspace").hidden=true;$("workspace").removeAttribute("aria-busy");$("sectionNav").hidden=true;$("login").hidden=false;
  $("welcomeSteps").replaceChildren();$("welcomeSummary").textContent="";
  $("welcomeSteps").hidden=false;$("welcomeToggle").setAttribute("aria-expanded","true");$("welcomeToggle").textContent="Hide guide";
  $("parentTask").replaceChildren();$("draftManager").replaceChildren();$("draftRevision").textContent="";$("draftFormTitle").textContent="New agent";$("draftId").readOnly=false;$("draftRemove").hidden=true;
  for(const id of ["metricPending","metricActive","metricCompleted","metricFailed"])$(id).textContent="0";$("logout").hidden=true;
  $("identity").textContent="Disconnected";$("token").value="";$("description").value="";
  $("permission").value="research";$("filter").value="";
  for(const id of ["tasklist","detail","actions","orgList","budgetContent","recipient"])$(id).replaceChildren();
  $("taskState").hidden=true;$("taskState").textContent="";$("profileForm").reset();$("profileForm").hidden=true;$("profileRows").replaceChildren();
  document.querySelectorAll("button").forEach(b=>b.disabled=false);notice(message,Boolean(message));
  if(focus)$("token").focus();
}
async function exclusive(fn) {
  if(busy)return;busy=true;const generation=epoch, previouslyFocused=document.activeElement;
  $("workspace").setAttribute("aria-busy","true");
  document.querySelectorAll("button").forEach(b=>b.disabled=true);
  try{await fn();}catch(err){if(generation===epoch)notice(err.message||"Request failed.",true);}
  finally{if(generation===epoch){busy=false;$("workspace").removeAttribute("aria-busy");document.querySelectorAll("button").forEach(b=>b.disabled=false);if(document.activeElement===document.body&&previouslyFocused?.isConnected&&!previouslyFocused.closest("[hidden]"))previouslyFocused.focus({preventScroll:true});}}
}
$("loginForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const generation=epoch, started=performance.now();
  token=$("token").value.trim();
  try{
    const next=await api("/session");
    if(!Number.isInteger(next.expires_in_ms)||next.expires_in_ms<1||next.expires_in_ms>3600000)throw new Error("Session lifetime unavailable.");
    session=next;sessionDeadline=started+next.expires_in_ms;
    if(!expiryCheck())return;
    scheduleExpiry();
    $("token").value="";$("login").hidden=true;$("workspace").hidden=false;$("sectionNav").hidden=false;$("logout").hidden=false;
    $("identity").textContent=session.id+" · "+session.kind;
    await refresh();
    if(allowed("org.edit")){await loadDraft();await loadPresets();$("draftPanel").hidden=false;$("editorNav").hidden=false;}
    renderGuide();$("welcome").focus();notice("Connected.");
  }catch(error){if(generation===epoch)reset(error.message||"Connection failed.");}
});});
$("logout").addEventListener("click",()=>reset());
window.addEventListener("pagehide",()=>reset("",false));
window.addEventListener("pageshow",e=>{if(e.persisted)reset();else expiryCheck();});
document.addEventListener("visibilitychange",()=>{if(!document.hidden)expiryCheck();});
function renderGuide(){
  const steps=$("welcomeSteps");steps.replaceChildren();
  $("welcomeSummary").textContent=session.kind==="human"?
    "Human reviewer · independently review and manage permitted configuration.":
    "Agent session · follow your assigned responsibilities. Other roles must use their own tokens.";
  function step(title,description,target){
    const li=element("li"), link=element("a",title);link.href="#"+target;
    li.append(link,element("p",description));steps.append(li);
  }
  if(allowed("task.submit")&&!$("submitPanel").hidden)
    step("Delegate a task","Choose a direct report, enter a shared permission and a synthetic description. The task waits for independent approval.","submitPanel");
  if(session.kind==="human"&&allowed("task.approve"))
    step("Review pending tasks","Inspect the description and reject or approve explicitly. Approval does not execute the task.","tasks");
  if(session.kind==="agent"&&allowed("task.execute"))
    step("Execute an approved task","Select a task assigned to you after reviewer approval; inspect the result. Never execute model output as code.","tasks");
  if(allowed("org.edit"))
    step("Configure an organization","Choose a preset or edit the draft, save and export. Activate only in a new workspace.","draftPanel");
  if(allowed("mail.read")||allowed("mail.send"))
    step("Read or send messages","Use your permitted direct reporting contacts. Acknowledge messages after reading.","mailPanel");
  if(allowed("monitor.read")||allowed("history.read"))
    step("Inspect operational activity","Review host resource measurements and security/task events; model-server resources are excluded.","monitorPanel");
  if(!steps.children.length)step("Inspect visible tasks","Your role only has the operations granted by the host.","tasks");
}
$("welcomeToggle").addEventListener("click",()=>{
  const hide=!$("welcomeSteps").hidden;$("welcomeSteps").hidden=hide;
  $("welcomeToggle").setAttribute("aria-expanded",String(!hide));$("welcomeToggle").textContent=hide?"Show guide":"Hide guide";
});
$("refresh").addEventListener("click",()=>exclusive(refresh));
$("filter").addEventListener("change",renderRows);
function scrollRegion(text,label){
  const region=element("div",text,"detail-text");
  region.tabIndex=0;region.setAttribute("role","region");region.setAttribute("aria-label",label);
  return region;
}
function badge(state){const e=element("span",state,"pill");e.dataset.state=state;return e;}
function renderRows(){
  const list=$("tasklist");list.replaceChildren();
  const filter=$("filter").value;
  const visible=rows.filter(t=>!filter||t.state===filter);
  if(!visible.length)list.append(element("p","No tasks in this view."));
  for(const t of visible){
    const b=element("button",undefined,"taskrow"+(selected===t.id?" selected":""));
    const info=element("div",t.permission);info.append(element("small",t.sender+" → "+t.recipient));
    info.append(element("small",t.id.slice(0,8)));
    b.setAttribute("aria-pressed",String(selected===t.id));b.append(info,badge(t.state));b.addEventListener("click",()=>exclusive(()=>showTask(t.id,true)));list.append(b);
  }
  $("metricPending").textContent=rows.filter(t=>t.state==="pending").length;
  $("metricActive").textContent=rows.filter(t=>["approved","running"].includes(t.state)).length;
  $("metricCompleted").textContent=rows.filter(t=>t.state==="completed").length;
  $("metricFailed").textContent=rows.filter(t=>["failed","rejected"].includes(t.state)).length;
}
function renderOrg(){
  const list=$("orgList");list.replaceChildren();
  if(!agents.length)list.append(element("p","No organization records available."));
  for(const a of agents){const row=element("div",undefined,"orgrow");const info=element("div",a.role);info.append(element("small"," · "+a.id));row.append(info,element("small",a.manager?"Reports to "+a.manager:"Root"));list.append(row);}
  const children=agents.filter(a=>a.manager===session.id);
  $("submitPanel").hidden=!allowed("task.submit")||!children.length;
  const previousRecipient=$("recipient").value;$("recipient").replaceChildren();
  children.forEach(a=>{const option=element("option",a.role+" ("+a.id+")");option.value=a.id;$("recipient").append(option);});
  if(children.some(a=>a.id===previousRecipient))$("recipient").value=previousRecipient;
  const parent=$("parentTask"), old=parent.value;parent.replaceChildren();
  const independent=element("option","Independent task");independent.value="";parent.append(independent);
  for(const task of rows.filter(t=>t.recipient===session.id&&["approved","completed"].includes(t.state))){
    const opt=element("option",task.permission+" · "+task.id.slice(0,8));opt.value=task.id;parent.append(opt);
  }
  if([...parent.options].some(o=>o.value===old))parent.value=old;
}
async function refresh(){
  rows=await api("/tasks/list");
  agents=allowed("org.read")?await api("/organization/list"):[];
  renderRows();renderOrg();
  const usage=$("budgetContent");usage.replaceChildren();
  if(allowed("budget.read")){
    const b=await api("/budget/status");usage.append(element("div",String(b.remaining),"budget-number"),element("p","Estimated token budget remaining"));
    for(const cap of b.agent_limits||[])usage.append(element("div",cap.agent+" · "+cap.remaining+" / "+cap.limit+" token allowance remaining","usage-row"));
    if(b.recovery){usage.append(element("p",b.recovery.open_reservations+" open reservations · "+b.recovery.unlinked_open_reservations+" unlinked · "+b.recovery.interrupted_estimates+" interrupted estimates retained"));}
    for(const r of b.usage)usage.append(element("div",r[0]+" · "+r[1]+" — "+r[2]+" requests, "+r[3]+" charged ("+r[4]+" reported)","usage-row"));
    const routing=await api("/routing/status");
    usage.append(element("h3","Active routing"),element("p",routing.serialized_local_generation?
      "Sequential low-memory profile · minimum "+routing.min_available_ram_mib+" MiB available RAM. No automatic fallback.":"Fixed host assignments; no automatic fallback."));
    for(const [agent,model] of Object.entries(routing.assignments))usage.append(element("div",agent+" · "+(routing.model_labels[model]||model),"usage-row"));
    for(const rule of routing.task_routes)usage.append(element("div",rule.agent+" · "+rule.permission+" → "+(routing.model_labels[rule.model]||rule.model),"usage-row"));
  }else usage.textContent="Reviewer access required.";
  const memoryEnabled=session.kind==="agent"&&allowed("memory.read");
  $("memoryPanel").hidden=!memoryEnabled;$("memoryNav").hidden=!memoryEnabled;
  $("memoryModeLabel").hidden=!allowed("memory.semantic");$("memoryMode").disabled=!allowed("memory.semantic");
  if(!memoryEnabled)$("memoryMatches").replaceChildren();
  await refreshMail();
  await refreshMonitor();
  const running=await refreshRunning();
  if(selected&&(rows.some(t=>t.id===selected)||running.some(t=>t.id===selected))){await showTask(selected);}else{selected=null;$("detail").textContent="Select a task to inspect its description and result.";$("actions").replaceChildren();$("taskState").hidden=true;}
}
async function refreshRunning(){
  const enabled=session.kind==="human"&&allowed("task.recover");
  $("recoveryPanel").hidden=!enabled;
  $("runningList").replaceChildren();
  if(!enabled)return [];
  const running=await api("/tasks/running");
  if(!running.length)$("runningList").append(element("p","No running tasks."));
  for(const t of running){
    const b=element("button",t.sender+" → "+t.recipient+" · "+t.id.slice(0,8),"secondary");
    b.addEventListener("click",()=>exclusive(()=>showTask(t.id,true)));
    $("runningList").append(b);
  }
  return running;
}
async function showTask(id,focus=false){
  const t=await api("/tasks/read",{task_id:id});selected=id;renderRows();
  const state=$("taskState");state.textContent=t.state;state.dataset.state=t.state;state.hidden=false;
  const detail=$("detail");detail.replaceChildren(element("p",t.id),element("div","Delegation","detail-label"),element("div",t.sender+" → "+t.recipient+" · "+t.permission,"detail-text"),element("div","Description","detail-label"),scrollRegion(t.description,"Task description"));
  if(t.parent_id){detail.append(element("div","Linked parent","detail-label"),element("div",t.parent_id,"detail-text"));}
  if(t.state==="failed")detail.append(element("p","Execution failed or was recovered. Inspect operational history; submit a new task only after the cause is resolved and obtain independent approval again."));
  if(t.state==="running"&&session.kind==="human")detail.append(element("p","Recovery is for interrupted tasks only; it cannot release budget reservations or retry automatically."));
  if(t.result!==null&&t.result!==undefined)detail.append(element("div","Result","detail-label"),scrollRegion(t.result,"Task result"));
  const actions=$("actions");actions.replaceChildren();
  if(session.kind==="human"&&allowed("history.read")&&allowed("task.read")){
    const trace=await api("/history/task",{task_id:id});
    const timeline=element("section",undefined,"task-trace");timeline.setAttribute("aria-labelledby","traceTitle");
    const heading=element("h4","Task timeline");heading.id="traceTitle";timeline.append(heading);
    if(trace.truncated)timeline.append(element("p","Showing the latest 100 events only."));
    const list=element("ol",undefined,"trace-list");
    for(const event of trace.events){
      const item=element("li");
      item.append(element("strong",event.action),element("p",event.actor+" · "+(event.created_utc||"Time unavailable")));
      list.append(item);
    }
    if(trace.events.length)timeline.append(list);else timeline.append(element("p","No recorded events."));
    detail.append(timeline);
  }
  function action(label,route,grant,cls="",confirmText=""){
    if(!allowed(grant))return;
    const b=element("button",label,cls);
    b.addEventListener("click",()=>{if(confirmText&&!window.confirm(confirmText))return;exclusive(async()=>{
      await api(route,{task_id:id});await refresh();$("detailHeading").focus();notice(label+" completed.");
    });});actions.append(b);
  }
  if(session.kind==="human"&&t.state==="pending"){action("Approve","/tasks/approve","task.approve");action("Reject","/tasks/reject","task.reject","danger");}
  if(session.kind==="human"&&t.state==="running")action("Recover interrupted","/tasks/recover","task.recover","danger","Mark an interrupted task failed? A live execution cannot be recovered.");
  if(session.kind==="agent"&&t.recipient===session.id&&t.state==="approved")action("Execute","/tasks/run","task.execute");
  if(focus)$("detailHeading").focus();
}
$("submitForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const body={recipient:$("recipient").value,permission:$("permission").value,description:$("description").value};
  if($("parentTask").value)body.parent_id=$("parentTask").value;
  const t=await api(body.parent_id?"/tasks/delegate":"/tasks/submit",body);
  $("description").value="";selected=t.id;await refresh();notice("Task submitted for independent approval.");
});});

async function refreshMail(){
  const enabled=allowed("mail.read")||allowed("mail.send");
  $("mailPanel").hidden=!enabled;$("mailNav").hidden=!enabled;
  if(!enabled)return;
  const list=$("mailList");list.replaceChildren();
  if(allowed("mail.read")){
    const deliveries=await api("/mail/peek");
    if(!deliveries.length)list.append(element("p","No pending messages."));
    for(const m of deliveries){
      const item=element("div",undefined,"orgrow");const info=element("div","From "+m.sender);
      info.append(scrollRegion(m.body,"Message from "+m.sender));item.append(info);
      if(allowed("mail.ack")){
        const ack=element("button","Acknowledge","secondary");
        ack.addEventListener("click",()=>exclusive(async()=>{await api("/mail/ack",{delivery_id:m.id});await refreshMail();notice("Message acknowledged.");}));
        item.append(ack);
      }
      list.append(item);
    }
  }
  const contacts=agents.filter(a=>a.manager===session.id||agents.some(x=>x.id===session.id&&x.manager===a.id));
  const recipient=$("mailRecipient"), previous=recipient.value;recipient.replaceChildren();
  for(const a of contacts){const opt=element("option",a.role+" ("+a.id+")");opt.value=a.id;recipient.append(opt);}
  if(contacts.some(a=>a.id===previous))recipient.value=previous;
  $("mailForm").hidden=!allowed("mail.send")||!contacts.length;
}
$("mailForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  await api("/mail/send",{recipient:$("mailRecipient").value,body:$("mailBody").value});
  $("mailBody").value="";notice("Message sent.");
});});

async function loadPresets(){
  presets=await api("/organization/presets");
  const select=$("presetSelect");select.replaceChildren();
  for(const p of presets){const opt=element("option",p.label+" · "+p.agent_count+" agents");opt.value=p.id;select.append(opt);}
}
$("presetLoad").addEventListener("click",()=>{
  const p=presets.find(x=>x.id===$("presetSelect").value);
  if(!draft||!p||!window.confirm("Replace the editable draft with this preset? The active organization will not change."))return;
  draft.organization=JSON.parse(JSON.stringify(p.organization));draftDirty=true;selectDraft(null);resetProfile();
  notice("Preset loaded into draft. Save to validate.");
});
async function loadDraft(){
  draft=await api("/organization/draft");draftDirty=false;draftAgent=null;renderDraft();selectDraft(null);resetProfile();
}
function renderDraft(){
  const list=$("draftList");list.replaceChildren();
  $("draftRevision").textContent="Revision "+draft.revision+(draftDirty?" · unsaved":"");
  for(const a of draft.organization.agents){
    const row=element("button",undefined,"taskrow"+(draftAgent===a.id?" selected":""));
    const info=element("div",a.role);info.append(element("small",a.id+(a.manager?" → "+a.manager:" · root")));
    row.setAttribute("aria-pressed",String(draftAgent===a.id));row.append(info,element("small",String(a.permissions.length)+" permissions"));
    row.addEventListener("click",()=>{selectDraft(a.id);$("draftFormTitle").focus();});list.append(row);
  }
}
function selectDraft(id){
  draftAgent=id;
  const a=draft.organization.agents.find(x=>x.id===id);
  $("draftFormTitle").textContent=a?"Edit "+a.id:"New agent";
  $("draftId").value=a?.id||"";$("draftId").readOnly=Boolean(a);
  $("draftRole").value=a?.role||"";$("draftPermissions").value=a?.permissions.join(", ")||"research";
  const managers=$("draftManager");managers.replaceChildren();
  const root=element("option","None (root)");root.value="";managers.append(root);
  for(const x of draft.organization.agents.filter(x=>x.id!==id)){const opt=element("option",x.role+" ("+x.id+")");opt.value=x.id;managers.append(opt);}
  managers.value=a?.manager||(!a?draft.organization.agents.find(x=>x.manager===null)?.id||"":"");
  $("draftRemove").hidden=!a;renderDraft();
}
$("draftNew").addEventListener("click",()=>{selectDraft(null);$("draftId").focus();});
$("draftAgentForm").addEventListener("submit",e=>{
  e.preventDefault();if(!draft)return;
  const id=$("draftId").value.trim(), role=$("draftRole").value.trim();
  if(!id||!role||id==="reviewer"||(!draftAgent&&draft.organization.agents.some(a=>a.id===id))){notice("Invalid or duplicate agent ID.",true);return;}
  const next={id,role,manager:$("draftManager").value||null,permissions:[...new Set($("draftPermissions").value.split(",").map(x=>x.trim()).filter(Boolean))]};
  if(draftAgent)draft.organization.agents=draft.organization.agents.map(a=>a.id===draftAgent?next:a);else draft.organization.agents.push(next);
  draftDirty=true;selectDraft(id);resetProfile();notice("Local draft changed. Save to validate the hierarchy.");
});
$("draftRemove").addEventListener("click",()=>{
  const a=draft?.organization.agents.find(x=>x.id===draftAgent);
  if(!a||a.manager===null||draft.organization.agents.some(x=>x.manager===a.id)){notice("A root or manager with direct reports cannot be removed.",true);return;}
  draft.organization.agents=draft.organization.agents.filter(x=>x.id!==a.id);draftDirty=true;selectDraft(null);resetProfile();
});
$("draftSave").addEventListener("click",()=>exclusive(async()=>{
  if(!draft)return;
  draft=await api("/organization/draft/save",{revision:draft.revision,organization:draft.organization});draftDirty=false;
  renderDraft();resetProfile();notice("Validated draft saved. Active organization unchanged.");
}));
$("draftReload").addEventListener("click",()=>{if(draftDirty&&!window.confirm("Discard unsaved local draft changes?"))return;exclusive(loadDraft);});
$("draftExport").addEventListener("click",()=>{
  if(!draft||draftDirty){notice("Save and validate the draft before exporting.",true);return;}
  const blob=new Blob([JSON.stringify(draft.organization,null,2)+"\n"],{type:"application/json"});
  const url=URL.createObjectURL(blob), a=document.createElement("a");a.href=url;a.download="organization-draft.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});

function resetProfile(){
  $("profileForm").reset();$("profileRows").replaceChildren();
  $("profileForm").hidden=!draft||draftDirty;
  $("profileHint").textContent=draftDirty?"Save the organization draft before editing its runtime profile.":"Configure this saved draft. The active host is unchanged; edits reset when the draft changes or reloads.";
  if(!draft||draftDirty)return;
  for(const a of draft.organization.agents.filter(a=>a.manager!==null)){
    const row=element("div",undefined,"profile-row");row.dataset.agent=a.id;
    const title=element("div",a.role+" ("+a.id+")","profile-agent");
    const capLabel=element("label","Token allowance (optional)"),cap=element("input");
    cap.type="number";cap.min="1";cap.max="1000000000000";cap.step="1";cap.className="profile-cap";cap.setAttribute("aria-label","Token allowance (optional) for "+a.id);capLabel.append(cap);
    const modelLabel=element("label","Ollama override (optional)"),model=element("input");
    model.maxLength=128;model.className="profile-override";model.setAttribute("aria-label","Ollama override (optional) for "+a.id);modelLabel.className="profile-override-label";modelLabel.append(model);
    const taskLabel=element("label","Task model rules (optional; one permission=model per line)"), task=element("textarea");
    task.rows=2;task.maxLength=4096;task.className="profile-task-routes";task.setAttribute("aria-label","Task model rules for "+a.id);
    taskLabel.className="profile-task-label";taskLabel.append(task);
    row.append(title,capLabel,modelLabel,taskLabel);$("profileRows").append(row);
  }
  updateProfileBackend();
}
function updateProfileBackend(){
  const backend=$("profileBackend").value, ollama=backend==="ollama", docker=backend==="docker-mock";
  $("profileModelLabel").hidden=!ollama;$("profileModel").required=ollama;$("profileModel").disabled=!ollama;
  $("profileAdvanced").hidden=!ollama;$("profileLowMemory").disabled=!ollama;
  const low=ollama&&$("profileLowMemory").checked;
  $("profileSemanticLabel").hidden=!low;$("profileSemantic").disabled=!low;$("profileSemanticHint").hidden=!low;
  const semantic=low&&$("profileSemantic").checked;
  $("profileEmbeddingLabel").hidden=!semantic;$("profileEmbedding").disabled=!semantic;$("profileEmbedding").required=semantic;
  $("profileRamLabel").hidden=!low;$("profileRam").required=low;$("profileRam").disabled=!low;
  for(const label of $("profileRows").querySelectorAll(".profile-task-label")){
    label.hidden=!low;label.querySelector("textarea").disabled=!low;
  }
  $("profileImageLabel").hidden=!docker;$("profileImage").required=docker;$("profileImage").disabled=!docker;
  for(const label of $("profileRows").querySelectorAll(".profile-override-label")){
    label.hidden=!ollama;label.querySelector("input").disabled=!ollama;
  }
}
$("profileBackend").addEventListener("change",updateProfileBackend);
$("profileLowMemory").addEventListener("change",updateProfileBackend);
$("profileSemantic").addEventListener("change",updateProfileBackend);
$("profileForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  if(!draft||draftDirty)throw new Error("Save the organization draft first.");
  const backend=$("profileBackend").value, caps=[], overrides=[], taskRoutes=[];
  const low=backend==="ollama"&&$("profileLowMemory").checked;
  for(const row of $("profileRows").children){
    const cap=row.querySelector(".profile-cap"), model=row.querySelector(".profile-override");
    if(cap.value!=="")caps.push([row.dataset.agent,cap.valueAsNumber]);
    if(backend==="ollama"&&model.value.trim())overrides.push([row.dataset.agent,model.value.trim()]);
    if(low){
      const rules=[], seen=new Set();
      for(const line of row.querySelector(".profile-task-routes").value.split(/\r?\n/)){
        if(!line.trim())continue;
        const parts=line.split("=").map(x=>x.trim());
        if(parts.length!==2||!parts[0]||!parts[1]||seen.has(parts[0]))throw new Error("Use unique permission=model task rules.");
        seen.add(parts[0]);rules.push(parts);
      }
      if(rules.length)taskRoutes.push([row.dataset.agent,Object.fromEntries(rules)]);
    }
  }
  const profile=await api("/organization/profile/preview",{revision:draft.revision,settings:{
    backend,default_model:backend==="ollama"?$("profileModel").value.trim():null,
    docker_image:backend==="docker-mock"?$("profileImage").value.trim():null,
    budget:$("profileBudget").valueAsNumber,agent_limits:Object.fromEntries(caps),model_overrides:Object.fromEntries(overrides),
    ...(low?{task_model_overrides:Object.fromEntries(taskRoutes),local_resource_policy:{min_available_ram_mib:$("profileRam").valueAsNumber},
      ...($("profileSemantic").checked?{semantic_memory:{embedding_model:$("profileEmbedding").value.trim()}}:{})}:{})
  }});
  const blob=new Blob([JSON.stringify(profile,null,2)+"\n"],{type:"application/json"});
  const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="runtime-profile.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  notice("Validated profile exported. Active host unchanged.");
});});

function mib(value){return value===null||value===undefined?"Unavailable":(value/1048576).toFixed(1)+" MiB";}
async function refreshMonitor(){
  const enabled=allowed("monitor.read")||allowed("history.read");
  $("monitorPanel").hidden=!enabled;$("monitorNav").hidden=!enabled;
  if(!enabled)return;
  const metrics=$("resourceMetrics");metrics.replaceChildren();
  if(allowed("monitor.read")){
    const v=await api("/monitor/status");
    const cards=[["Host current memory",mib(v.host_process_current_rss_bytes)],["Host peak memory",mib(v.host_process_peak_rss_bytes)],["Host CPU time",v.host_process_cpu_seconds_since_start+" s"],
      ["Database size",mib(v.database_bytes)],["Volume free",mib(v.volume_free_bytes)],
      ["Pending messages",String(v.mail_pending)],["Memory records",String(v.memory_records)],
      ["System available RAM",mib(v.system_memory?.available_bytes)],["System total RAM",mib(v.system_memory?.total_bytes)]];
    for(const [label,value] of cards){const card=element("article");card.append(element("span",label),element("strong",value));metrics.append(card);}
  }
  const samples=$("sampleList");samples.replaceChildren();
  if(allowed("monitor.read"))for(const s of (await api("/monitor/samples")).slice(0,5)){
    const row=element("div",undefined,"eventrow");row.append(element("strong",mib(s.host_process_current_rss_bytes)),element("span",s.host_process_cpu_seconds_since_start+" s CPU"),element("small",s.created_utc));samples.append(row);
  }
  const compareEnabled=session.kind==="human"&&allowed("history.read")&&allowed("task.read");
  $("comparisonForm").hidden=!compareEnabled;$("comparisonResult").replaceChildren();
  for(const id of ["compareFirst","compareSecond"]){
    const select=$(id),previous=select.value;select.replaceChildren();
    const blank=element("option","Select completed task");blank.value="";select.append(blank);
    if(compareEnabled)for(const t of rows.filter(t=>t.state==="completed")){
      const opt=element("option",t.recipient+" · "+t.permission+" · "+t.id.slice(0,8));opt.value=t.id;select.append(opt);
    }
    if([...select.options].some(o=>o.value===previous))select.value=previous;
  }
  const list=$("eventList");list.replaceChildren();
  if(allowed("history.read")){
    const events=await api("/history/list");
    for(const [label,records] of [["Task events",events.tasks],["Security events",events.security]]){
      const group=element("section",undefined,"eventgroup");group.tabIndex=0;group.setAttribute("aria-label",label);group.append(element("h4",label));
      if(!records.length)group.append(element("p","No events"));
      for(const e of records){const row=element("div",undefined,"eventrow");row.append(element("strong",e.action),element("span",e.actor+" · "+(e.task_id||"").slice(0,12)),element("small",e.created_utc||"Legacy timestamp unavailable"));group.append(row);}
      list.append(group);
    }
  }
}


$("memorySearchForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const list=$("memoryMatches");list.replaceChildren();
  const mode=allowed("memory.semantic")?$("memoryMode").value:"lexical";
  const result=mode==="lexical"?await api("/memory/search",{query:$("memoryQuery").value,limit:5}):
    await api("/memory/search/semantic",{query:$("memoryQuery").value,limit:5,mode});
  list.append(element("p",result.results.length+" match(es) among "+result.candidate_count+" visible records · "+result.method+". Human review required."));
  if(mode!=="lexical")list.append(element("p","Model: "+result.embedding_model+" · Accounted tokens: "+result.accounted_tokens+" · Up to "+result.candidate_limit+" recent previews."));
  for(const item of result.results){
    const row=element("article",undefined,"eventrow");
    row.append(element("strong",(item.owner===null?"Shared":"Personal")+" · score "+item.score.toFixed(3)),
      scrollRegion(item.text+(item.truncated?" … (preview)":""),"Memory record preview"));
    list.append(row);
  }
});});
$("comparisonForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const box=$("comparisonResult");box.replaceChildren();
  const result=await api("/history/compare",{first_task_id:$("compareFirst").value,second_task_id:$("compareSecond").value});
  box.append(element("strong",result.exact_agreement?"Exact agreement":"Results differ"),
    element("p",result.first.agent+" / "+result.second.agent+" · human review required. Claims not verified."));
});});
