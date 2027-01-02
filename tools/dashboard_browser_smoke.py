"""Optional real-browser smoke test using a locally installed ChromeDriver.

No extra Python dependency. Only opens the disposable loopback demo.
"""
import base64
import json
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
import urllib.error

from tools.dashboard_accessibility import DOM_CHECKS, verify_accessibility
from alumicitadel.host import build_host
from alumicitadel.core import Agent,Organization
from alumicitadel.local_api import create_server

def main():
    driver = shutil.which("chromedriver")
    if not driver:
        raise RuntimeError("ChromeDriver is not installed")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    proc=subprocess.Popen([driver,f"--port={port}","--allowed-ips=127.0.0.1"],
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    endpoint=f"http://127.0.0.1:{port}"
    sid=None
    def request(path,body=None,method=None,timeout=15):
        data=json.dumps(body).encode() if body is not None else None
        req=urllib.request.Request(endpoint+path,data=data,method=method,
                                   headers={"Content-Type":"application/json"})
        with opener.open(req,timeout=timeout) as response:
            value=json.load(response).get("value")
        return value
    def wait(fn, seconds=15):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            try:
                result=fn()
                if result:return result
            except (OSError,urllib.error.URLError):
                pass
            time.sleep(.1)
        raise RuntimeError("Browser condition not satisfied")
    try:
        wait(lambda:request("/status").get("ready") is True)
        session=request("/session",{"capabilities":{"alwaysMatch":{"browserName":"chrome",
            "goog:chromeOptions":{"args":["--headless=new","--disable-dev-shm-usage",
                                           "--window-size=1440,950","--disable-background-networking"]}}}},timeout=60)
        sid=session["sessionId"]
        prefix="/session/"+sid
        def js(script,*args):
            return request(prefix+"/execute/sync",{"script":script,"args":args})
        def check(script):
            try:
                wait(lambda:js("return Boolean("+script+")"))
            except RuntimeError:
                # Only synthetic fixtures are used; never capture session tokens.
                print("Browser condition:",script)
                print("Dashboard status:",js("return {status:document.querySelector('#status')?.textContent,identity:document.querySelector('#identity')?.textContent,logoutDisabled:document.querySelector('#logout')?.disabled}"))
                raise
        def audit(profile_ids=()):
            dom=js("return ("+DOM_CHECKS+")()")
            ax=request(prefix+"/goog/cdp/execute",{"cmd":"Accessibility.getFullAXTree","params":{}})
            result=verify_accessibility(dom,ax["nodes"],expected_profile_ids=profile_ids)
            print("Targeted browser accessibility checks:",result)
        def key(value):
            request(prefix+"/actions",{"actions":[{"type":"key","id":"keyboard","actions":[{"type":"keyDown","value":value},{"type":"keyUp","value":value}]}]})
        with tempfile.TemporaryDirectory() as folder:
            common={"research","message","memory.read","skill.word_count","skill.verify_evidence","skill.fetch_source","skill.numeric_summary","plan.propose","learning.read","learning.propose","learning.apply"}
            org=Organization([Agent("lead","Team lead",permissions=common|{"plan.manage"}),Agent("worker","Analyst","lead",common)])
            r=build_host(Path(folder)/"browser.sqlite3",organization=org)
            sessions={"lead":r.provisioner.issue_agent("lead"),"worker":r.provisioner.issue_agent("worker"),
                      "reviewer":r.provisioner.issue_human("reviewer")}
            r.memory.write(sessions["reviewer"],"worker","Synthetic cafe record")
            r.memory.write(sessions["reviewer"],"lead","Synthetic cafe private other")
            with create_server(r) as server:
                thread=threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    request(prefix+"/url",{"url":f"http://127.0.0.1:{server.server_port}/"})
                    def connect(role):
                        js("document.getElementById('token').value=arguments[0];document.getElementById('loginForm').requestSubmit();",sessions[role])
                        check("document.querySelector('#status').textContent==='Connected.'")
                    def switch(role):
                        check("!document.getElementById('logout').disabled")
                        js("document.getElementById('logout').click()")
                        check("!document.getElementById('login').hidden && document.querySelector('#sectionNav').hidden && document.querySelector('#welcomeSteps').children.length===0 && document.querySelector('#skillsList').children.length===0 && document.querySelector('#evidenceList').children.length===0 && document.querySelector('#learningProposals').children.length===0 && document.querySelector('#learningJournal').children.length===0 && document.querySelector('#taskLearningUse')===null && document.querySelector('#learningFeedbackSummary').children.length===0 && document.querySelector('#performanceSummary').children.length===0 && document.querySelector('#performanceDetail').children.length===0 && document.querySelector('#parentTask').options.length===0")
                        connect(role)
                    def button(label):
                        wait(lambda:js("return [...document.querySelectorAll('button')].some(b=>b.textContent===arguments[0]&&!b.disabled)",label))
                        js("const b=[...document.querySelectorAll('button')].find(x=>x.textContent===arguments[0]);if(!b)throw new Error('Missing button');b.click()",label)
                    check("document.querySelector('#sectionNav').hidden")
                    # A real keyboard action must reach the skip link before the login inputs.
                    request(prefix+"/actions",{"actions":[{"type":"key","id":"keyboard","actions":[{"type":"keyDown","value":"\ue004"},{"type":"keyUp","value":"\ue004"}]}]})
                    check("document.activeElement.classList.contains('skip-link')")
                    key("\ue007")
                    check("document.activeElement.id==='mainContent'")
                    audit()
                    connect("lead")
                    check("!document.querySelector('#skillsPanel').hidden && document.querySelector('#skillsList').textContent.includes('skill.numeric_summary') && !document.querySelector('#skillsList').textContent.includes('skill.csv_profile')")
                    check("document.activeElement.id==='welcome' && document.querySelector('#profileForm').hidden")
                    audit()
                    check("document.querySelector('#welcomeSteps').textContent.includes('Delegate a task') && !document.querySelector('#welcomeSteps').textContent.includes('Configure an organization')")
                    js("document.querySelector('#welcomeToggle').click()")
                    check("document.querySelector('#welcomeSteps').hidden && document.querySelector('#welcomeToggle').getAttribute('aria-expanded')==='false'")
                    js("document.querySelector('#welcomeToggle').click()")
                    check("!document.querySelector('#welcomeSteps').hidden")
                    check("!document.querySelector('#mailPanel').hidden")
                    js("document.querySelector('#mailBody').value='Synthetic status update';document.querySelector('#mailForm').requestSubmit()")
                    check("document.querySelector('#status').textContent==='Message sent.'")
                    js("document.getElementById('description').value=arguments[0];document.getElementById('submitForm').requestSubmit()", "Review plan. <img src=x onerror=alert(1)>")
                    check("document.querySelector('#taskState').textContent==='pending'")
                    switch("reviewer")
                    check("document.querySelector('#skillsList').textContent.includes('skill.csv_profile') && !document.querySelector('#skillsList').textContent.includes('skill.fetch_source')")
                    check("document.querySelector('#welcomeSteps').textContent.includes('Review pending tasks') && document.querySelector('#welcomeSteps').textContent.includes('Configure an organization') && !document.querySelector('#welcomeSteps').textContent.includes('Execute an approved task')")
                    js("document.querySelector('.taskrow').click()")
                    check("document.querySelector('#actions').textContent.includes('Approve')")
                    check("document.querySelector('.task-trace').textContent.includes('submitted')")
                    check("document.activeElement.id==='detailHeading' && document.querySelector('.taskrow').getAttribute('aria-pressed')==='true'")
                    button("Approve")
                    check("document.querySelector('#taskState').textContent==='approved'")
                    switch("worker")
                    check("document.querySelector('#skillsList').textContent.includes('skill.numeric_summary') && !document.querySelector('#skillsList').textContent.includes('skill.csv_profile')")
                    check("document.querySelector('#welcomeSteps').textContent.includes('Execute an approved task') && !document.querySelector('#welcomeSteps').textContent.includes('Configure an organization')")
                    check("document.querySelector('#mailList').textContent.includes('Synthetic status update')")
                    check("!document.querySelector('#memoryPanel').hidden && document.querySelector('#memoryModeLabel').hidden")
                    js("document.querySelector('#memoryQuery').value='cafe';document.querySelector('#memorySearchForm').requestSubmit()")
                    check("document.querySelector('#memoryMatches').textContent.includes('Synthetic cafe record') && !document.querySelector('#memoryMatches').textContent.includes('private other')")
                    button("Acknowledge")
                    check("document.querySelector('#mailList').textContent.includes('No pending messages.')")
                    js("document.querySelector('.taskrow').click()")
                    check("document.querySelector('#actions').textContent.includes('Execute')")
                    button("Execute")
                    check("document.querySelector('#taskState').textContent==='completed'")
                    audit()
                    check("document.querySelector('#detail').textContent.includes('Simulated response')")
                    check("!document.querySelector('.task-trace')")
                    check("document.querySelectorAll('#detail img').length===0")
                    switch("reviewer")
                    check("document.querySelector('#welcomeSteps').textContent.includes('Review pending tasks') && document.querySelector('#welcomeSteps').textContent.includes('Configure an organization') && !document.querySelector('#welcomeSteps').textContent.includes('Execute an approved task')")
                    js("document.querySelector('.taskrow').click()")
                    check("document.querySelector('#taskState').textContent==='completed'")
                    check("localStorage.length===0 && sessionStorage.length===0")
                    check("document.querySelector('#eventList').textContent.includes('complete')")
                    check("document.querySelector('.task-trace').textContent.includes('complete') && document.querySelector('.task-trace').textContent.includes('approve')")
                    check("!document.querySelector('#evidencePanel').hidden")
                    button("Use task in evidence ledger")
                    check("document.querySelector('#evidenceTaskId').value.length===32")
                    js("document.querySelector('#evidenceRegisterForm').requestSubmit()")
                    check("document.querySelector('#status').textContent==='Evidence reference registered. Claims not verified.' && document.querySelector('#evidenceDetail').textContent.includes('Unreviewed')")
                    js("document.querySelector('#evidenceDecision').value='retain_reference';document.querySelector('#evidenceNote').value='Synthetic review <img src=x onerror=alert(1)>';document.querySelector('#evidenceQuestions').value='What source is missing?';document.querySelector('#evidenceReviewForm').requestSubmit()")
                    check("document.querySelector('#status').textContent==='Evidence review recorded. Memory unchanged.' && document.querySelector('#evidenceDetail').textContent.includes('Retained as reference')")
                    check("document.querySelector('#evidenceDetail').textContent.includes('What source is missing?') && document.querySelectorAll('#evidenceDetail img').length===0")
                    switch("worker")
                    check("document.querySelector('#evidencePanel').hidden && document.querySelector('#evidenceList').children.length===0 && !document.querySelector('#evidenceDetail').textContent.includes('Synthetic review')")
                    js("document.querySelector('.taskrow').click()")
                    check("document.querySelector('#taskState').textContent==='completed'")
                    button("Use task for learning")
                    check("document.querySelector('#learningTaskId').value.length===32")
                    js("document.querySelector('#learningEntryTitle').value='Synthetic learning lesson';document.querySelector('#learningContent').value='Review source <img src=x onerror=alert(1)>';document.querySelector('#learningRationale').value='Check against evidence';document.querySelector('#learningLimitations').value='Synthetic fixture only';document.querySelector('#learningProposeForm').requestSubmit()")
                    check("document.querySelector('#status').textContent==='Learning proposal submitted for human review.' && document.querySelector('#learningDetail').textContent.includes('Pending review')")
                    check("document.querySelector('#learningJournal').textContent.includes('No currently published references')")
                    switch("reviewer")
                    check("document.querySelector('#evidenceList').textContent.includes('Retained as reference')")
                    js("document.querySelector('#learningProposals button').click()")
                    check("document.querySelector('#learningDetail').textContent.includes('Supporting evidence: retain_reference')")
                    button("Inspect supporting evidence")
                    check("document.querySelector('#evidenceDetail').textContent.includes('Retained as reference')")
                    js("window.confirm=()=>true;document.querySelector('#learningDecision').value='publish';document.querySelector('#learningReviewNote').value='Synthetic private learning note';document.querySelector('#learningReviewForm').requestSubmit()")
                    check("document.querySelector('#status').textContent==='Learning review recorded. Ordinary memory unchanged.' && document.querySelector('#learningDetail').textContent.includes('Published reference')")
                    switch("worker")
                    check("document.querySelector('#learningJournal').textContent.includes('Synthetic learning lesson') && document.querySelector('#learningJournal').textContent.includes('Review source <img') && document.querySelectorAll('#learningJournal img').length===0")
                    check("!document.querySelector('#learningJournal').textContent.includes('Synthetic private learning note')")
                    switch("lead")
                    check("document.querySelector('#learningJournal').textContent.includes('No currently published references') && !document.querySelector('#learningJournal').textContent.includes('Synthetic learning lesson')")
                    js("document.querySelector('#description').value='Review source for this synthetic task';document.querySelector('#submitForm').requestSubmit()")
                    check("document.querySelector('#taskState').textContent==='pending'")
                    switch("reviewer")
                    js("document.querySelector('#tasklist .taskrow').click()")
                    check("document.querySelector('#taskState').textContent==='pending'")
                    button("Approve")
                    check("document.querySelector('#taskState').textContent==='approved'")
                    switch("worker")
                    js("document.querySelector('#tasklist .taskrow').click()")
                    check("document.querySelector('#taskState').textContent==='approved'")
                    button("Find reviewed references")
                    check("document.querySelector('#learningUseSuggestions').textContent.includes('Synthetic learning lesson')")
                    js("document.querySelector('#learningUseRequest input[type=checkbox]').checked=true")
                    button("Request reference use")
                    check("document.querySelector('#taskLearningUse').textContent.includes('Context status: pending')")
                    check("!document.querySelector('#actions').textContent.includes('Execute with reviewed references')")
                    switch("reviewer")
                    js("document.querySelector('#tasklist .taskrow').click()")
                    check("document.querySelector('#taskLearningUse').textContent.includes('Exact proposed model prompt') && document.querySelectorAll('#taskLearningUse img').length===0")
                    js("document.querySelector('#learningUseReviewNote').value='Synthetic private context review';window.confirm=()=>true")
                    button("Approve reference use")
                    check("document.querySelector('#taskLearningUse').textContent.includes('Context status: approved')")
                    switch("worker")
                    js("document.querySelector('#tasklist .taskrow').click();window.confirm=()=>true")
                    check("document.querySelector('#actions').textContent.includes('Execute with reviewed references') && !document.querySelector('#taskLearningUse').textContent.includes('Synthetic private context review')")
                    audit()
                    button("Execute with reviewed references")
                    check("document.querySelector('#taskState').textContent==='completed' && document.querySelector('#taskLearningUse').textContent.includes('Context status: used')")
                    switch("reviewer")
                    js("document.querySelector('#tasklist .taskrow').click()")
                    check("document.querySelector('#learningUseFeedbackNote')!==null")
                    js("document.querySelector('#learningUseOutcome').value='not_helpful';document.querySelector('#learningUseIssue').value='format';document.querySelector('#learningUseFeedbackNote').value='Synthetic private outcome feedback'")
                    button("Record outcome feedback")
                    check("document.querySelector('#taskLearningUse').textContent.includes('Human feedback: not_helpful · format')")
                    button("Review learning outcomes")
                    check("document.querySelector('#learningFeedbackSummary').textContent.includes('1 reviewed applications')")
                    check("!document.querySelector('#performancePanel').hidden")
                    button("Refresh performance")
                    check("document.querySelector('#performanceSummary').textContent.includes('valid model tasks')")
                    js("document.querySelector('#performanceTask').selectedIndex=1;document.querySelector('#performanceInspectForm').requestSubmit()")
                    check("document.querySelector('#performanceDetail').textContent.includes('reviewed_references') && !document.querySelector('#performanceReviewForm').hidden")
                    js("document.querySelector('#performanceCorrectness').value='1';document.querySelector('#performanceRelevance').value='2';document.querySelector('#performanceCompleteness').value='1';document.querySelector('#performanceNote').value='Synthetic private score <img src=x onerror=alert(1)>';document.querySelector('#performanceReviewForm').requestSubmit()")
                    check("document.querySelector('#status').textContent==='Performance review recorded. Routing unchanged.' && document.querySelector('#performanceDetail').textContent.includes('Review status: scored')")
                    check("document.querySelector('#performanceDetail').textContent.includes('Synthetic private score') && document.querySelectorAll('#performanceDetail img').length===0 && !document.querySelector('#performanceSummary').textContent.includes('Synthetic private score')")
                    audit()
                    switch("worker")
                    check("document.querySelector('#performancePanel').hidden && document.querySelector('#performanceDetail').children.length===0 && document.querySelector('#performanceSummary').children.length===0")
                    switch("reviewer")
                    check("!document.querySelector('#draftPanel').hidden")
                    check("document.querySelector('#memoryPanel').hidden && document.querySelector('#memoryMatches').textContent==='' && !document.querySelector('#comparisonForm').hidden")
                    check("document.querySelector('#budgetContent').textContent.includes('Active routing')")
                    check("document.querySelector('.setup-help').textContent.includes('init new-workspace --organization organization-draft.json')")
                    check("document.querySelector('#sampleList').textContent.includes('CPU')")
                    check("document.querySelector('#presetSelect').options.length===6")
                    # Confirm explicitly in the disposable browser; no real operator draft is modified.
                    js("window.confirm=()=>true;document.querySelector('#presetSelect').value='corporation';document.querySelector('#presetLoad').click()")
                    check("document.querySelector('#draftList').textContent.includes('CEO') && document.querySelector('#profileForm').hidden")
                    check("!document.querySelector('#orgList').textContent.includes('CEO')")
                    button("Reload saved draft")
                    check("document.querySelector('#draftRevision').textContent==='Revision 0' && !document.querySelector('#draftSave').disabled")
                    js("document.querySelector('#draftId').value='editor';document.querySelector('#draftRole').value='Editor';document.querySelector('#draftManager').value='lead';document.querySelector('#draftAgentForm').requestSubmit()")
                    check("document.querySelector('#draftRevision').textContent.includes('unsaved')")
                    button("Save validated draft")
                    check("document.querySelector('#draftRevision').textContent==='Revision 1'")
                    check("document.querySelector('#draftList').textContent.includes('editor')")
                    check("!document.querySelector('#profileForm').hidden && document.querySelectorAll('#profileRows .profile-row').length===2")
                    js("document.querySelector('#profileBackend').value='ollama';document.querySelector('#profileBackend').dispatchEvent(new Event('change'));document.querySelector('#profileModel').value='synthetic-local';document.querySelector('#profileBudget').value='4096';document.querySelector('.profile-cap').value='2000';document.querySelector('.profile-override').value='synthetic-other';")
                    check("!document.querySelector('#profileModelLabel').hidden")
                    audit(("worker","editor"))
                    check("document.querySelector('#draftList [aria-pressed=true]')!==null")
                    js("document.querySelector('#draftList button').focus()")
                    key("\ue007")
                    check("document.activeElement.id==='draftFormTitle'")
                    # Return to the same exported profile workflow after keyboard editing.
                    js("document.querySelector('#profileBackend').value='ollama';document.querySelector('#profileBackend').dispatchEvent(new Event('change'));")
                    # Capture only the synthetic exported profile, not any credential.
                    js("const original=URL.createObjectURL;URL.createObjectURL=(blob)=>{blob.text().then(t=>window.testProfile=JSON.parse(t));return original(blob)};document.querySelector('#profileForm').requestSubmit()")
                    check("document.querySelector('#status').textContent==='Validated profile exported. Active host unchanged.' && window.testProfile?.budget===4096 && window.testProfile?.backend==='ollama'")
                    check("document.querySelector('#budgetContent').textContent.includes('Estimated token budget remaining')")
                    js("delete window.testProfile;document.querySelector('#profileLowMemory').checked=true;document.querySelector('#profileLowMemory').dispatchEvent(new Event('change'));document.querySelector('.profile-task-routes').value='research=synthetic-other';document.querySelector('#profileForm').requestSubmit()")
                    check("window.testProfile?.schema===2 && window.testProfile?.task_model_overrides.worker.research==='synthetic-other' && window.testProfile?.local_resource_policy.min_available_ram_mib===2048")
                    js("delete window.testProfile")
                    # Explicitly permit the new draft agent; export schema 3 without touching active host.
                    js("[...document.querySelectorAll('#draftList button')].find(b=>b.textContent.includes('editor')).click();document.querySelector('#draftPermissions').value='research, memory.read, memory.semantic';document.querySelector('#draftAgentForm').requestSubmit()")
                    button("Save validated draft")
                    check("document.querySelector('#draftRevision').textContent==='Revision 2'")
                    js("document.querySelector('#profileBackend').value='ollama';document.querySelector('#profileBackend').dispatchEvent(new Event('change'));document.querySelector('#profileModel').value='synthetic-local';document.querySelector('#profileLowMemory').checked=true;document.querySelector('#profileLowMemory').dispatchEvent(new Event('change'));document.querySelector('#profileSemantic').checked=true;document.querySelector('#profileSemantic').dispatchEvent(new Event('change'));document.querySelector('#profileForm').requestSubmit()")
                    check("window.testProfile?.schema===3 && window.testProfile?.semantic_memory.embedding_model==='bge-m3:567m'")
                    js("delete window.testProfile")

                    check("!document.querySelector('#orgList').textContent.includes('editor')")
                    js("document.querySelector('#draftPanel').scrollIntoView({block:'start'})")
                    Path("editor-smoke.png").write_bytes(base64.b64decode(request(prefix+"/screenshot")))
                    js("window.scrollTo(0,0)")
                    out=Path("browser-smoke.png")
                    out.write_bytes(base64.b64decode(request(prefix+"/screenshot")))
                    request(prefix+"/window/rect",{"width":390,"height":844})
                    audit(("worker","editor"))
                    Path("mobile-smoke.png").write_bytes(base64.b64decode(request(prefix+"/screenshot")))
                    try:
                        check("document.documentElement.scrollWidth<=window.innerWidth")
                    except RuntimeError:
                        offenders=js("return [...document.querySelectorAll('*')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,12).map(e=>({tag:e.tagName,id:e.id,width:Math.round(e.getBoundingClientRect().width)}))")
                        print("Overflow diagnostics:",json.dumps(offenders))
                        raise
                    # Real browser manual plan flow: distinct sessions, two approval layers,
                    # and a dependency becomes ready only after the preceding task completes.
                    switch("lead")
                    check("!document.querySelector('#plansPanel').hidden && !document.querySelector('#planCreateArea').hidden")
                    js("document.querySelector('#manualObjective').value='Synthetic supervised plan';const select=document.querySelector('.plan-assignment');select.value=[...select.options].find(o=>o.textContent==='worker · research').value;document.querySelector('.plan-step-description').value='First synthetic step';document.querySelector('#addPlanStep').click();const rows=document.querySelectorAll('#manualSteps fieldset');const s=rows[1].querySelector('select');s.value=[...s.options].find(o=>o.textContent==='worker · research').value;rows[1].querySelector('.plan-step-description').value='Second synthetic step';rows[1].querySelector('.plan-step-deps').value='step1';document.querySelector('#manualPlanForm').requestSubmit()")
                    check("document.querySelector('#planDetail').textContent.includes('Synthetic supervised plan') && document.querySelector('#planDetail').textContent.includes('not_submitted')")
                    switch("reviewer")
                    check("!document.querySelector('#plansPanel').hidden && document.querySelector('#planCreateArea').hidden")
                    js("document.querySelector('#plansList button').click()")
                    check("document.querySelector('#planDetail').textContent.includes('Approve plan')")
                    button("Approve plan")
                    check("document.querySelector('#planDetail').textContent.includes('Reviewer: reviewer')")
                    switch("lead")
                    js("document.querySelector('#plansList button').click()")
                    check("document.querySelector('#planDetail').textContent.includes('Submit step step1') && !document.querySelector('#planDetail').textContent.includes('Submit step step2')")
                    button("Submit step step1")
                    check("document.querySelector('#planDetail').textContent.includes('Inspect task step1') && !document.querySelector('#planDetail').textContent.includes('Submit step step2')")
                    switch("reviewer")
                    js("document.querySelector('#plansList button').click()")
                    check("document.querySelector('#planDetail').textContent.includes('Inspect task step1')")
                    button("Inspect task step1")
                    check("document.querySelector('#taskState').textContent==='pending'")
                    button("Approve")
                    check("document.querySelector('#taskState').textContent==='approved'")
                    switch("worker")
                    check("document.querySelector('#plansPanel').hidden && document.querySelector('#planDetail').textContent==='Select a plan.'")
                    js("document.querySelector('#tasklist .taskrow').click()")
                    check("document.querySelector('#taskState').textContent==='approved'")
                    button("Execute")
                    check("document.querySelector('#taskState').textContent==='completed'")
                    switch("lead")
                    js("document.querySelector('#plansList button').click()")
                    check("document.querySelector('#planDetail').textContent.includes('Submit step step2')")
                    audit()
                    switch("reviewer")
                    # An interrupted execution is created by the trusted synthetic fixture;
                    # the reviewer discovers and recovers it using the actual browser.
                    crashed=r.gateway.submit(sessions["lead"],"worker","research","Interrupted synthetic task")
                    r.gateway.transition(sessions["reviewer"],crashed.id,"approve")
                    r.gateway._start_execution(sessions["worker"],crashed.id)
                    r.budget.reserve("worker","mock",25,task_id=crashed.id)
                    button("Refresh")
                    check("document.querySelector('#runningList button') !== null && !document.querySelector('#logout').disabled")
                    js("document.querySelector('#runningList button').click()")
                    check("document.querySelector('#taskState').textContent==='running'")
                    button("Recover interrupted")
                    check("document.querySelector('#taskState').textContent==='failed' && document.querySelector('#runningList').textContent.includes('No running tasks.')")
                    check("document.querySelector('#budgetContent').textContent.includes('1 interrupted estimates retained')")
                    # Expiration clears visible and client-side state without waiting for a request.
                    sessions["short"]=r.provisioner.issue_agent("lead",ttl=4)
                    switch("short")
                    check("!document.querySelector('#login').hidden && document.querySelector('#identity').textContent==='Disconnected' && document.querySelector('#tasklist').children.length===0")
                    connect("reviewer")
                    r.gateway._sessions.revoke(sessions["reviewer"])
                    button("Refresh")
                    check("!document.querySelector('#login').hidden && document.querySelector('#orgList').children.length===0 && document.querySelector('#draftList').children.length===0 && localStorage.length===0 && sessionStorage.length===0")
                    print("Real browser: independent submit, review, execute, result, safe text and responsive layout, draft editing, profile export, keyboard skip link, preset loading, messages monitor history and supervised plan dependencies passed.")
                finally:
                    server.shutdown()
                    thread.join(5)
    finally:
        if sid:
            try: request("/session/"+sid,method="DELETE")
            except OSError: pass
        proc.terminate()
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill();proc.wait()

if __name__=="__main__":
    main()
