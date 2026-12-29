"""AgentOS #2: owner-governed native issue -> existing runner -> independent receipt.

This composes the existing AgentOS issue API, Company OS/NAC authority, actual
Runway/Fabric owner lease, native heartbeat readback and Independent Verifier.
It does not create a queue, scheduler, identity, credential or receipt signer.
Every effect port is supplied by the already authorized owner; absent live
ports deliberately fail closed. Paperclip migration/import is not part of this.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Protocol

from .authorized_issue_bridge import AdmissionDenied, PaperclipAPI, PaperclipError, WorkPacket

_SHA = re.compile(r"^[a-f0-9]{40}$")
_HASH = re.compile(r"^[a-f0-9]{64}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_UUID = re.compile(r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")
_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_PATH = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._/-]{0,299}$")
_SIG = re.compile(r"^[A-Za-z0-9_-]{64,150}$")

class GovernedExecutionDenied(AdmissionDenied):
    """Typed fail-closed error; no credential/body/provider response leakage."""

def need(ok, reason):
    if not ok:
        raise GovernedExecutionDenied(reason)

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode()

def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()

def instant(value):
    try:
        t=datetime.fromisoformat(value.replace("Z","+00:00"))
        need(t.tzinfo is not None,"UTC_TIMESTAMP_REQUIRED")
        return t.astimezone(timezone.utc)
    except (AttributeError,TypeError,ValueError):
        raise GovernedExecutionDenied("INVALID_TIMESTAMP") from None

def native_id(value):
    return isinstance(value,str) and bool(_UUID.fullmatch(value))

def safe_id(value):
    return isinstance(value,str) and bool(_ID.fullmatch(value))

def safe_hash(value):
    return isinstance(value,str) and bool(_HASH.fullmatch(value))

def safe_path(value):
    return isinstance(value,str) and bool(_PATH.fullmatch(value)) and all(x and not x.startswith(".") for x in value.split("/"))

@dataclass(frozen=True)
class GovernedCodingIntent:
    """The existing WorkPacket, native identity and exact private coding scope.
    Company OS owns the original WorkPacket; AgentOS cannot invent its owner.
    """
    packet: WorkPacket
    tenant_id: str
    owner_id: str
    role: str
    repository: str
    source_sha: str
    in_scope_paths: tuple[str, ...]
    max_cost_microusd: int = 0

    def validate(self, now):
        self.packet.validate()
        packet=self.packet
        need(all(native_id(v) for v in (packet.company_id,packet.project_id,packet.assignee_agent_id)),"NATIVE_IDENTITY_UUID_REQUIRED")
        need(safe_id(self.tenant_id) and safe_id(self.owner_id) and safe_id(self.role),"CANONICAL_OWNER_SCOPE_INVALID")
        need(isinstance(self.repository,str) and _REPO.fullmatch(self.repository) and ".." not in self.repository and isinstance(self.source_sha,str) and _SHA.fullmatch(self.source_sha),"PRIVATE_REPOSITORY_SCOPE_INVALID")
        need(isinstance(self.in_scope_paths,tuple) and 1<=len(self.in_scope_paths)<=20 and len(set(self.in_scope_paths))==len(self.in_scope_paths) and all(safe_path(p) for p in self.in_scope_paths),"CODING_PATH_SCOPE_INVALID")
        need(type(self.max_cost_microusd) is int and self.max_cost_microusd==0,"FIRST_NATIVE_CODING_ZERO_BUDGET_REQUIRED")
        need(instant(packet.expires_at)>now,"WORKPACKET_EXPIRED")

    def scope(self):
        p=self.packet
        # Payload identity includes original goal, full request and exact paths.
        return {"company_id":p.company_id,"project_id":p.project_id,"agent_id":p.assignee_agent_id,"role":self.role,
                "tenant_id":self.tenant_id,"owner_id":self.owner_id,"workpacket_id":p.workpacket_id,
                "goal_digest":p.goal_digest,"title":p.title,"description":p.description,"expires_at":p.expires_at,
                "repository":self.repository,"source_sha":self.source_sha,"in_scope_paths":sorted(self.in_scope_paths),
                "max_cost_microusd":self.max_cost_microusd,"permission":"private-local-repository-worktree"}
    @property
    def request_digest(self):
        return digest(self.scope())

@dataclass(frozen=True)
class VerifiedOwnerAdmission:
    """Produced only by the existing canonical owner-verification callback.
    This Python object is not a permit or a signature by itself.
    """
    request_digest: str
    tenant_id: str
    owner_id: str
    company_id: str
    project_id: str
    agent_id: str
    workpacket_id: str
    goal_digest: str
    repository: str
    source_sha: str
    in_scope_paths: tuple[str,...]
    permit_ref: str
    permit_digest: str
    workstream_id: str
    expires_at: str
    budget_microusd: int
    permission: str = "private-local-repository-worktree"

@dataclass(frozen=True)
class NativeRunnerReadback:
    """Source-owned lease/runner projection; AgentOS never issues these IDs."""
    request_digest: str
    workstream_id: str
    issue_id: str
    lease_id: str
    run_id: str
    agentos_run_id: str | None
    state: str
    lease_until: str
    artifact: dict | None = None
    actual_cost_microusd: int | None = None

class ExistingOwnerPorts(Protocol):
    def verified_admission(self,intent:GovernedCodingIntent)->VerifiedOwnerAdmission|None:
        """Independently resolve existing signed Company OS/NAC permit, not user payload."""
    def native_owner_session_readback(self,admission:VerifiedOwnerAdmission)->dict|None:
        """Existing authenticated native owner session/broker readback; no token transfer."""
    def bind_issue_once(self,admission:VerifiedOwnerAdmission,create:Callable[[],str])->str:
        """Existing durable owner WorkPacket claim/binding; atomic, recover same issue; no blind POST retry."""
    def runner_read_or_claim_once(self,admission:VerifiedOwnerAdmission,issue_id:str,idempotency_key:str)->NativeRunnerReadback:
        """Existing owner Fabric/Runway exact lease and run readback. No generic shell or AETHER grant borrowing."""
    def read_independent_receipt(self,admission:VerifiedOwnerAdmission,runner:NativeRunnerReadback)->dict|None:
        """Return existing independent verifier envelope {payload,signature} from source owner."""
    def verify_independent_signature(self,payload:bytes,signature:str)->bool:
        """Use existing independently trusted verifier public key; no runner-supplied key."""
    def attach_issue_receipt_once(self,admission:VerifiedOwnerAdmission,issue_id:str,receipt_digest:str,receipt:dict)->dict:
        """Native source-owned durable receipt linkage. Exact replay, no unreviewed comment wake."""
    def company_floor_readback(self,admission:VerifiedOwnerAdmission,issue_receipt:dict,receipt:dict)->dict|None:
        """Read actual existing Company Floor/Founder ACK; never self-report DONE."""

class NativeAgentOSAPI(PaperclipAPI):
    """Exact current full-source native routes, using the existing HTTPS issue client."""
    def verify_native_identity(self,intent):
        p=intent.packet
        project=self._request("GET","projects/"+p.project_id)
        agent=self._request("GET","agents/"+p.assignee_agent_id)
        need(project.get("id")==p.project_id and project.get("companyId")==p.company_id,"NATIVE_PROJECT_COMPANY_MISMATCH")
        need(agent.get("id")==p.assignee_agent_id and agent.get("companyId")==p.company_id and agent.get("role")==intent.role and agent.get("status") in {"active","idle","running"},"NATIVE_AGENT_ROLE_OR_COMPANY_MISMATCH")
        budget=agent.get("budgetMonthlyCents"); spent=agent.get("spentMonthlyCents")
        need(type(budget) is int and type(spent) is int and 0<=spent<=budget and (budget-spent)*10000>=intent.max_cost_microusd,"NATIVE_AGENT_BUDGET_UNKNOWN_OR_INSUFFICIENT")

    def verify_linked_issue(self,intent,issue_id):
        need(native_id(issue_id),"NATIVE_ISSUE_UUID_REQUIRED")
        p=intent.packet; r=self.get_issue(issue_id)
        expected_description=(p.description.rstrip()+"\n\nNoetfield authority reference (not a permit):\n"
            f"WorkPacket: {p.workpacket_id}\nGoal digest: sha256:{p.goal_digest}\n"
            "Worker MUST independently recheck the signed Governor/NAC permit before any consequential effect.")
        need(r.get("id")==issue_id and r.get("companyId")==p.company_id and r.get("projectId")==p.project_id and
             r.get("assigneeAgentId")==p.assignee_agent_id and r.get("title")==p.title and r.get("description")==expected_description,
             "NATIVE_ISSUE_WORKPACKET_OR_ASSIGNMENT_DRIFT")
        return issue_id

    def create_governed_issue(self,intent):
        # Same existing native company-scoped create idempotency key and
        # external admission callback. Exact readback rejects payload drift.
        r=self.create_authorized_issue(intent.packet)
        return self.verify_linked_issue(intent,r["issue_id"])

    def read_native_run(self,intent,issue_id,runner,now):
        run_id=runner.agentos_run_id
        if run_id is None:return None
        need(native_id(run_id),"NATIVE_HEARTBEAT_RUN_UUID_REQUIRED")
        r=self._request("GET","heartbeat-runs/"+run_id); p=intent.packet
        need(r.get("id")==run_id and r.get("companyId")==p.company_id and r.get("agentId")==p.assignee_agent_id and
             r.get("scopeKind")=="issue" and r.get("issueId")==issue_id and r.get("externalRunId")==runner.run_id,
             "NATIVE_HEARTBEAT_LEASE_OR_ISSUE_MISMATCH")
        state=r.get("status")
        need(state in {"queued","scheduled_retry","running","succeeded","interrupted","failed","cancelled","timed_out"},"NATIVE_HEARTBEAT_STATE_INVALID")
        if state=="running":
            started=instant(r.get("startedAt")); heartbeat=instant(r.get("lastOutputAt") or r.get("startedAt"))
            need(started<=heartbeat<=now and (now-heartbeat).total_seconds()<=300,"NATIVE_HEARTBEAT_STALE")
        if state=="succeeded":
            started=instant(r.get("startedAt"));finished=instant(r.get("finishedAt"))
            need(started<=finished<=now and type(r.get("exitCode")) is int and r["exitCode"]==0 and safe_hash(r.get("logSha256")),"NATIVE_RUN_SUCCESS_EVIDENCE_INVALID")
        return {"run_id":run_id,"state":state,"log_sha256":r.get("logSha256")}

def verify_admission(intent,admission,now):
    need(isinstance(admission,VerifiedOwnerAdmission),"CANONICAL_OWNER_AUTHORITY_UNCOMMISSIONED")
    p=intent.packet
    need(admission.request_digest==intent.request_digest and admission.tenant_id==intent.tenant_id and admission.owner_id==intent.owner_id and
         admission.company_id==p.company_id and admission.project_id==p.project_id and admission.agent_id==p.assignee_agent_id and
         admission.workpacket_id==p.workpacket_id and admission.goal_digest==p.goal_digest and admission.repository==intent.repository and
         admission.source_sha==intent.source_sha and isinstance(admission.in_scope_paths,tuple) and all(safe_path(x) for x in admission.in_scope_paths) and tuple(sorted(admission.in_scope_paths))==tuple(sorted(intent.in_scope_paths)) and
         type(admission.budget_microusd) is int and admission.budget_microusd==intent.max_cost_microusd and
         admission.permission=="private-local-repository-worktree" and safe_hash(admission.permit_digest) and safe_id(admission.permit_ref) and
         isinstance(admission.workstream_id,str) and re.fullmatch(r"[a-f0-9]{32}",admission.workstream_id),
         "CANONICAL_OWNER_ADMISSION_SCOPE_MISMATCH")
    need(now<instant(admission.expires_at)<=instant(p.expires_at),"CANONICAL_OWNER_PERMIT_EXPIRED_OR_DRIFT")

def verify_runner(intent,admission,issue_id,runner,now):
    need(isinstance(runner,NativeRunnerReadback) and runner.request_digest==intent.request_digest and runner.workstream_id==admission.workstream_id and
         runner.issue_id==issue_id and safe_id(runner.lease_id) and safe_id(runner.run_id),"EXISTING_RUNNER_LEASE_SCOPE_MISMATCH")
    need(runner.state in {"LEASED","PLANNED","RUNNING","READBACK_REPORTED","TECHNICALLY_VERIFIED","FAILED","CANCELLED"},"OWNER_RUNNER_STATE_INVALID")
    if runner.state in {"LEASED","PLANNED","RUNNING"}:need(instant(runner.lease_until)>now,"OWNER_RUNNER_LEASE_EXPIRED")
    if runner.actual_cost_microusd is not None:
        need(type(runner.actual_cost_microusd) is int and 0<=runner.actual_cost_microusd<=admission.budget_microusd,"OWNER_RUNNER_COST_EXCEEDS_PERMIT")
    if runner.state in {"READBACK_REPORTED","TECHNICALLY_VERIFIED"}:
        a=runner.artifact
        need(type(runner.actual_cost_microusd) is int and isinstance(a,dict) and set(a)=={"repo","source_sha","head_sha","module_path","module_sha256","test_path","test_sha256"},"OWNER_RUNNER_ARTIFACT_OR_COST_MISSING")
        need(a["repo"]==intent.repository and a["source_sha"]==intent.source_sha and isinstance(a["head_sha"],str) and _SHA.fullmatch(a["head_sha"]) and
             a["head_sha"]!=a["source_sha"] and safe_path(a["module_path"]) and safe_path(a["test_path"]) and a["module_path"]!=a["test_path"] and
             {a["module_path"],a["test_path"]}<=set(intent.in_scope_paths) and safe_hash(a["module_sha256"]) and safe_hash(a["test_sha256"]),"OWNER_RUNNER_ARTIFACT_SCOPE_MISMATCH")

def verify_receipt(intent,admission,runner,receipt,ports):
    need(isinstance(receipt,dict) and set(receipt)=={"payload","signature"} and isinstance(receipt["payload"],dict) and isinstance(receipt["signature"],str) and _SIG.fullmatch(receipt["signature"]),"INDEPENDENT_RECEIPT_MISSING_OR_INVALID")
    data=receipt["payload"]; artifact=runner.artifact
    # Existing Fabric independent verifier wire contract. No AgentOS self-grade.
    need(data.get("schema")=="sina.company-delivery.verification.v1" and data.get("outcome")=="TECHNICALLY_VERIFIED" and
         data.get("workstream_id")==admission.workstream_id and data.get("run_id")==runner.run_id and
         all(data.get(k)==v for k,v in artifact.items()),"INDEPENDENT_RECEIPT_ARTIFACT_SCOPE_MISMATCH")
    need(ports.verify_independent_signature(canonical(data),receipt["signature"]) is True,"INDEPENDENT_RECEIPT_SIGNATURE_DENIED")
    return digest(receipt)

def advance_governed_workpacket(intent:GovernedCodingIntent,native:NativeAgentOSAPI,ports:ExistingOwnerPorts|None,*,clock:Callable[[],datetime]=lambda:datetime.now(timezone.utc)):
    """One event-driven advancement, no timer/poll/second scheduler. Existing
    owner ports perform atomic issue binding and runner claim; never retry an
    unknown side effect here. Restart reads these same canonical durable IDs.
    """
    now=clock();need(ports is not None,"CANONICAL_OWNER_AUTHORITY_UNCOMMISSIONED")
    intent.validate(now)
    grant=ports.verified_admission(intent);verify_admission(intent,grant,now)
    owner=ports.native_owner_session_readback(grant)
    need(isinstance(owner,dict) and owner.get("authenticated") is True and owner.get("owner_id")==grant.owner_id and owner.get("tenant_id")==grant.tenant_id and owner.get("company_id")==grant.company_id,"NATIVE_OWNER_SESSION_UNVERIFIED")
    native.verify_native_identity(intent)
    issue_id=ports.bind_issue_once(grant,lambda:native.create_governed_issue(intent))
    native.verify_linked_issue(intent,issue_id)
    # Owner admission is rechecked before the existing runner lease/effect.
    now=clock();current=ports.verified_admission(intent);verify_admission(intent,current,now)
    need(current==grant,"CANONICAL_OWNER_ADMISSION_CHANGED")
    idem=digest({"scope":"agentos-existing-governed-runner-v1","request_digest":intent.request_digest,"workstream_id":grant.workstream_id,"issue_id":issue_id})
    runner=ports.runner_read_or_claim_once(grant,issue_id,idem);now=clock();verify_runner(intent,grant,issue_id,runner,now)
    native_run=native.read_native_run(intent,issue_id,runner,now)
    result={"schema":"noetfield.agentos.governed-workpacket.v1","request_digest":intent.request_digest,"workpacket_id":grant.workpacket_id,
            "issue_id":issue_id,"workstream_id":grant.workstream_id,"lease_id":runner.lease_id,"runner_run_id":runner.run_id,
            "native_run_id":runner.agentos_run_id,"native_heartbeat_verified":bool(native_run and native_run["state"] in {"running","succeeded"}),
            "actual_cost_microusd":runner.actual_cost_microusd,"cost_source":"EXISTING_OWNER_RUNNER_READBACK","execution_verified":False,"outcome_verified":False,
            "state":"WAITING_NATIVE_RUNNER_RECEIPT"}
    if runner.state in {"FAILED","CANCELLED"}:
        result["state"]="OWNER_RUNNER_FAILED_OR_CANCELLED";return result
    if runner.state not in {"READBACK_REPORTED","TECHNICALLY_VERIFIED"}:return result
    need(native_run and native_run["state"]=="succeeded","NATIVE_HEARTBEAT_SUCCESS_UNVERIFIED")
    receipt=ports.read_independent_receipt(grant,runner)
    if receipt is None:
        result["state"]="WAITING_INDEPENDENT_VERIFIER";return result
    rd=verify_receipt(intent,grant,runner,receipt,ports)
    # Attach only after independent cryptographic proof. Existing owner
    # linkage must be replay-safe and must not wake a second issue.
    linked=ports.attach_issue_receipt_once(grant,issue_id,rd,receipt)
    need(isinstance(linked,dict) and linked.get("issue_id")==issue_id and linked.get("workstream_id")==grant.workstream_id and
         linked.get("receipt_digest")==rd and safe_id(linked.get("native_receipt_id")),"NATIVE_RECEIPT_LINK_UNVERIFIED")
    result.update(state="TECHNICALLY_VERIFIED_NATIVE_RECEIPT_LINKED",execution_verified=True,receipt_digest=rd,native_receipt_id=linked["native_receipt_id"])
    floor=ports.company_floor_readback(grant,linked,receipt)
    if floor is None:return result
    expected="github:"+intent.repository+"/commit/"+runner.artifact["head_sha"]
    signed_ack=receipt["payload"].get("founder_handoff")
    need(isinstance(floor,dict) and floor.get("state")=="CANONICAL_FOUNDER_WORKSTREAM_DONE" and floor.get("workstream_id")==grant.workstream_id and
         floor.get("native_receipt_id")==linked["native_receipt_id"] and floor.get("receipt_ref")==expected and floor.get("receipt_digest")==rd and
         isinstance(signed_ack,dict) and signed_ack.get("state")=="CANONICAL_FOUNDER_WORKSTREAM_DONE" and signed_ack.get("receipt_ref")==expected,
         "CANONICAL_FOUNDER_ACK_UNVERIFIED")
    result.update(state="VERIFIED_EXECUTION_RECONCILED",outcome_verified=True,founder_receipt_ref=expected)
    return result
