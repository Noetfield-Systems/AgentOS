# AgentOS migration / cutover checklist — registered 2026-12-28

AgentOS is Noetfield's complete fork, developed under its own name
(upstream provenance is recorded in the source attestation, one clause).
The live canary stays exactly as it is until every gate below passes.
The incomplete destination repository must never replace the canary.

## Verified state at registration
- Destination `Noetfield-Systems/AgentOS`: exists, default branch `main`,
  **public** (`private: false`, verified 2026-12-28), 2 open owner issues
  (#1 import/cutover, #2 commissioning loop). It does not yet contain the
  complete AgentOS source.
- Source: `sina_founder_os` branch `noetfield-agentos/full-history-premium-v1`
  (complete source, canary preserved). No source has been transferred.
- Cutover: not done. Canary: unchanged.

## Gate 0 — destination privacy (BLOCKING, founder-only)
- [ ] Make `Noetfield-Systems/AgentOS` **private** before any private
      source transfer. Exact one step for the founder (org admin):
      GitHub → `Noetfield-Systems/AgentOS` → Settings → General →
      Danger Zone → Change visibility → Make private → confirm.
      Agent tooling has no repository-visibility operation, so agents
      cannot apply this; everything below waits on it.
- [ ] Agent readback after the change: repository search/API shows
      `private: true`. Only then may transfer start.

## Gate 1 — transfer (agent-solvable after Gate 0)
- [ ] Authenticated clone of the source branch only; record tip SHA and
      reachable commit count.
- [ ] Push to destination `import/full-history-premium-v1` (new branch,
      never force-push `main`, never publish DB/secrets/volumes).
- [ ] Verify destination tip SHA + commit count match source; full tree
      present (server, UI, CLI, packages, LICENSE, source attestation).
- [ ] Integrate destination bootstrap docs/bridge/tests into the import
      branch without losing either history.

## Gate 2 — build/test proof (agent-solvable)
- [ ] `pnpm install --frozen-lockfile`, server + UI build green.
- [ ] Auth/tenant/agent tests + bridge tests green; counts recorded.
- [ ] CI green on the import branch for the complete app, not only bridge.

## Gate 3 — canary cutover (founder gate at switch moment)
- [ ] Snapshot/backup existing canary DB + volume; pinned rollback ready.
- [ ] Switch the **existing** canary service source to AgentOS (same
      service, DB, volume, hostname; no duplicate service/database).
- [ ] Live readback: health, login, real company/issue, data retention.
- [ ] Commissioning loop (#2) proven with a real authorized WorkPacket,
      runner heartbeat, artifact and independent verifier receipt, or
      explicitly marked not commissioned.

## Hard rules
- No private source into a public destination, ever.
- No canary replacement by an incomplete repository.
- No force-push, delete, spend or external send in this migration.
