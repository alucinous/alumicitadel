"""Reviewer-only historical task evaluation; no execution or routing side effects."""
from dataclasses import asdict,replace
from datetime import datetime,timezone
from statistics import median
from collections import defaultdict
from itertools import combinations
from .tasks import Task
from .evidence_ledger import (_checked_body,_parse,_digest,_canonical,_sha,_identifier,
                              _ID,_SHA,_now,_text)
from .execution_metrics import unpack_descriptor

_RESERVED=("skill.","plan.","learning.","performance.","task.","org.","memory.","mail.","budget.","history.","monitor.","evidence.")
_DIMENSIONS=("correctness","relevance","completeness")
_MAX_SAMPLE=100
_MAX_REVISIONS=8


def _scores(value):
    if (not isinstance(value,dict) or set(value)!=set(_DIMENSIONS)
            or any(type(v) is not int or not 0<=v<=2 for v in value.values())):
        raise ValueError("Rubric requires integer 0–2 on every dimension")
    return dict(value)


def _duration(start,end):
    if start is None or end is None:
        return None
    a,b=(datetime.fromisoformat(v) for v in (start,end))
    if any(x.utcoffset()!=timezone.utc.utcoffset(None) for x in (a,b)):
        raise ValueError("Non-UTC lifecycle timestamp")
    ms=int((b-a).total_seconds()*1000)
    return ms if 0<=ms<=2**53-1 else None


def _number(value,maximum):
    if type(value) is not int or not 0<=value<=maximum:
        raise ValueError("Invalid metric")
    return value


class Performance:
    def __init__(self,learning_use):
        self.learning_use=learning_use
        self.ledger=learning_use.ledger
        self.gateway=learning_use.gateway
        with self.ledger._db() as db,db:
            db.execute("""CREATE TABLE IF NOT EXISTS performance_reviews (
                task_id TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL UNIQUE,
                body TEXT NOT NULL, PRIMARY KEY(task_id,revision))""")

    def _human(self,token,operation="performance.read"):
        p=self.gateway._authenticate(token)
        for grant in ("performance.read","task.read",operation):
            self.gateway._require(p,grant)
        if p.kind!="human" or p.id not in self.gateway._approvers:
            self.gateway._deny(p.id,"performance_denied")
        return p

    def _task(self,db,task_id):
        row=db.execute("SELECT body,revision FROM tasks WHERE id=?",(task_id,)).fetchone()
        if row is None:
            raise RuntimeError("Task unavailable")
        task=Task(**_parse(row[0]))
        if (task.id!=task_id or row[1]!=3 or task.state not in ("completed","failed")
                or task.permission.startswith(_RESERVED) or not isinstance(task.description,str)
                or task.state=="completed" and not isinstance(task.result,str)
                or task.state=="failed" and task.result is not None):
            raise ValueError("Terminal ordinary model task required")
        events=db.execute("SELECT seq,actor,action,created_utc FROM task_events WHERE task_id=? AND action!='denied' ORDER BY seq LIMIT 5",(task_id,)).fetchall()
        if (len(events)!=4 or [e[2] for e in events[:3]]!=["submitted","approve","start"]
                or events[0][1]!=task.sender or events[1][1] not in self.gateway._approvers
                or events[1][1] in (task.sender,task.recipient) or events[2][1]!=task.recipient
                or task.state=="completed" and events[3][1:3]!=(task.recipient,"complete")
                or task.state=="failed" and not (events[3][1:3]==(task.recipient,"fail")
                    or events[3][2]=="interrupted" and events[3][1] in self.gateway._approvers)):
            raise ValueError("Independent terminal lifecycle unavailable")
        return task,events

    def _usage(self,db,task,terminal):
        row=db.execute("""SELECT u.id,u.agent,u.model,u.reserved,u.actual,u.state,m.metadata,m.metadata_sha256,m.elapsed_ms
            FROM model_usage u LEFT JOIN model_execution_metrics m ON m.usage_id=u.id WHERE u.task_id=?""",(task.id,)).fetchone()
        if row is None:
            return None
        uid,agent,alias,reserved,actual,state,raw,digest,elapsed=row
        if (agent!=task.recipient or not isinstance(alias,str) or not alias
                or state not in ("reported","estimated","failed","interrupted","reserved")
                or (state=="reported")!=(actual is not None)
                or task.state=="completed" and state not in ("reported","estimated")
):
            raise ValueError("Task usage association invalid")
        _number(reserved,10**12)
        if reserved==0:raise ValueError("Empty reservation")
        if actual is not None:_number(actual,10**9)
        if elapsed is not None:_number(elapsed,2**53-1)
        if raw is None and (digest is not None or elapsed is not None):
            raise ValueError("Partial execution metadata")
        meta=unpack_descriptor(raw,digest) if raw is not None else None
        return {"usage_id":uid,"state":state,"metadata":meta,"route_alias":alias,
                "reported_tokens":actual,"accounted_tokens":actual if actual is not None else reserved,
                "adapter_elapsed_ms":elapsed}

    def _sample(self,db,task_id):
        task,events=self._task(db,task_id)
        usage=self._usage(db,task,events[-1][2])
        context=self.learning_use._load(db,task_id)
        used=context is not None and context["state"]=="used"
        if used and (context["packet"]["recipient"]!=task.recipient or
                context["packet"]["task_sha256"]!=_digest(asdict(replace(task,state="approved",result=None)))):
            raise ValueError("Learning use task link mismatch")
        mode="reviewed_references" if used else "ordinary"
        snapshot=_digest({"task":asdict(task),"events":events,"usage":usage,
                          "context_use_sha":context["use_sha"] if used else None})
        values={"task_id":task.id,"agent":task.recipient,"permission":task.permission,"state":task.state,
                "mode":mode,"usage":usage,"task_elapsed_ms":_duration(events[2][3],events[3][3]),
                "completed_utc":events[3][3] if task.state=="completed" else None}
        chain=self._chain(db,task.id)
        review=chain[-1] if chain else None
        stale=bool(review and review["snapshot_sha256"]!=snapshot)
        scores=review["scores"] if review and not stale else None
        values.update({"review_head":review["sha256"] if review else None,"review_count":len(chain),
                       "review_status":"stale" if stale else "scored" if scores is not None else "withdrawn" if review else "unreviewed",
                       "scores":scores})
        return task,values,snapshot,chain

    def _chain(self,db,task_id):
        rows=db.execute("SELECT revision,digest,body FROM performance_reviews WHERE task_id=? ORDER BY revision LIMIT ?",(task_id,_MAX_REVISIONS+1)).fetchall()
        if len(rows)>_MAX_REVISIONS:raise ValueError("Review revision bound exceeded")
        prev=None
        result=[]
        for index,(revision,digest,raw) in enumerate(rows,1):
            value=_checked_body(raw,digest)
            if (value.get("schema")!=1 or revision!=index or value.get("revision")!=revision
                    or value.get("task_id")!=task_id or value.get("previous_sha256")!=prev
                    or value.get("actor") not in self.gateway._approvers):
                raise ValueError("Performance review integrity mismatch")
            _identifier(value.get("snapshot_sha256"),_SHA)
            if value.get("scores") is not None:_scores(value["scores"])
            _text(value.get("note"),1024)
            result.append({**value,"sha256":digest})
            prev=digest
        return result

    def read(self,token,task_id):
        self._human(token)
        _identifier(task_id,_ID)
        with self.ledger._db() as db,db:
            db.execute("BEGIN")
            _,values,_,chain=self._sample(db,task_id)
            return {"task":values,"reviews":chain,"claims_verified":False}

    def review(self,token,task_id,expected_head,scores,note):
        p=self._human(token,"performance.review")
        _identifier(task_id,_ID)
        if expected_head is not None:_identifier(expected_head,_SHA)
        if scores is not None:scores=_scores(scores)
        _text(note,1024)
        with self.ledger._db() as db,db:
            db.execute("BEGIN IMMEDIATE")
            task,values,snapshot,chain=self._sample(db,task_id)
            if task.state!="completed" or p.id in (task.sender,task.recipient):
                raise PermissionError("Independent completed-task review required")
            if expected_head!=values["review_head"]:
                raise RuntimeError("Performance review revision conflict")
            if scores is None and (not chain or chain[-1]["scores"] is None):
                raise ValueError("No active score to withdraw")
            revision=len(chain)+1
            if revision>_MAX_REVISIONS or revision==_MAX_REVISIONS and scores is not None:
                raise RuntimeError("Review limit; final slot reserved for withdrawal")
            raw=_canonical({"schema":1,"task_id":task.id,"revision":revision,"previous_sha256":expected_head,
                       "snapshot_sha256":snapshot,"scores":scores,"actor":p.id,"note":note,"created_utc":_now()})
            db.execute("INSERT INTO performance_reviews VALUES (?,?,?,?)",(task.id,revision,_sha(raw),raw))
            _,values,_,chain=self._sample(db,task_id)
            return {"task":values,"reviews":chain,"claims_verified":False}

    @staticmethod
    def _meta(sample):
        return (sample["usage"] or {}).get("metadata")

    def _pair_kind(self,a,b):
        ta,sa=a;tb,sb=b
        ma,mb=self._meta(sa),self._meta(sb)
        if (ta.id==tb.id or ta.state!="completed" or tb.state!="completed" or ta.sender!=tb.sender
                or ta.parent_id is not None or tb.parent_id is not None
                or ta.description!=tb.description or ta.permission!=tb.permission
                or not ma or not mb or ma["backend"]=="unknown" or mb["backend"]=="unknown"):
            raise ValueError("Comparable independently completed root tasks with matching inputs and historical model metadata required")
        if sa["mode"]!=sb["mode"]:
            if ta.recipient!=tb.recipient or ma!=mb:
                raise ValueError("Learning comparison requires the same agent and adapter settings")
            return "learning_context"
        if sa["mode"]=="ordinary" and ma["backend"]==mb["backend"]=="ollama" and ma["settings_sha256"]==mb["settings_sha256"] and ma["label"]!=mb["label"]:
            return "model_labels"
        if sa["mode"]=="ordinary" and ta.recipient==tb.recipient and ma==mb:
            return "repeat"
        raise ValueError("No controlled comparison for these task conditions")

    @staticmethod
    def _delta(first,second):
        return None if first is None or second is None else second-first

    def compare(self,token,first_task_id,second_task_id):
        self._human(token)
        _identifier(first_task_id,_ID);_identifier(second_task_id,_ID)
        with self.ledger._db() as db,db:
            db.execute("BEGIN")
            a,sa,_,_=self._sample(db,first_task_id)
            b,sb,_,_=self._sample(db,second_task_id)
            kind=self._pair_kind((a,sa),(b,sb))
            ua,ub=sa["usage"],sb["usage"]
            return {"kind":kind,"first":sa,"second":sb,"exact_result_agreement":a.result==b.result,
                    "score_delta_second_minus_first":{k:sb["scores"][k]-sa["scores"][k] for k in _DIMENSIONS} if sa["scores"] is not None and sb["scores"] is not None else None,
                    "reported_token_delta_second_minus_first":self._delta(ua["reported_tokens"],ub["reported_tokens"]),
                    "adapter_elapsed_delta_ms_second_minus_first":self._delta(ua["adapter_elapsed_ms"],ub["adapter_elapsed_ms"]),
                    "claims_verified":False,"causal_effect_established":False,"routing_changed":False}

    def _groups(self,samples):
        groups=defaultdict(list)
        for _,s in samples:
            m=self._meta(s)
            key=(s["agent"],s["permission"],s["mode"],_canonical(m))
            groups[key].append(s)
        result=[]
        for (agent,permission,mode,meta),rows in sorted(groups.items()):
            scores=[r["scores"] for r in rows if r["scores"] is not None and r["state"]=="completed"]
            usages=[r["usage"] for r in rows if r["usage"] is not None]
            reported=[u["reported_tokens"] for u in usages if u["reported_tokens"] is not None]
            durations=[r["usage"]["adapter_elapsed_ms"] for r in rows if r["state"]=="completed" and r["usage"] is not None and r["usage"]["adapter_elapsed_ms"] is not None]
            wall=[r["task_elapsed_ms"] for r in rows if r["state"]=="completed" and r["task_elapsed_ms"] is not None]
            result.append({"agent":agent,"permission":permission,"mode":mode,"metadata":_parse(meta),
                "completed":sum(r["state"]=="completed" for r in rows),"failed":sum(r["state"]=="failed" for r in rows),
                "reviewed_completed":len(scores),"rubric_mean":{k:round(sum(v[k] for v in scores)/len(scores),3) for k in _DIMENSIONS} if scores else None,
                "reported_tokens_total":sum(reported),"reported_usage_count":len(reported),
                "nonreported_accounted_tokens":sum(u["accounted_tokens"] for u in usages if u["reported_tokens"] is None),
                "nonreported_usage_count":len(usages)-len(reported),"missing_usage_count":len(rows)-len(usages),
                "completed_adapter_median_ms":median(durations) if durations else None,"completed_adapter_samples":len(durations),
                "completed_wall_median_ms":median(wall) if wall else None,"completed_wall_samples":len(wall)})
        return result

    def _candidates(self,samples):
        # Deterministic latest ordinary root task per declared tag/input.
        # Never count repeated runs of the same input as new independent inputs.
        cohorts=defaultdict(lambda:defaultdict(dict))
        for t,s in samples:
            m=self._meta(s)
            if (t.parent_id is not None or s["mode"]!="ordinary" or not m or m["backend"]!="ollama"):
                continue
            cohort=(t.sender,t.permission,m["settings_sha256"])
            cohorts[cohort][m["label"]].setdefault(_sha(t.description),s)
        candidates=[]
        for (sender,permission,settings),models in sorted(cohorts.items()):
            for left,right in combinations(sorted(models),2):
                common=sorted(key for key in models[left].keys()&models[right].keys()
                              if all(models[tag][key]["state"]=="completed" and models[tag][key]["scores"] is not None for tag in (left,right)))
                if len(common)<3:continue
                pairs=[(models[left][key],models[right][key]) for key in common]
                for candidate,other,ix in ((left,right,0),(right,left,1)):
                    wins=[x[ix]["scores"] for x in pairs]
                    losses=[x[1-ix]["scores"] for x in pairs]
                    if all(sum(a.values())>sum(b.values()) and a["correctness"]>=b["correctness"] for a,b in zip(wins,losses)):
                        candidates.append({"permission":permission,"sender":sender,"candidate_label":candidate,"comparison_label":other,
                            "settings_sha256":settings,"matched_distinct_inputs":len(common),
                            "candidate_mean_total":round(sum(sum(x.values()) for x in wins)/len(wins),3),
                            "comparison_mean_total":round(sum(sum(x.values()) for x in losses)/len(losses),3),
                            "review_required":True})
        candidates.sort(key=lambda x:(-x["matched_distinct_inputs"],x["permission"],x["sender"],x["candidate_label"],x["comparison_label"],x["settings_sha256"]))
        return candidates[:20],len(candidates)>20

    def _learning_comparisons(self,samples):
        cohorts=defaultdict(lambda:defaultdict(dict))
        for t,s in samples:
            m=self._meta(s)
            if (t.parent_id is not None or not m or m["backend"]=="unknown"):
                continue
            key=(t.sender,t.recipient,t.permission,_canonical(m))
            cohorts[key][s["mode"]].setdefault(_sha(t.description),s)
        result=[]
        for (sender,agent,permission,meta),modes in sorted(cohorts.items()):
            ordinary=modes.get("ordinary",{})
            assisted=modes.get("reviewed_references",{})
            common=sorted(key for key in ordinary.keys()&assisted.keys()
                          if all(v["state"]=="completed" and v["scores"] is not None for v in (ordinary[key],assisted[key])))
            if not common:continue
            pairs=[(ordinary[key],assisted[key]) for key in common]
            deltas=[sum(b["scores"].values())-sum(a["scores"].values()) for a,b in pairs]
            reported=[b["usage"]["reported_tokens"]-a["usage"]["reported_tokens"] for a,b in pairs
                      if a["usage"]["reported_tokens"] is not None and b["usage"]["reported_tokens"] is not None]
            result.append({"sender":sender,"agent":agent,"permission":permission,"metadata":_parse(meta),
                          "matched_distinct_inputs":len(common),"assisted_higher":sum(d>0 for d in deltas),
                          "equal":sum(d==0 for d in deltas),"assisted_lower":sum(d<0 for d in deltas),
                          "mean_rubric_total_delta":round(sum(deltas)/len(deltas),3),
                          "reported_token_pairs":len(reported),
                          "mean_reported_token_delta":round(sum(reported)/len(reported),3) if reported else None})
        result.sort(key=lambda x:(-x["matched_distinct_inputs"],x["agent"],x["permission"],x["sender"],_canonical(x["metadata"])))
        return result[:20],len(result)>20

    def summary(self,token):
        self._human(token)
        with self.ledger._db() as db,db:
            db.execute("BEGIN")
            # Bound by recent terminal task creation order, not most recent review time.
            rows=db.execute("SELECT id,json_extract(body,'$.permission') FROM tasks WHERE json_extract(body,'$.state') IN ('completed','failed') ORDER BY rowid DESC LIMIT ?",(_MAX_SAMPLE+1,)).fetchall()
            samples=[];excluded=0;invalid=0
            for tid,permission in rows[:_MAX_SAMPLE]:
                try:
                    if isinstance(permission,str) and permission.startswith(_RESERVED):
                        excluded+=1
                        continue
                    task,s,_,_=self._sample(db,tid)
                    samples.append((replace(task,result=None),s))
                except (ValueError,RuntimeError,TypeError,KeyError,AttributeError):
                    invalid+=1
            # Do not suggest a route from a sample with detected inconsistent rows.
            candidates,truncated=([],False) if invalid else self._candidates(samples)
            learning,learning_truncated=self._learning_comparisons(samples)
            return {"terminal_sample":min(len(rows),_MAX_SAMPLE),"sample_truncated":len(rows)>_MAX_SAMPLE,
                    "excluded_or_invalid":excluded+invalid,"excluded_non_model":excluded,"invalid_samples":invalid,"tasks":[s for _,s in samples],"groups":self._groups(samples),
                    "routing_review_candidates":candidates,"candidates_truncated":truncated,
                    "learning_comparisons":learning,"learning_comparisons_truncated":learning_truncated,
                    "minimum_matched_inputs":3,"claims_verified":False,"routing_changed":False,
                    "scope":"bounded observational history; human rubric labels, declared model tags, not a controlled benchmark"}
