"use strict";
const $ = id => document.getElementById(id);
let token = "", session = null, rows = [], agents = [], selected = null, busy = false;
function notice(text, error=false) { $("status").textContent=text; $("status").classList.toggle("error",error); }
function element(tag,text,cls) {const e=document.createElement(tag); if(text!==undefined)e.textContent=text; if(cls)e.className=cls; return e;}
async function api(path,body={}) {
  const response=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","Authorization":"Bearer "+token},body:JSON.stringify(body),cache:"no-store",credentials:"omit"});
  const data=await response.json();
  if(!response.ok)throw new Error(response.status===403?"Session expired or permission denied.":response.status===409?"Operation unavailable.":"Request failed ("+response.status+").");
  return data.data;
}
const allowed = op => session?.operations.includes(op);
function reset() {
  token="";session=null;rows=[];agents=[];selected=null;
  $("workspace").hidden=true;$("login").hidden=false;$("logout").hidden=true;
  $("identity").textContent="Disconnected";$("token").value="";$("description").value="";
  $("permission").value="research";$("filter").value="";
  for(const id of ["tasklist","detail","actions","orgList","budgetContent","recipient"])$(id).replaceChildren();
  $("taskState").hidden=true;notice("");
}
async function exclusive(fn) {
  if(busy)return;busy=true;
  const buttons=[...document.querySelectorAll("button")]; buttons.forEach(b=>b.disabled=true);
  try{await fn();}catch(err){notice(err.message||"Request failed.",true);}
  finally{busy=false;document.querySelectorAll("button").forEach(b=>b.disabled=false);}
}
$("loginForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  token=$("token").value.trim();
  try{session=await api("/session");}catch(e){token="";$("token").value="";throw e;}
  $("token").value="";$("login").hidden=true;$("workspace").hidden=false;$("logout").hidden=false;
  $("identity").textContent=session.id+" · "+session.kind;
  await refresh();notice("Connected.");
});});
$("logout").addEventListener("click",reset);
$("refresh").addEventListener("click",()=>exclusive(refresh));
$("filter").addEventListener("change",renderRows);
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
    b.append(info,badge(t.state));b.addEventListener("click",()=>exclusive(()=>showTask(t.id)));list.append(b);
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
  $("recipient").replaceChildren();
  children.forEach(a=>{const option=element("option",a.role+" ("+a.id+")");option.value=a.id;$("recipient").append(option);});
}
async function refresh(){
  rows=await api("/tasks/list");
  agents=allowed("org.read")?await api("/organization/list"):[];
  renderRows();renderOrg();
  const usage=$("budgetContent");usage.replaceChildren();
  if(allowed("budget.read")){
    const b=await api("/budget/status");usage.append(element("div",String(b.remaining),"budget-number"),element("p","Estimated token budget remaining"));
    for(const r of b.usage)usage.append(element("div",r[0]+" · "+r[1]+" — "+r[2]+" requests, "+r[3]+" charged ("+r[4]+" reported)","usage-row"));
  }else usage.textContent="Reviewer access required.";
  if(selected&&rows.some(t=>t.id===selected)){await showTask(selected);}else{selected=null;$("detail").textContent="Select a task to inspect its description and result.";$("actions").replaceChildren();$("taskState").hidden=true;}
}
async function showTask(id){
  const t=await api("/tasks/read",{task_id:id});selected=id;renderRows();
  const state=$("taskState");state.textContent=t.state;state.dataset.state=t.state;state.hidden=false;
  const detail=$("detail");detail.replaceChildren(element("p",t.id),element("div","Delegation","detail-label"),element("div",t.sender+" → "+t.recipient+" · "+t.permission,"detail-text"),element("div","Description","detail-label"),element("div",t.description,"detail-text"));
  if(t.result!==null&&t.result!==undefined)detail.append(element("div","Result","detail-label"),element("div",t.result,"detail-text"));
  const actions=$("actions");actions.replaceChildren();
  function action(label,route,grant,cls="",confirmText=""){
    if(!allowed(grant))return;
    const b=element("button",label,cls);
    b.addEventListener("click",()=>{if(confirmText&&!window.confirm(confirmText))return;exclusive(async()=>{
      await api(route,{task_id:id});await refresh();notice(label+" completed.");
    });});actions.append(b);
  }
  if(session.kind==="human"&&t.state==="pending"){action("Approve","/tasks/approve","task.approve");action("Reject","/tasks/reject","task.reject","danger");}
  if(session.kind==="human"&&t.state==="running")action("Recover interrupted","/tasks/recover","task.recover","danger","Mark an interrupted task failed? A live execution cannot be recovered.");
  if(session.kind==="agent"&&t.recipient===session.id&&t.state==="approved")action("Execute","/tasks/run","task.execute");
}
$("submitForm").addEventListener("submit",e=>{e.preventDefault();exclusive(async()=>{
  const t=await api("/tasks/submit",{recipient:$("recipient").value,permission:$("permission").value,description:$("description").value});
  $("description").value="";selected=t.id;await refresh();notice("Task submitted for independent approval.");
});});
