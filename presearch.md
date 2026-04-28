# Presearch — agent_forge (Clinical Co-Pilot)

_Date: 2026-04-27_
_Stage: production-bound (Gauntlet AI Austin admission gate)_
_Source brief: Week 1 - AgentForge.pdf_

## Sprint gates (all CT)

| Checkpoint | Deadline | Focus |
|---|---|---|
| Architecture Defense | ~24h | Architecture research and planning |
| MVP | Tue 11:59 PM | Audit, agent plan, deployed app, demo video |
| Early Submission | Thu 11:59 PM | Deployed agent + evals + observability + demo |
| Final | Sun (table says noon, submission section says 10:59 PM — confirm) | Production-ready agent, demo, social post |

Required deliverables: AUDIT.md, USERS.md, ARCHITECTURE.md, eval dataset, deployed app, demo video (3–5 min/submission), AI cost analysis (100 / 1K / 10K / 100K users), social post (final only).

---

## Phase 1: Constraints

### 1. Domain Selection
- **Domain:** healthcare — clinical EHR (locked).
- **User persona:** hospitalist rounding (locked).
- **Anchor use cases (locked):**
  - **A. Pre-round patient summary** — "Catch me up on bed 412 since yesterday." Synthesizes notes/labs/vitals/meds across last 24h; supports follow-up drilldown. Conversational because the right altitude depends on what the doctor asks next.
    - **Patient identification:** mix of bed number and last name in chat (fuzzy lookup against the doctor's panel); MRN supported but not expected. UI shows a persistent **patient card** alongside the chat with demographics, allergies, problem list, code status, attending, and recent vitals — both for quick visual reference and so the doctor can verify the agent's claims at a glance.
  - **B. Medication safety check** — "Is it safe to start drug X on this patient?" Cross-references current meds, renal/hepatic labs, allergies, problem list; returns cited yes/no/with-caveats. Conversational because reasoning spans 4+ chart locations and the doctor will follow up. Showcases verification + domain-constraint enforcement.
  - **C. Sign-out / handoff drafting** — "Draft sign-outs for my 18 patients for the night team." Open-ended generative task with iterative per-patient refinement. Conversational because output is writing, not lookup.
- **Why this trio:** covers the full shift (morning/midday/evening), exercises three different data-access modes (read-heavy synthesis / structured rules / generative writing), and each has a sharp source-attribution story.
- **Explicitly out of scope (v1):** acute/emergent triage, discharge-readiness lists (better as a dashboard), real-time clinical decision support during codes.
- **Verification requirements:** every claim must trace to a record in the patient's file (source attribution); responses must respect clinical rules / dosage thresholds / interaction flags (domain constraint enforcement). Locked.
- **Data sources:** OpenEMR — demographics, encounters, problem list, medications, labs, vitals, clinical notes. Demo data only; treat as PHI under HIPAA.

### 2. Scale & Performance
- **Sprint volume:** small — eval suite + demo only.
- **Production projection:** must defend at 100 / 1K / 10K / 100K users. Interview asks "500-bed hospital, 300 concurrent clinical users."
- **Latency:** brief says "answer in seconds, not minutes." Concrete target TBD (proposed default: p50 first-useful-response < 5s, p95 < 10s).
- **Cost constraints:** TBD — feeds the cost-analysis deliverable.

### 3. Reliability Requirements
- **Cost of wrong answer:** catastrophic — confident hallucination can directly harm a patient. Patient safety is the floor.
- **Verification non-negotiables:** unsourced claims must not be stated as fact; clinical-rule violations must be flagged or rejected.
- **Human in the loop:** physician is always the decision-maker — agent surfaces context, never prescribes. (Confirm with user.)
- **Audit/compliance:** HIPAA — PHI access logs, retention policy, breach notification, BAA implications for any LLM provider.

### 4. Team & Skill Constraints
- TBD.

---

## Phase 2: Architecture Discovery

### Data layer (locked)
- **EHR:** OpenEMR fork at https://github.com/Hvoegeli/openemr.git (cloned to `./openemr/`).
- **Local stack:** `cd openemr/docker/development-easy && docker compose up --detach --wait` → https://localhost:9300/ (admin/pass), phpMyAdmin on :8310.
- **Data API:** FHIR R4 at `/apis/default/fhir/`. 30+ resources implemented under `src/RestControllers/FHIR/`. Standard REST API at `/apis/default/api/` is fallback only.
- **Resources we'll consume:** Patient, Encounter, Observation (labs+vitals), MedicationRequest, Condition (problem list), AllergyIntolerance, DocumentReference (clinical notes), Practitioner.
- **Auth to FHIR:** OAuth2 Client Credentials Grant with `system/*` scopes (asymmetric JWKS supported). Backend service registers once, gets a system token, no per-user OAuth dance.
- **Roles model:** GACL (database-driven, flexible) — roles in `list_options` (physician/nurse/manager/admin). Authz happens at query time; we'll check `caller_user_id` at the tool layer.

### Demo data (open)
- OpenEMR ships 3 example patients (`sql/example_patient_data.sql`) — not enough for hospitalist scenarios.
- Options: (a) generate inpatients with Synthea, (b) hand-craft 5–10 rich hospitalist patients with multi-day encounters, notes, labs, med changes, (c) hybrid: Synthea for breadth + hand-craft 2–3 demo "stars".
- Decision pending.

### Application layer (locked)
- **Backend:** FastAPI (Python).
- **Agent orchestration:** **LangGraph** (state machine — gives us an explicit `validate_citations` node between LLM and user). LangChain `@tool` for tool definitions, `ChatAnthropic` for the model wrapper.
- **LLM (model cascade):**
  - Default: **Claude Sonnet 4.6** (~$3 / $15 per MTok)
  - Use Case B (med safety): escalate to **Claude Opus 4.7** (~$15 / $75)
  - Sub-tasks (parameter extraction, classification): **Claude Haiku 4.5** (~$1 / $5)
- **Tools:** thin Python wrappers around the OpenEMR FHIR adapter; every tool returns `{data, sources: [resource_type/id, ...]}`.
- **Verification:** tool-output-as-source-of-truth + structured-output-with-citations validator (LangGraph node). Post-hoc fact-checker (second LLM call) reserved for Use Case B.
- **Frontend:** simple chat UI with patient list + expandable citation cards (the demo's killer visual).
- **Observability:** **LangSmith** (native LangChain integration; traces every node + tool + token; eval UI doubles as our eval-suite deliverable surface).
- **App database:** **Postgres** (Fly.io managed) — conversation state, audit log, eval results. Separate from OpenEMR's MySQL.
- **Audit log:** append-only Postgres table; written by the FHIR adapter on every call.
- **Hosting:** **Fly.io** — FastAPI app, Postgres, optionally OpenEMR container too.
- **Latency targets:**
  - Time-to-first-token: < 2s (via streaming)
  - Use Case A (summary): full response < 8s
  - Use Case B (med safety): full response < 15s
  - Use Case C (sign-out): full response < 60s for 15–20 patients (stream per patient)
- **Performance levers:** streaming, parallel tool calls, Anthropic prompt caching for system prompt + per-patient context.

## Phase 3: Post-Stack Refinement
_TBD — final pass._

---

## Open questions / unresolved
- LLM provider, agent framework, observability tool, hosting platform
- Verification implementation strategy (post-hoc fact-checker vs. structured-output-with-citations vs. tool-output-as-source-of-truth)
- Concrete latency target

## Decisions locked in (from brief)
- Domain: clinical EHR (healthcare)
- Codebase: OpenEMR fork (https://github.com/openemr/openemr)
- Multi-turn conversational agent (no search bar / dashboard / report)
- Source-attributed verification + domain-constraint enforcement (required)
- HIPAA-aware architecture, demo data only
- Multi-user auth/authz (physician / nurse / resident roles)
- Observability and eval suite required from day one
- Production-defensible standard ("hospital CTO bar")
