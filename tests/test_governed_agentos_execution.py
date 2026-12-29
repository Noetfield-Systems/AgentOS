"""Actual local changed-code/independent-signature fixture for AgentOS #2.
All SQLite, identities, Git and Ed25519 keys are test-only disposable resources.
No hosted AgentOS, Railway, Cloudflare, provider, real owner or external call.
"""
import base64, hashlib, io, json, sqlite3, subprocess, sys, tempfile, unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

from integrations.paperclip.authorized_issue_bridge import WorkPacket, AdmissionDenied
from integrations.paperclip.governed_agentos_execution import (
    GovernedCodingIntent, VerifiedOwnerAdmission, NativeRunnerReadback,
    NativeAgentOSAPI, GovernedExecutionDenied, advance_governed_workpacket, canonical, digest,
)

COMPANY="11111111-1111-4111-8111-111111111111"
PROJECT="22222222-2222-4222-8222-222222222222"
AGENT="33333333-3333-4333-8333-333333333333"
ISSUE="44444444-4444-4444-8444-444444444444"
NATIVE_RUN="55555555-5555-4555-8555-555555555555"
WORKSTREAM="a"*32
REPO="Noetfield-Systems/AgentOS"
PATHS=("src/feature.py","tests/test_feature.py")
def now():return datetime.now(timezone.utc)
def iso():return now().isoformat()
def sha_bytes(b):return hashlib.sha256(b).hexdigest()

class Response:
    def __init__(self,value):self.data=io.BytesIO(json.dumps(value).encode())
    def __enter__(self):return self
    def __exit__(self,*args):self.data.close()
    def read(self,size):return self.data.read(size)

class ExistingOwnerFixture:
    """Existing owner port test double; state lives in fixture SQLite, not product adapter.
    Runner actually edits, commits and tests code; verifier independently checks Git bytes
    from a fresh worktree and signs canonical existing Fabric receipt with its own key.
    """
    def __init__(self,root):
        self.root=Path(root);self.db_path=self.root/"existing-owner-fixture.db";self.repo=self.root/"repo"
        self.repo.mkdir(exist_ok=True)
        self.private=self.root/"verifier-test-private.pem";self.public=self.root/"verifier-test-public.pem"
        self.owner_valid=True;self.wrong_admission=False;self.wrong_native_company=False
        self.forged_receipt=False;self.wrong_heartbeat=False;self.overbudget=False;self.native_session_valid=True
        self.crash_after_issue=False
        with self.db() as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS native_issues (idem TEXT PRIMARY KEY, body TEXT NOT NULL, issue_id TEXT NOT NULL UNIQUE);
            CREATE TABLE IF NOT EXISTS owner_issue (digest TEXT PRIMARY KEY, issue_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runner (idem TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS native_receipts (digest TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS verifier (slot INTEGER PRIMARY KEY, envelope TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS floor_ack (slot INTEGER PRIMARY KEY, value TEXT NOT NULL);""")
        if not (self.repo/".git").exists():
            self.git("init","-q");self.git("config","user.name","Local Fixture");self.git("config","user.email","fixture@example.test")
            (self.repo/"src").mkdir();(self.repo/"tests").mkdir()
            (self.repo/PATHS[0]).write_text("def answer():\n    return 1\n")
            (self.repo/PATHS[1]).write_text("import unittest\nfrom src.feature import answer\nclass Tests(unittest.TestCase):\n    def test_answer(self):\n        self.assertEqual(answer(),1)\n")
            self.git("add",".");self.git("commit","-qm","baseline")
        if not self.private.exists():
            self.cmd(["openssl","genpkey","-algorithm","ED25519","-out",str(self.private)],self.root)
            self.cmd(["openssl","pkey","-in",str(self.private),"-pubout","-out",str(self.public)],self.root)
    def db(self):return sqlite3.connect(self.db_path)
    @staticmethod
    def cmd(argv,cwd):
        r=subprocess.run(argv,cwd=cwd,capture_output=True,check=True,timeout=30)
        return r.stdout
    def git(self,*args,cwd=None):return self.cmd(["git",*args],cwd or self.repo).decode().strip()
    def count(self,table):
        assert table in {"native_issues","owner_issue","runner","native_receipts","verifier"}
        with self.db() as db:return db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]
    def native(self):
        return NativeAgentOSAPI("https://native-agentos.example.test","fixture-owner-token-"+("x"*30),
                               admit=lambda x:self.owner_valid,transport=self.transport)
    def transport(self,request,timeout):
        assert request.full_url.startswith("https://native-agentos.example.test/api/")
        assert request.get_header("Authorization")=="Bearer fixture-owner-token-"+("x"*30)
        assert timeout==8.0
        path=request.full_url.split("/api/")[1]
        if request.get_method()=="GET":
            if path=="projects/"+PROJECT:return Response({"id":PROJECT,"companyId":COMPANY})
            if path=="agents/"+AGENT:return Response({"id":AGENT,"companyId":COMPANY if not self.wrong_native_company else "foreign-company","role":"engineer","status":"active","budgetMonthlyCents":100,"spentMonthlyCents":0})
            if path=="issues/"+ISSUE:
                with self.db() as db:row=db.execute("SELECT body FROM native_issues WHERE issue_id=?",(ISSUE,)).fetchone()
                assert row
                body=json.loads(row[0]);return Response({"id":ISSUE,"companyId":COMPANY,"projectId":body["projectId"],"assigneeAgentId":body["assigneeAgentId"],"title":body["title"],"description":body["description"]})
            if path=="heartbeat-runs/"+NATIVE_RUN:
                r=self.current_runner();finished=r["state"]=="READBACK_REPORTED"
                return Response({"id":NATIVE_RUN,"companyId":COMPANY,"agentId":AGENT,"scopeKind":"issue",
                  "issueId":ISSUE if not self.wrong_heartbeat else "wrong-issue","externalRunId":r["run_id"],
                  "status":"succeeded" if finished else "running","startedAt":r["started_at"],"lastOutputAt":r["started_at"],
                  "finishedAt":r.get("finished_at"),"exitCode":0 if finished else None,"logSha256":r.get("log_sha256")})
        assert request.get_method()=="POST" and path=="companies/"+COMPANY+"/issues"
        body=json.loads(request.data);idem=body["idempotencyKey"]
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO native_issues VALUES (?,?,?)",(idem,json.dumps(body),ISSUE))
        if self.crash_after_issue:raise RuntimeError("fixture crash after native issue persisted")
        return Response({"id":ISSUE})
    def intent(self):
        base=self.git("rev-list","--max-parents=0","HEAD")
        return GovernedCodingIntent(WorkPacket(company_id=COMPANY,project_id=PROJECT,workpacket_id="actual-wp-local-fixture",
             title="Deliver verified private code",description="Change answer to 2 and verify independently",goal_digest="b"*64,
             expires_at=(now()+timedelta(minutes=30)).isoformat(),assignee_agent_id=AGENT),
             tenant_id="tenant-owner-fixture",owner_id="real-owner-fixture",role="engineer",
             repository=REPO,source_sha=base,in_scope_paths=PATHS,max_cost_microusd=0)
    def verified_admission(self,intent):
        if not self.owner_valid:return None
        p=intent.packet
        return VerifiedOwnerAdmission(intent.request_digest, intent.tenant_id if not self.wrong_admission else "foreign-tenant",
           intent.owner_id,p.company_id,p.project_id,p.assignee_agent_id,p.workpacket_id,p.goal_digest,
           intent.repository,intent.source_sha,intent.in_scope_paths,"permit-fixture","c"*64,WORKSTREAM,p.expires_at,0)
    def native_owner_session_readback(self,a):
        return {"authenticated":self.owner_valid and self.native_session_valid,"owner_id":a.owner_id,"tenant_id":a.tenant_id,"company_id":a.company_id}
    def bind_issue_once(self,a,create):
        with self.db() as db:
            row=db.execute("SELECT issue_id FROM owner_issue WHERE digest=?",(a.request_digest,)).fetchone()
            if row:return row[0]
            # Existing native issue atomic idempotency and canonical owner
            # reconciliation, including crash after native issue create.
            key=sha_bytes("\x1f".join(("noetfield-workpacket-v1",a.company_id,a.project_id,a.workpacket_id)).encode())
            native=db.execute("SELECT issue_id FROM native_issues WHERE idem=?",(key,)).fetchone()
        issue=native[0] if native else create()
        with self.db() as db:db.execute("INSERT OR IGNORE INTO owner_issue VALUES (?,?)",(a.request_digest,issue))
        return issue
    def current_runner(self):
        with self.db() as db:r=db.execute("SELECT value FROM runner").fetchone()
        return json.loads(r[0]) if r else None
    def runner_read_or_claim_once(self,a,issue_id,idempotency_key):
        with self.db() as db:
            r=db.execute("SELECT value FROM runner WHERE idem=?",(idempotency_key,)).fetchone()
            if r:data=json.loads(r[0])
            else:
                data=dict(request_digest=a.request_digest,workstream_id=a.workstream_id,issue_id=issue_id,lease_id="existing-owner-lease-1",run_id="1001",agentos_run_id=NATIVE_RUN,state="RUNNING",lease_until=(now()+timedelta(minutes=10)).isoformat(),artifact=None,actual_cost_microusd=None,started_at=iso())
                db.execute("INSERT INTO runner VALUES (?,?)",(idempotency_key,json.dumps(data)))
        fields={k:data[k] for k in NativeRunnerReadback.__dataclass_fields__}
        if self.overbudget:fields["actual_cost_microusd"]=1
        return NativeRunnerReadback(**fields)
    def finish_local_runner(self,intent):
        r=self.current_runner();assert r["state"]=="RUNNING"
        (self.repo/PATHS[0]).write_text("def answer():\n    return 2\n")
        (self.repo/PATHS[1]).write_text("import unittest\nfrom src.feature import answer\nclass Tests(unittest.TestCase):\n    def test_answer(self):\n        self.assertEqual(answer(),2)\n")
        self.git("add",*PATHS);self.git("commit","-qm","actual changed-code outcome")
        h=self.git("rev-parse","HEAD")
        run=subprocess.run([sys.executable,"-m","unittest","discover","-s","tests"],cwd=self.repo,capture_output=True,check=True,timeout=30)
        r.update(state="READBACK_REPORTED",actual_cost_microusd=0,finished_at=iso(),log_sha256=sha_bytes(run.stdout+run.stderr),
                 artifact={"repo":REPO,"source_sha":intent.source_sha,"head_sha":h,"module_path":PATHS[0],"module_sha256":sha_bytes((self.repo/PATHS[0]).read_bytes()),
                           "test_path":PATHS[1],"test_sha256":sha_bytes((self.repo/PATHS[1]).read_bytes())})
        with self.db() as db:db.execute("UPDATE runner SET value=?",(json.dumps(r),))
    def independent_verify(self):
        r=self.current_runner(); a=r["artifact"]; checkout=self.root/"independent-verifier-worktree"
        self.git("worktree","add","--detach",str(checkout),a["head_sha"])
        try:
            # Verifier is a separate real checkout/process. It does not accept
            # runner booleans as verification or sign before test success.
            assert self.git("rev-parse","HEAD",cwd=checkout)==a["head_sha"]
            assert set(self.git("diff","--name-only",a["source_sha"],a["head_sha"],cwd=checkout).splitlines())==set(PATHS)
            subprocess.run([sys.executable,"-m","unittest","discover","-s","tests"],cwd=checkout,capture_output=True,check=True,timeout=30)
            assert sha_bytes((checkout/a["module_path"]).read_bytes())==a["module_sha256"]
            assert sha_bytes((checkout/a["test_path"]).read_bytes())==a["test_sha256"]
        finally:self.git("worktree","remove","--force",str(checkout))
        payload={"schema":"sina.company-delivery.verification.v1","outcome":"TECHNICALLY_VERIFIED","workstream_id":WORKSTREAM,"run_id":r["run_id"],**a}
        with self.db() as db:ack=db.execute("SELECT value FROM floor_ack WHERE slot=1").fetchone()
        if ack:payload["founder_handoff"]=json.loads(ack[0])
        data=self.root/"verifier-data";sig=self.root/"verifier-sig";data.write_bytes(canonical(payload))
        self.cmd(["openssl","pkeyutl","-sign","-rawin","-inkey",str(self.private),"-in",str(data),"-out",str(sig)],self.root)
        envelope={"payload":payload,"signature":base64.urlsafe_b64encode(sig.read_bytes()).decode().rstrip("=")}
        with self.db() as db:db.execute("INSERT OR REPLACE INTO verifier VALUES (1,?)",(json.dumps(envelope),))
    def read_independent_receipt(self,a,r):
        with self.db() as db:row=db.execute("SELECT envelope FROM verifier WHERE slot=1").fetchone()
        if not row:return None
        value=json.loads(row[0])
        if self.forged_receipt:value["signature"]="A"*86
        return value
    def verify_independent_signature(self,payload,signature):
        data=self.root/"verify-bytes";sig=self.root/"verify-signature";data.write_bytes(payload)
        sig.write_bytes(base64.urlsafe_b64decode(signature+"="*((4-len(signature)%4)%4)))
        r=subprocess.run(["openssl","pkeyutl","-verify","-rawin","-pubin","-inkey",str(self.public),"-in",str(data),"-sigfile",str(sig)],cwd=self.root,capture_output=True,timeout=30)
        return r.returncode==0
    def attach_issue_receipt_once(self,a,issue,rd,receipt):
        v={"issue_id":issue,"workstream_id":a.workstream_id,"receipt_digest":rd,"native_receipt_id":"existing-native-receipt-1"}
        with self.db() as db:db.execute("INSERT OR IGNORE INTO native_receipts VALUES (?,?)",(rd,json.dumps(v)))
        return v
    def confirm_existing_floor_ack(self):
        # Separate owner fixture records canonical ACK only after technical
        # independent receipt and native issue linkage actually exist.
        with self.db() as db:
            envelope=json.loads(db.execute("SELECT envelope FROM verifier WHERE slot=1").fetchone()[0]);rd=digest(envelope)
            assert self.verify_independent_signature(canonical(envelope["payload"]),envelope["signature"])
            assert db.execute("SELECT value FROM native_receipts WHERE digest=?",(rd,)).fetchone()
            ack={"state":"CANONICAL_FOUNDER_WORKSTREAM_DONE","receipt_ref":"github:"+REPO+"/commit/"+envelope["payload"]["head_sha"]}
            db.execute("INSERT OR REPLACE INTO floor_ack VALUES (1,?)",(json.dumps(ack),))
    def company_floor_readback(self,a,linked,receipt):
        with self.db() as db:row=db.execute("SELECT value FROM floor_ack WHERE slot=1").fetchone()
        if not row or not receipt["payload"].get("founder_handoff"):return None
        ack=json.loads(row[0]);return {**ack,"workstream_id":a.workstream_id,"receipt_digest":linked["receipt_digest"],"native_receipt_id":linked["native_receipt_id"]}

class GovernedAgentOSTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.owner=ExistingOwnerFixture(self.tmp.name);self.intent=self.owner.intent()
    def tearDown(self):self.tmp.cleanup()
    def advance(self,owner=None):
        owner=owner or self.owner
        return advance_governed_workpacket(self.intent,owner.native(),owner)
    def test_actual_local_git_change_independent_verification_and_restart_no_duplicate(self):
        r=self.advance();self.assertEqual(r["state"],"WAITING_NATIVE_RUNNER_RECEIPT");self.assertTrue(r["native_heartbeat_verified"]);self.assertFalse(r["execution_verified"])
        self.assertEqual(self.owner.count("native_issues"),1);self.assertEqual(self.owner.count("runner"),1)
        # New adapter instance and re-open existing canonical owner fixture; same lease.
        reopened=ExistingOwnerFixture(self.tmp.name);again=self.advance(reopened)
        self.assertEqual(again["lease_id"],r["lease_id"]);self.assertEqual(reopened.count("runner"),1)
        reopened.finish_local_runner(self.intent)
        pending=self.advance(reopened);self.assertEqual(pending["state"],"WAITING_INDEPENDENT_VERIFIER");self.assertFalse(pending["execution_verified"])
        reopened.independent_verify()
        linked=self.advance(reopened);self.assertEqual(linked["state"],"TECHNICALLY_VERIFIED_NATIVE_RECEIPT_LINKED");self.assertTrue(linked["execution_verified"]);self.assertFalse(linked["outcome_verified"])
        reopened.confirm_existing_floor_ack();reopened.independent_verify()
        done=self.advance(reopened);self.assertEqual(done["state"],"VERIFIED_EXECUTION_RECONCILED");self.assertTrue(done["outcome_verified"]);self.assertEqual(done["actual_cost_microusd"],0)
        duplicate=self.advance(reopened);self.assertEqual(duplicate,done)
        self.assertEqual(reopened.count("native_issues"),1);self.assertEqual(reopened.count("runner"),1);self.assertEqual(reopened.count("native_receipts"),2) # distinct technical and final signed evidence; exact final replay is not duplicated
    def test_owner_session_admission_wrong_company_no_issue_or_runner(self):
        with self.assertRaisesRegex(GovernedExecutionDenied,"UNCOMMISSIONED"):
            advance_governed_workpacket(self.intent,self.owner.native(),None)
        self.owner.wrong_admission=True
        with self.assertRaisesRegex(GovernedExecutionDenied,"ADMISSION_SCOPE_MISMATCH"):self.advance()
        self.owner.wrong_admission=False;self.owner.native_session_valid=False
        with self.assertRaisesRegex(GovernedExecutionDenied,"NATIVE_OWNER_SESSION_UNVERIFIED"):self.advance()
        self.owner.native_session_valid=True;self.owner.wrong_native_company=True
        with self.assertRaisesRegex(GovernedExecutionDenied,"NATIVE_AGENT_ROLE_OR_COMPANY_MISMATCH"):self.advance()
        self.assertEqual(self.owner.count("native_issues"),0);self.assertEqual(self.owner.count("runner"),0)
    def test_native_issue_crash_reconcile_same_issue_before_runner(self):
        self.owner.crash_after_issue=True
        with self.assertRaisesRegex(RuntimeError,"fixture crash"):self.advance()
        self.assertEqual(self.owner.count("native_issues"),1);self.assertEqual(self.owner.count("runner"),0)
        reopened=ExistingOwnerFixture(self.tmp.name)
        result=self.advance(reopened);self.assertEqual(result["issue_id"],ISSUE);self.assertEqual(reopened.count("native_issues"),1);self.assertEqual(reopened.count("runner"),1)
    def test_wrong_heartbeat_budget_and_forged_independent_signature_never_close(self):
        self.advance();self.owner.wrong_heartbeat=True
        with self.assertRaisesRegex(GovernedExecutionDenied,"NATIVE_HEARTBEAT_LEASE_OR_ISSUE_MISMATCH"):self.advance()
        self.owner.wrong_heartbeat=False;self.owner.overbudget=True
        with self.assertRaisesRegex(GovernedExecutionDenied,"OWNER_RUNNER_COST_EXCEEDS_PERMIT"):self.advance()
        self.owner.overbudget=False;self.owner.finish_local_runner(self.intent);self.owner.independent_verify();self.owner.forged_receipt=True
        with self.assertRaisesRegex(GovernedExecutionDenied,"INDEPENDENT_RECEIPT_SIGNATURE_DENIED"):self.advance()
        self.assertEqual(self.owner.count("native_receipts"),0)
    def test_expired_scope_and_changed_request_do_not_spawn_new_native_issue(self):
        expired=replace(self.intent,packet=replace(self.intent.packet,expires_at=(now()-timedelta(seconds=1)).isoformat()))
        with self.assertRaises(AdmissionDenied):advance_governed_workpacket(expired,self.owner.native(),self.owner)
        self.advance()
        changed=replace(self.intent,packet=replace(self.intent.packet,title="Changed objective same WorkPacket ID"))
        with self.assertRaisesRegex(GovernedExecutionDenied,"NATIVE_ISSUE_WORKPACKET_OR_ASSIGNMENT_DRIFT"):
            advance_governed_workpacket(changed,self.owner.native(),self.owner)
        self.assertEqual(self.owner.count("native_issues"),1);self.assertEqual(self.owner.count("runner"),1)

if __name__=="__main__":unittest.main()
