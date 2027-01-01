"use strict";
const $ = id => document.getElementById(id);
let token = "", session = null, rows = [], agents = [], selected = null, busy = false;
let draft=null, draftAgent=null, draftDirty=false, presets=[];
let selectedPlan=null,planOptions=null,stepCounter=0;
let evidenceCurrent=null,evidenceNext=null;
let learningCurrent=null,learningNext=null,journalNext=null;
let performanceCurrent=null;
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
  learningCurrent=null;learningNext=null;journalNext=null;
  $("learningPanel").hidden=true;$("learningNav").hidden=true;$("learningProposals").replaceChildren();
  $("learningProposeForm").reset();$("learningProposeForm").hidden=true;$("learningOlder").hidden=true;
  $("learningJournalArea").hidden=true;$("learningJournal").replaceChildren();$("learningJournalOlder").hidden=true;
  clearLearningDetail();$("learningFeedbackSummary").replaceChildren();$("learningFeedbackArea").hidden=true;
  evidenceCurrent=null;evidenceNext=null;
  $("evidencePanel").hidden=true;$("evidenceNav").hidden=true;$("evidenceList").replaceChildren();
  $("evidenceRegisterForm").reset();$("evidenceRegisterForm").hidden=true;$("evidenceOlder").hidden=true;
  clearEvidenceDetail();
  $("skillsPanel").hidden=true;$("skillsNav").hidden=true;$("skillsList").replaceChildren();
  selectedPlan=null;planOptions=null;stepCounter=0;$("plansPanel").hidden=true;$("plansNav").hidden=true;
  $("planCreateArea").hidden=true;$("aiPlanArea").hidden=true;$("plansList").replaceChildren();$("planDetail").textContent="Select a plan.";
  $("manualPlanForm").reset();$("aiPlanForm").reset();$("manualSteps").replaceChildren();$("planningAgent").replaceChildren();$("planChoices").replaceChildren();$("planOptionNote").textContent="";
  $("comparisonForm").hidden=true;$("comparisonResult").replaceChildren();$("compareFirst").replaceChildren();$("compareSecond").replaceChildren();
  clearPerformance();$("performancePanel").hidden=true;$("performanceNav").hidden=true;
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
  if(allowed("plan.read"))step("Review supervised plans",session.kind==="human"?"Inspect and independently review plans; task approvals remain separate.":"Draft a plan or request an approved AI proposal. Submit individual steps only when dependencies are complete.","plansPanel");
  if(allowed("org.edit"))
    step("Configure an organization","Choose a preset or edit the draft, save and export. Activate only in a new workspace.","draftPanel");
  if(allowed("mail.read")||allowed("mail.send"))
    step("Read or send messages","Use your permitted direct reporting contacts. Acknowledge messages after reading.","mailPanel");
  if(allowed("learning.read")&&!$("learningPanel").hidden)
    step("Experience and decisions",session.kind==="human"?"Review proposals and explicitly publish only against retained evidence.":"Inspect published references or submit a proposal from your completed task.","learningPanel");
  if(session.kind==="human"&&allowed("evidence.read")&&!$("evidencePanel").hidden)
    step("Review evidence","Register a completed task, inspect its fingerprints and record a separate review decision.","evidencePanel");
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
  await refreshSkills();
  await refreshPlans();
  await refreshEvidence();
  await refreshLearning();
  await refreshMonitor();
  const performanceEnabled=session.kind==="human"&&allowed("performance.read")&&allowed("task.read");
  $("performancePanel").hidden=!performanceEnabled;$("performanceNav").hidden=!performanceEnabled;
  if(!performanceEnabled)clearPerformance();
  const running=await refreshRunning();
  if(selected&&(rows.some(t=>t.id===selected)||running.some(t=>t.id===selected))){await showTask(selected);}else{selected=null;$("detail").textContent="Select a task to inspect its description and result.";$("actions").replaceChildren();$("taskState").hidden=true;}
}
async function refreshSkills(){
  const enabled=allowed("skill.catalog");
  $("skillsPanel").hidden=!enabled;$("skillsNav").hidden=!enabled;
  const list=$("skillsList");list.replaceChildren();
  if(!enabled)return;
  const skills=await api("/skills/catalog");
  if(!skills.length)list.append(element("p","No eligible registered skills for this session."));
  for(const skill of skills){
    const item=element("div",undefined,"usage-row");
    item.append(element("strong",skill.name),element("p",skill.description),
      element("p","Effect: "+skill.effect+" · Eligible recipients: "+(skill.eligible_recipients.join(", ")||"none")));
    if(skill.example!==null){
      const details=element("details");
      details.append(element("summary","Example task description"),scrollRegion(skill.example,"Example task description"));
      item.append(details);
    }
    list.append(item);
  }
}
const learningLabels={pending:"Pending review",published:"Published reference",suspended:"Suspended — supporting evidence changed",rejected:"Rejected",needs_revision:"Needs revision",revoked:"Revoked"};
const learningDecisionLabels={needs_revision:"Request revision",reject:"Reject",publish:"Publish as reference",revoke:"Revoke publication"};
function clearLearningDetail(){
  learningCurrent=null;$("learningDetail").textContent="Select a learning proposal.";
  $("learningReviewForm").reset();$("learningReviewForm").hidden=true;$("learningDecision").replaceChildren();
}
async function refreshLearning(before=null){
  const enabled=Boolean(session&&allowed("learning.read")&&allowed("task.read"));
  $("learningPanel").hidden=!enabled;$("learningNav").hidden=!enabled;
  $("learningProposeForm").hidden=!enabled||session.kind!=="agent"||!allowed("learning.propose");
  $("learningJournalArea").hidden=!enabled||session.kind!=="agent";
  $("learningFeedbackArea").hidden=!enabled||session.kind!=="human"||!allowed("learning.apply_feedback");
  $("learningFeedbackSummary").replaceChildren();
  const list=$("learningProposals");list.replaceChildren();learningNext=null;$("learningOlder").hidden=true;clearLearningDetail();
  if(before===null||!enabled){$("learningJournal").replaceChildren();journalNext=null;$("learningJournalOlder").hidden=true;}
  if(!enabled)return;
  const generation=epoch;
  try{
    const page=await api("/learning/proposals",{limit:25,before});
    learningNext=page.next_before;$("learningOlder").hidden=learningNext===null;
    if(!page.proposals.length)list.append(element("p","No proposals on this page."));
    for(const value of page.proposals){
      const b=element("button",undefined,"taskrow");b.type="button";
      const info=element("div",value.title);info.append(element("small",value.kind+" · "+value.scope+(value.author?" · "+value.author:"")));
      b.append(info,element("small",learningLabels[value.state]||value.state));
      b.addEventListener("click",()=>exclusive(()=>showLearning(value.proposal_id,true)));list.append(b);
    }
    if(before===null&&session.kind==="agent")await refreshJournal();
  }catch(error){
    if(generation!==epoch)throw error;
    list.textContent="Learning proposals unavailable. Inspect local integrity before proceeding.";
  }
}
async function refreshJournal(before=null){
  const list=$("learningJournal");list.replaceChildren();journalNext=null;$("learningJournalOlder").hidden=true;
  if(session?.kind!=="agent"||!allowed("learning.read"))return;
  const generation=epoch;
  try{
    const page=await api("/learning/journal",{limit:25,before});
    journalNext=page.next_before;$("learningJournalOlder").hidden=journalNext===null;
    if(!page.entries.length)list.append(element("p","No currently published references on this page."));
    for(const entry of page.entries){
      const article=element("div",undefined,"usage-row");
      article.append(element("strong",entry.title),element("p",entry.kind+" · "+entry.scope),scrollRegion(entry.content,"Lesson or decision"),
        element("p","Reasoning"),scrollRegion(entry.rationale,"Reasoning"),element("p","Limitations"),scrollRegion(entry.limitations.join("\n"),"Limitations"));
      list.append(article);
    }
  }catch(error){
    if(generation!==epoch)throw error;
    list.textContent="Journal unavailable. No unverified fallback displayed.";
  }
}
function renderLearning(value,focus=false){
  clearLearningDetail();learningCurrent=value;
  const detail=$("learningDetail"),p=value.proposal;
  detail.replaceChildren(element("strong",learningLabels[value.state]||value.state),
    element("p","A published reference does not establish fact or change agent permissions."),
    element("div",p.title,"detail-label"),scrollRegion(p.content,"Proposed content"),
    element("div","Reasoning","detail-label"),scrollRegion(p.rationale,"Proposal rationale"),
    element("div","Limitations","detail-label"),scrollRegion(p.limitations.join("\n"),"Proposal limitations"));
  if(session.kind==="human"){
    detail.append(element("div","Task linkage and review history","detail-label"),
      scrollRegion(JSON.stringify({task:p.task,author:p.author,scope:p.scope,reviews:value.reviews},null,2),"Task linkage and review history"));
    const candidate=value.candidate_evidence;
    if(candidate){
      detail.append(element("p","Supporting evidence: "+candidate.decision));
      const b=element("button","Inspect supporting evidence","secondary");b.type="button";
      b.addEventListener("click",()=>exclusive(async()=>{await showEvidence(candidate.record_id,true);$("evidencePanel").scrollIntoView();}));
      detail.append(b);
    }else detail.append(element("p","No matching evidence reference. Register and retain the linked task first."));
    const canReview=allowed("learning.review")&&value.review_count<16;
    $("learningReviewForm").hidden=!canReview;
    if(canReview){
      const choices=["needs_revision","reject"];
      if(value.decision==="publish")choices.push("revoke");
      if(value.review_count<15&&candidate?.decision==="retain_reference"&&allowed("learning.publish")&&
         (p.scope==="personal"||allowed("learning.publish_shared")))choices.push("publish");
      for(const decision of choices){const o=element("option",learningDecisionLabels[decision]);o.value=decision;$("learningDecision").append(o);}
    }
  }else detail.append(element("p","Linked task: "+value.task_id+" · "+p.scope));
  if(focus)$("learningDetailHeading").focus();
}
async function showLearning(id,focus=false){
  clearLearningDetail();const value=await api("/learning/read",{proposal_id:id});renderLearning(value,focus);
}
$("learningRefresh").addEventListener("click",()=>exclusive(()=>refreshLearning()));
$("learningOlder").addEventListener("click",()=>exclusive(async()=>{if(learningNext!==null)await refreshLearning(learningNext);}));
$("learningJournalOlder").addEventListener("click",()=>exclusive(async()=>{if(journalNext!==null)await refreshJournal(journalNext);}));
$("learningProposeForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const body={task_id:$("learningTaskId").value.trim(),kind:$("learningKind").value,scope:$("learningScope").value,
    title:$("learningEntryTitle").value,content:$("learningContent").value,rationale:$("learningRationale").value,
    limitations:$("learningLimitations").value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)};
  const bytes=s=>new TextEncoder().encode(s).length;
  if(!body.title.trim()||!body.content.trim()||!body.rationale.trim()||bytes(body.title)>128||bytes(body.content)>2048||
     bytes(body.rationale)>1024||body.limitations.length<1||body.limitations.length>8||body.limitations.some(x=>bytes(x)>256))
    throw new Error("Use nonblank title, content, reasoning and 1–8 bounded limitations (UTF-8 byte limits).");
  const value=await api("/learning/propose",body);$("learningProposeForm").reset();await refreshLearning();renderLearning(value,true);
  notice("Learning proposal submitted for human review.");
});});
$("learningReviewForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  if(!learningCurrent)return;
  const value=learningCurrent,decision=$("learningDecision").value,ev=value.candidate_evidence;
  const note=$("learningReviewNote").value;
  if(!note.trim()||new TextEncoder().encode(note).length>1024)throw new Error("Review note must be 1–1,024 UTF-8 bytes.");
  if(decision==="publish"&&!window.confirm(value.proposal.scope==="shared"
       ?"Publish this reference to all agents with learning-read permission? Confirm that you inspected the evidence and content for confidential information."
       :"Publish this personal reference after inspecting the evidence? It does not verify claims."))return;
  const body={proposal_id:value.proposal_id,expected_head:value.review_head,decision,note,
    evidence_id:decision==="publish"?ev?.record_id:null,evidence_head:decision==="publish"?ev?.review_head:null};
  clearLearningDetail();const updated=await api("/learning/review",body);await refreshLearning();renderLearning(updated,true);
  notice("Learning review recorded. Ordinary memory unchanged.");
});});
function clearEvidenceDetail(){
  evidenceCurrent=null;$("evidenceDetail").textContent="Select an evidence record.";
  $("evidenceReviewForm").reset();$("evidenceReviewForm").hidden=true;$("evidenceExport").hidden=true;
}
const evidenceLabels={unreviewed:"Unreviewed",retain_reference:"Retained as reference",exclude:"Excluded",needs_review:"Needs further review"};
async function refreshEvidence(before=null){
  const enabled=session?.kind==="human"&&allowed("evidence.read")&&allowed("task.read");
  $("evidencePanel").hidden=!enabled;$("evidenceNav").hidden=!enabled;
  $("evidenceRegisterForm").hidden=!enabled||!allowed("evidence.register");
  const list=$("evidenceList");list.replaceChildren();evidenceNext=null;$("evidenceOlder").hidden=true;
  clearEvidenceDetail();
  if(!enabled)return;
  const generation=epoch;
  try{
    const page=await api("/evidence/list",{limit:25,before});
    evidenceNext=page.next_before;$("evidenceOlder").hidden=evidenceNext===null;
    if(!page.records.length)list.append(element("p","No evidence records on this page."));
    for(const rec of page.records){
      const b=element("button",undefined,"taskrow");b.type="button";b.dataset.recordId=rec.record_id;
      const info=element("div",rec.permission);info.append(element("small",rec.recipient+" · "+rec.task_id.slice(0,8)));
      b.append(info,element("small",evidenceLabels[rec.decision]||rec.decision));
      b.addEventListener("click",()=>exclusive(()=>showEvidence(rec.record_id,true)));
      list.append(b);
    }
  }catch(error){
    if(generation!==epoch)throw error;
    list.textContent="Evidence list unavailable. Inspect database integrity before proceeding.";
  }
}
function renderEvidence(value,focus=false){
  clearEvidenceDetail();evidenceCurrent=value;
  const r=value.record,detail=$("evidenceDetail");
  detail.replaceChildren(element("strong",evidenceLabels[value.decision]||value.decision),
    element("p","Record and review hashes match the linked task. Claims and source authenticity are not verified."),
    element("div","Record SHA-256","detail-label"),scrollRegion(value.record_id,"Record SHA-256"),
    element("div","Task and provenance","detail-label"),scrollRegion(JSON.stringify(r,null,2),"Task and provenance"),
    element("div","Review history","detail-label"),
    scrollRegion(value.reviews.length?JSON.stringify(value.reviews,null,2):"No reviews recorded.","Evidence review history"));
  $("evidenceReviewForm").hidden=!allowed("evidence.review")||value.review_count>=16;
  $("evidenceExport").hidden=false;
  if(focus)$("evidenceDetailHeading").focus();
}
async function showEvidence(id,focus=false){
  clearEvidenceDetail();
  const value=await api("/evidence/read",{record_id:id});renderEvidence(value,focus);
}
$("evidenceRefresh").addEventListener("click",()=>exclusive(()=>refreshEvidence()));
$("evidenceOlder").addEventListener("click",()=>exclusive(async()=>{if(evidenceNext!==null)await refreshEvidence(evidenceNext);}));
$("evidenceRegisterForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const value=await api("/evidence/register",{task_id:$("evidenceTaskId").value.trim()});
  $("evidenceRegisterForm").reset();await refreshEvidence();renderEvidence(value,true);notice("Evidence reference registered. Claims not verified.");
});});
$("evidenceReviewForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  if(!evidenceCurrent)return;
  const data={record_id:evidenceCurrent.record_id,expected_head:evidenceCurrent.review_head,
    decision:$("evidenceDecision").value,note:$("evidenceNote").value,
    open_questions:$("evidenceQuestions").value.split(/\r?\n/).map(q=>q.trim()).filter(Boolean)};
  const bytes=s=>new TextEncoder().encode(s).length;
  if(!data.note.trim()||bytes(data.note)>1024||data.open_questions.length>8||data.open_questions.some(q=>bytes(q)>256))throw new Error("Use a nonblank note up to 1,024 UTF-8 bytes and at most eight questions of 256 bytes each.");
  // Clear stale detail immediately; reload after conflict or failed integrity check.
  clearEvidenceDetail();const value=await api("/evidence/review",data);
  await refreshEvidence();renderEvidence(value,true);notice("Evidence review recorded. Memory unchanged.");
});});
$("evidenceExport").addEventListener("click",()=>exclusive(async()=>{
  if(!evidenceCurrent||!window.confirm("Export a private manifest containing task IDs, supplied origins and reviewer notes? Do not share it without inspecting it."))return;
  const id=evidenceCurrent.record_id;clearEvidenceDetail();
  const value=await api("/evidence/read",{record_id:id});renderEvidence(value);
  const blob=new Blob([JSON.stringify(value,null,2)+"\n"],{type:"application/json"});
  const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="evidence-"+id+".json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  notice("Private evidence manifest exported.");
}));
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
function clearPerformanceDetail(){
  performanceCurrent=null;$("performanceDetail").replaceChildren();$("performanceReviewForm").reset();
  $("performanceReviewForm").hidden=true;$("performanceWithdraw").hidden=true;$("performanceSaveScore").hidden=false;
}
function clearPerformance(){
  clearPerformanceDetail();$("performanceSummary").replaceChildren();$("performancePairResult").replaceChildren();
  for(const id of ["performanceTask","performanceFirst","performanceSecond"]){
    const blank=element("option","Load performance first");blank.value="";$(id).replaceChildren(blank);
  }
}
const metricText=value=>value===null||value===undefined?"Unavailable":String(value);
const modelText=metadata=>metadata?.label||(metadata?"Unknown adapter":"Legacy or unavailable");
async function loadPerformance(){
  clearPerformance();
  const value=await api("/performance/summary");
  const box=$("performanceSummary");
  box.append(element("p",value.tasks.length+" valid model tasks in the latest "+value.terminal_sample+" terminal records"+(value.sample_truncated?" (sample limited to 100)":"")+
    " · "+value.excluded_non_model+" other task types · "+value.invalid_samples+" inconsistent records."));
  const groups=element("details");groups.append(element("summary","Agent and model groups ("+value.groups.length+")"));
  for(const g of value.groups){
    const item=element("div",undefined,"usage-row");
    const score=g.rubric_mean?Object.entries(g.rubric_mean).map(([k,v])=>k+" "+v+"/2").join(" · "):"No rubric scores";
    item.append(element("strong",g.agent+" · "+g.permission+" · "+modelText(g.metadata)+" · "+g.mode),
      element("p",g.completed+" completed / "+g.failed+" failed · "+g.reviewed_completed+" reviewed · "+score),
      element("p","Reported tokens: "+g.reported_tokens_total+" ("+g.reported_usage_count+" records) · Other accounted tokens: "+g.nonreported_accounted_tokens+" ("+g.nonreported_usage_count+" records) · Missing usage: "+g.missing_usage_count),
      element("p","Completed median adapter ms: "+metricText(g.completed_adapter_median_ms)+" ("+g.completed_adapter_samples+" samples) · task ms: "+metricText(g.completed_wall_median_ms)+" ("+g.completed_wall_samples+" samples)"));
    groups.append(item);
  }
  box.append(groups,element("h3","Matched learning observations"));
  if(!value.learning_comparisons.length)box.append(element("p","No rated matched learning pairs yet."));
  for(const g of value.learning_comparisons){
    const item=element("div",undefined,"usage-row");
    item.append(element("strong",g.agent+" · "+g.permission+" · "+modelText(g.metadata)),element("p",g.matched_distinct_inputs+" distinct matched inputs · "+g.assisted_higher+" higher / "+g.equal+" equal / "+g.assisted_lower+" lower"),
      element("p","Mean rubric total difference (out of 6): "+g.mean_rubric_total_delta+" · reported-token difference: "+metricText(g.mean_reported_token_delta)+" ("+g.reported_token_pairs+" pairs)"));box.append(item);
  }
  if(value.learning_comparisons_truncated)box.append(element("p","Showing first 20 learning comparison groups."));
  box.append(element("h3","Routing review candidates"));
  if(!value.routing_review_candidates.length)box.append(element("p",value.invalid_samples?"Inconsistent records detected; candidate recommendations withheld.":"No consistent preference across at least three distinct rated matched inputs."));
  for(const item of value.routing_review_candidates){
    const row=element("div",undefined,"usage-row");
    row.append(element("strong",item.candidate_label+" compared with "+item.comparison_label),element("p",item.permission+" · "+item.matched_distinct_inputs+" matched distinct inputs · rubric means "+item.candidate_mean_total+"/6 vs "+item.comparison_mean_total+"/6 · reviewer decision required"));box.append(row);
  }
  if(value.candidates_truncated)box.append(element("p","Showing first 20 review candidates."));
  box.append(element("p","Observational results, not a controlled benchmark or fact verification. No routing change."));
  for(const id of ["performanceTask","performanceFirst","performanceSecond"]){
    const select=$(id);select.replaceChildren();const blank=element("option","Choose a task");blank.value="";select.append(blank);
    for(const item of value.tasks.filter(t=>id==="performanceTask"||t.state==="completed")){
      const opt=element("option",item.agent+" · "+item.permission+" · "+item.mode+" · "+item.task_id.slice(0,8));opt.value=item.task_id;select.append(opt);
    }
  }
}
function renderPerformanceDetail(value){
  clearPerformanceDetail();performanceCurrent=value;
  const t=value.task,box=$("performanceDetail");
  box.append(element("strong",t.agent+" · "+t.state+" · "+t.mode),element("p","Adapter: "+modelText(t.usage?.metadata)+" · task elapsed ms: "+metricText(t.task_elapsed_ms)),
    element("p","Reported tokens: "+metricText(t.usage?.reported_tokens)+" · accounted: "+metricText(t.usage?.accounted_tokens)+" · adapter ms: "+metricText(t.usage?.adapter_elapsed_ms)),
    element("p","Review status: "+t.review_status+" · "+(t.scores?Object.entries(t.scores).map(([k,v])=>k+" "+v+"/2").join(" · "):"No current score")));
  const inspect=element("button","Inspect original task","secondary");inspect.type="button";inspect.addEventListener("click",()=>exclusive(async()=>{await showTask(t.task_id,true);$("tasks").scrollIntoView();}));box.append(inspect);
  if(value.reviews.length){
    const history=element("details");history.append(element("summary","Private review history"));
    for(const r of value.reviews)history.append(element("p","Revision "+r.revision+" · "+(r.scores?Object.entries(r.scores).map(([k,v])=>k+" "+v+"/2").join(" · "):"Withdrawn")),scrollRegion(r.note,"Private review note"));
    box.append(history);
  }
  if(t.state==="completed"&&allowed("performance.review")&&t.review_count<8){
    $("performanceReviewForm").hidden=false;
    $("performanceWithdraw").hidden=!value.reviews.length||value.reviews[value.reviews.length-1].scores===null;
    $("performanceSaveScore").hidden=t.review_count>=7;
    if(t.scores)for(const [key,id] of [["correctness","performanceCorrectness"],["relevance","performanceRelevance"],["completeness","performanceCompleteness"]])$(id).value=String(t.scores[key]);
  }
}
async function recordPerformance(scores){
  if(!performanceCurrent)return;
  const t=performanceCurrent.task,note=$("performanceNote").value;
  if(!note.trim())throw new Error("A private review note is required.");
  const result=await api("/performance/review",{task_id:t.task_id,expected_head:t.review_head,scores,note});
  await loadPerformance();$("performanceTask").value=t.task_id;renderPerformanceDetail(result);notice("Performance review recorded. Routing unchanged.");
}
$("performanceRefresh").addEventListener("click",()=>exclusive(async()=>{await loadPerformance();notice("Performance history refreshed.");}));
$("performanceInspectForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  clearPerformanceDetail();renderPerformanceDetail(await api("/performance/read",{task_id:$("performanceTask").value}));
});});
$("performanceReviewForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const values=["performanceCorrectness","performanceRelevance","performanceCompleteness"].map(id=>$(id).value);
  if(values.some(v=>v===""))throw new Error("Select all three human rubric scores.");
  await recordPerformance({correctness:Number(values[0]),relevance:Number(values[1]),completeness:Number(values[2])});
});});
$("performanceWithdraw").addEventListener("click",()=>{if(window.confirm("Withdraw the active rubric score? Review history is retained."))exclusive(()=>recordPerformance(null));});
$("performancePairForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const box=$("performancePairResult");box.replaceChildren();
  const r=await api("/performance/compare",{first_task_id:$("performanceFirst").value,second_task_id:$("performanceSecond").value});
  box.append(element("strong","Comparison: "+r.kind),element("p",modelText(r.first.usage?.metadata)+" / "+modelText(r.second.usage?.metadata)),
    element("p","Second minus first: reported tokens "+metricText(r.reported_token_delta_second_minus_first)+" · adapter ms "+metricText(r.adapter_elapsed_delta_ms_second_minus_first)),
    element("p",r.score_delta_second_minus_first?Object.entries(r.score_delta_second_minus_first).map(([k,v])=>k+" "+v).join(" · "):"Both tasks need current human scores for a rubric difference."),
    element("p",r.exact_result_agreement?"Exact output agreement; not verification.":"Outputs differ; not verification."),
    element("p","No causal effect or routing change established."));
});});
function ordinaryModelTask(t){
  return !["skill.","plan.","learning.","task.","org.","memory.","mail.","budget.","history.","monitor.","evidence."].some(prefix=>t.permission.startsWith(prefix));
}
async function renderLearningUse(t,detail,actions){
  const human=session.kind==="human"&&allowed("learning.apply_review");
  const agent=session.kind==="agent"&&t.recipient===session.id&&allowed("learning.apply")&&allowed("learning.read");
  if((!human&&!agent)||!ordinaryModelTask(t))return;
  const packet=await api("/learning/use/read",{task_id:t.id});
  if(packet.state==="none"&&(!agent||t.state!=="approved"))return;
  const panel=element("section",undefined,"task-trace");panel.id="taskLearningUse";
  const heading=element("h4","Reviewed learning context");panel.append(heading);
  detail.append(panel);
  if(packet.state==="none"){
    panel.append(element("p","Optional: find matching published references and request independent approval for their use. Ordinary execution remains unchanged."));
    const find=element("button","Find reviewed references","secondary");find.type="button";panel.append(find);
    const area=element("div");area.id="learningUseSuggestions";panel.append(area);
    find.addEventListener("click",()=>exclusive(async()=>{
      area.replaceChildren();
      const result=await api("/learning/use/suggest",{task_id:t.id});
      area.append(element("p","Matched terms in up to "+result.scanned+" recent visible references; results are not verified facts."));
      if(!result.suggestions.length){area.append(element("p","No bounded matching references."));return;}
      const form=element("form");form.id="learningUseRequest";
      const choices=[];
      for(const ref of result.suggestions){
        const label=element("label");
        const input=element("input");input.type="checkbox";
        label.append(input,document.createTextNode(" "+ref.title+" ("+ref.scope+")"));
        form.append(label,scrollRegion(ref.content,"Reference content"),scrollRegion(ref.limitations.join("\n"),"Reference limitations"));
        choices.push([input,{entry_id:ref.entry_id,review_head:ref.review_head}]);
      }
      form.append(element("p","Choose one or two references. The complete model prompt must fit 1,200 UTF-8 bytes."));
      const submit=element("button","Request reference use");submit.type="submit";form.append(submit);
      form.addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
        const references=choices.filter(([input])=>input.checked).map(([,ref])=>ref);
        if(references.length<1||references.length>2)throw new Error("Choose one or two references.");
        await api("/learning/use/request",{task_id:t.id,references});await refresh();notice("Reference use requested for independent review.");
      });});
      area.append(form);
    }));
    return;
  }
  panel.append(element("p","Context status: "+packet.state),element("p","Prior references are unverified data. An approved context does not change permissions or make model output reliable."));
  if(packet.prompt!==null)panel.append(element("p","Exact proposed model prompt"),scrollRegion(packet.prompt,"Exact proposed model prompt"));
  if(human&&((packet.state==="pending"||packet.state==="approved")&&t.state==="approved")){
    const form=element("form");const label=element("label","Private context review note");
    const note=element("textarea");note.id="learningUseReviewNote";note.required=true;note.maxLength=1024;label.append(note);form.append(label);
    const decisions=packet.state==="pending"?[["approve","Approve reference use"],["reject","Reject reference use"]]:[["revoke","Revoke reference use"]];
    for(const [decision,title] of decisions){
      const b=element("button",title);b.type="submit";b.value=decision;form.append(b);
    }
    form.addEventListener("submit",e=>{e.preventDefault();const decision=e.submitter?.value;if(!decision)return;
      if(decision==="approve"&&!window.confirm("Approve exactly this bounded model prompt for this task? References remain unverified."))return;
      exclusive(async()=>{await api("/learning/use/review",{task_id:t.id,expected_head:packet.review_head,decision,note:note.value});await refresh();notice("Reference review recorded.");});
    });panel.append(form);
  }
  if(agent&&t.state==="approved"&&packet.state==="approved"){
    const b=element("button","Execute with reviewed references");b.type="button";
    b.addEventListener("click",()=>{if(!window.confirm("Execute this task with the exact reviewed reference context? No automatic retry."))return;exclusive(async()=>{
      await api("/tasks/run-with-learning",{task_id:t.id,packet_id:packet.packet_id});await refresh();notice("Execution with reviewed references completed.");
    });});actions.append(b);
  }
  if(packet.state==="used"){
    panel.append(element("p","Context recorded at task start. This does not prove successful inference or correct output."));
    if(packet.feedback_outcome)panel.append(element("p","Human feedback: "+packet.feedback_outcome+" · "+packet.feedback_issue));
    else if(human&&allowed("learning.apply_feedback")&&["completed","failed"].includes(t.state)){
      const form=element("form"),outLabel=element("label","Reference usefulness"),out=element("select");
      out.id="learningUseOutcome";for(const i of ["helpful","not_helpful","inconclusive"]){const o=element("option",i.replace("_"," "));o.value=i;out.append(o);}outLabel.append(out);
      const issueLabel=element("label","Issue classification"),issue=element("select");issue.id="learningUseIssue";
      for(const i of ["none","incorrect_fact","irrelevant","missing_context","format","other"]){const o=element("option",i.replace("_"," "));o.value=i;issue.append(o);}issueLabel.append(issue);
      const noteLabel=element("label","Private feedback note"),note=element("textarea");note.id="learningUseFeedbackNote";note.required=true;note.maxLength=1024;noteLabel.append(note);
      const b=element("button","Record outcome feedback");b.type="submit";form.append(outLabel,issueLabel,noteLabel,b);
      form.addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
        if((out.value==="not_helpful")!==(issue.value!=="none"))throw new Error("Select an issue only for not helpful feedback.");
        await api("/learning/use/feedback",{task_id:t.id,packet_id:packet.packet_id,outcome:out.value,issue:issue.value,note:note.value});
        await refresh();notice("Human outcome feedback recorded.");
      });});panel.append(form);
    }
  }
}
$("learningFeedbackRefresh").addEventListener("click",()=>exclusive(async()=>{
  const area=$("learningFeedbackSummary");area.replaceChildren();
  const value=await api("/learning/use/summary");
  area.append(element("p",value.reviewed+" reviewed applications"+(value.truncated?" (bounded recent sample)":"")));
  for(const [key,count] of Object.entries(value.outcomes))area.append(element("p",key.replace("_"," ")+": "+count));
  area.append(element("p","Repeated reviewer issue labels: "+(value.recurring_issues.join(", ")||"None")));
  area.append(element("p","Reviewer labels are not causal evidence or model accuracy measurements."));
}));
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
  if(t.state==="completed"&&session.kind==="agent"&&allowed("learning.propose")&&allowed("learning.read")){
    const b=element("button","Use task for learning","secondary");b.type="button";
    b.addEventListener("click",()=>{if(!expiryCheck())return;$("learningTaskId").value=t.id;$("learningPanel").scrollIntoView();$("learningTaskId").focus();});
    actions.append(b);
  }
  if(t.state==="completed"&&session.kind==="human"&&allowed("evidence.register")&&allowed("evidence.read")){
    const b=element("button","Use task in evidence ledger","secondary");b.type="button";
    b.addEventListener("click",()=>{if(!expiryCheck())return;$("evidenceTaskId").value=t.id;$("evidencePanel").scrollIntoView();$("evidenceTaskId").focus();});
    actions.append(b);
  }
  await renderLearningUse(t,detail,actions);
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


function inputLabel(text,input){const label=element("label",text);label.append(input);return label;}
function assignmentSelect(){
  const select=document.createElement("select");select.required=true;select.className="plan-assignment";
  for(const [i,pair] of planOptions.choices.entries()){
    const opt=element("option",pair.recipient+" · "+pair.permission);opt.value=String(i);select.append(opt);
  }
  return select;
}
function addPlanStep(){
  if(!planOptions?.choices.length)return;
  if($("manualSteps").children.length>=planOptions.max_steps){notice("Maximum steps reached.",true);return;}
  const n=++stepCounter, box=element("fieldset",undefined,"plan-step");
  box.append(element("legend","Step "+n));
  const id=document.createElement("input");id.className="plan-step-id";id.required=true;id.maxLength=32;id.pattern="[a-z][a-z0-9_-]{0,31}";id.value="step"+n;
  const description=document.createElement("textarea");description.className="plan-step-description";description.required=true;description.maxLength=1200;description.rows=2;
  const deps=document.createElement("input");deps.className="plan-step-deps";deps.maxLength=255;deps.placeholder="step1, step2";
  const grid=element("div",undefined,"formgrid");grid.append(inputLabel("Step ID",id),inputLabel("Assignment",assignmentSelect()));
  const remove=element("button","Remove step "+n,"secondary");remove.type="button";
  remove.addEventListener("click",()=>{box.remove();if(!$("manualSteps").children.length)addPlanStep();});
  box.append(grid,inputLabel("Task description",description),inputLabel("Prerequisite IDs (comma-separated)",deps),remove);
  $("manualSteps").append(box);
}
$("addPlanStep").addEventListener("click",addPlanStep);
function populatePlanForms(opts){
  planOptions=opts;
  $("planCreateArea").hidden=!opts.choices.length;
  $("planOptionNote").textContent=opts.choices_truncated?"The dashboard lists the first 256 eligible assignments.":"";
  $("manualSteps").replaceChildren();stepCounter=0;addPlanStep();
  $("planningAgent").replaceChildren();$("planChoices").replaceChildren();
  for(const id of opts.planners){const opt=element("option",id);opt.value=id;$("planningAgent").append(opt);}
  $("aiPlanArea").hidden=!opts.planners.length;
  for(const [i,pair] of opts.choices.entries()){
    const check=document.createElement("input");check.type="checkbox";check.value=String(i);check.className="plan-choice";
    $("planChoices").append(inputLabel(pair.recipient+" · "+pair.permission,check));
  }
}
async function refreshPlans(){
  const enabled=allowed("plan.read");$("plansPanel").hidden=!enabled;$("plansNav").hidden=!enabled;
  if(!enabled)return;
  if(allowed("plan.manage")&&!planOptions)populatePlanForms(await api("/plans/options"));
  const plans=await api("/plans/list");
  const list=$("plansList");list.replaceChildren();
  if(!plans.length)list.append(element("p","No plans."));
  for(const plan of plans){
    const b=element("button",undefined,"taskrow"+(selectedPlan===plan.id?" selected":""));
    b.type="button";b.dataset.planId=plan.id;b.setAttribute("aria-pressed",String(selectedPlan===plan.id));
    const title=element("div",plan.objective_preview);title.append(element("small",plan.owner+" · "+plan.id.slice(0,8)));
    b.append(title,badge(plan.state));b.addEventListener("click",()=>exclusive(()=>showPlan(plan.id,true)));list.append(b);
  }
  if(selectedPlan&&plans.some(p=>p.id===selectedPlan))await showPlan(selectedPlan);
  else{selectedPlan=null;$("planDetail").textContent="Select a plan.";}
}
async function showPlan(id,focus=false){
  const plan=await api("/plans/read",{plan_id:id});selectedPlan=id;
  const detail=$("planDetail");detail.replaceChildren(element("p",plan.id),badge(plan.progress),
    element("div","Objective","detail-label"),scrollRegion(plan.objective,"Plan objective"),
    element("p","Owner: "+plan.owner+(plan.reviewer?" · Reviewer: "+plan.reviewer:"")));
  for(const row of $("plansList").querySelectorAll("button")){const match=row.dataset.planId===id;row.setAttribute("aria-pressed",String(match));row.classList.toggle("selected",match);}
  function action(label,fn){const b=element("button",label,"secondary");b.type="button";b.addEventListener("click",()=>exclusive(fn));return b;}
  function taskLink(taskId,label){return action(label,()=>showTask(taskId,true));}
  if(plan.source_task_id){
    detail.append(element("p","Planning task: "+plan.source_state),taskLink(plan.source_task_id,"Inspect planning task"));
    if(allowed("plan.manage")&&plan.state==="drafting"){
      if(plan.source_state==="completed")detail.append(action("Import completed proposal",async()=>{await api("/plans/import",{plan_id:id});await refreshPlans();notice("Proposal imported for independent plan review.");}));
      detail.append(action("Discard unimported proposal",async()=>{
        if(!window.confirm("Discard the plan draft? The separate planning task is not cancelled."))return;
        await api("/plans/discard",{plan_id:id});await refreshPlans();notice("Draft discarded.");
      }));
    }
  }
  if(plan.steps.length){
    detail.append(element("h4","Steps"));
    for(const step of plan.steps){
      const article=element("article",undefined,"plan-step");
      article.append(element("strong",step.id+" · "+step.recipient+" · "+step.permission),badge(step.state),
        scrollRegion(step.description,"Step "+step.id+" description"),
        element("p","Prerequisites: "+(step.depends_on.join(", ")||"none")));
      if(step.task_id)article.append(taskLink(step.task_id,"Inspect task "+step.id));
      if(allowed("plan.manage")&&step.ready)article.append(action("Submit step "+step.id,async()=>{
        await api("/plans/submit-step",{plan_id:id,step_id:step.id});await refresh();notice("Step submitted for separate task approval.");
      }));
      detail.append(article);
    }
  }
  if(allowed("plan.review")&&plan.state==="pending"){
    const controls=element("div",undefined,"actions");
    for(const [label,value] of [["Approve plan","approve"],["Reject plan","reject"]]){
      controls.append(action(label,async()=>{await api("/plans/review",{plan_id:id,action:value});await refreshPlans();notice((value==="approve"?"Plan approved.":"Plan rejected.")+" No task has been automatically submitted.");}));
    }
    detail.append(controls);
  }
  if(plan.events.length){
    detail.append(element("h4","Plan history"));
    for(const event of plan.events)detail.append(element("p",event.actor+" · "+event.action+(event.step_id?" · "+event.step_id:"")));
  }
  if(focus)$("planDetailHeading").focus();
}
$("plansRefresh").addEventListener("click",()=>exclusive(refreshPlans));
$("manualPlanForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const steps=[...$("manualSteps").children].map(box=>({
    id:box.querySelector(".plan-step-id").value.trim(),...planOptions.choices[Number(box.querySelector(".plan-assignment").value)],
    description:box.querySelector(".plan-step-description").value,depends_on:box.querySelector(".plan-step-deps").value.split(",").map(s=>s.trim()).filter(Boolean)}));
  const plan=await api("/plans/create",{objective:$("manualObjective").value,steps});
  selectedPlan=plan.id;$("manualPlanForm").reset();$("manualSteps").replaceChildren();stepCounter=0;addPlanStep();await refreshPlans();notice("Plan submitted for independent review.");
});});
$("aiPlanForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const choices=[...$("planChoices").querySelectorAll(":checked")].map(c=>planOptions.choices[Number(c.value)]);
  if(choices.length<1||choices.length>planOptions.max_choices)throw new Error("Choose one to "+planOptions.max_choices+" allowed assignments.");
  const plan=await api("/plans/request",{objective:$("aiObjective").value,planner:$("planningAgent").value,choices});
  selectedPlan=plan.id;$("aiPlanForm").reset();await refresh();notice("Planning task submitted for independent approval.");
});});
