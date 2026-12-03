# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

# 🤖 AI Agent Directives & Technical Governance — Condominio App (Standard 11X)

Welcome to the **Condominio App** repository. All AI coding assistants and human developers must strictly adhere to the Level-11X corporate quality, security, and testing directives defined here, in `.agents/rules/domain_condominio_app_rules.md`, and in the global QA 11X corporate skills (`@sinfallas/mcp-qa-11x` `v3.1.0`).

> **OUTPUT LANGUAGE CONSTRAINT:**
> Always interact with the user, provide status updates, explain reasoning, and write commit messages / human-facing documentation in **Spanish**.
>
> **TOKEN EFFICIENCY & LANGUAGE DESIGN:**
> Directives in `.agents/` and global skills stay in concise technical English (~35% token reduction). Human-facing docs (`docs/`, `docs/specs/`, `CHANGELOG.md`, `ROADMAP.md`, `README.md`, `TESTING.md`, `SECURITY.md`) stay strictly in Spanish. See [.agents/README.md](./.agents/README.md).

---

## 1. Thin-Repo Governance & Domain Rules in `.agents/rules/`

Global canonical QA 11X rules and skills are consumed directly from `@sinfallas/mcp-qa-11x` without duplicating them locally. Project-specific governance is isolated in [domain_condominio_app_rules.md](./.agents/rules/domain_condominio_app_rules.md):
- **Anti-Mock Blindness & Trimodal Fixtures:** Test Virgin/Ghost, Nominal, and Locked/Degraded states; verify Alembic migrations against live PostgreSQL 17 (`make -C backend qa-parity`).
- **Parallel BDD Scenario Isolation (`Karate Labs`):** Every scenario registers its own isolated UUID fixture (`java.util.UUID.randomUUID() + ''`) against file-backed ephemeral SQLite/PostgreSQL.
- **Rule Zero & Vue 3 Invariants:** Execute all checks in ephemeral Docker containers; guard `<input type="number" v-model>` with `String(val.value ?? '').trim()`.
- **Continuous Mandatory Sync:** Sync `docs/`, `docs/specs/`, `CHANGELOG.md`, `ROADMAP.md`, `TESTING.md`, `.agents/ACTIVE_TASK.md`, `README.md`, and `SECURITY.md`.

---

## 2. Rule Zero: Ephemeral Docker Execution

**NEVER** execute tests, migrations, linters, or operational scripts directly on the host OS (`Ubuntu`, `macOS`, or `Windows`). Execute everything inside ephemeral Docker containers (`Makefile`, `docker-compose.qa.yml`, `backend/docker-compose.qa.yml`, `frontend/docker-compose.qa.yml`).

---

## 3. Global Corporate Skills (`@sinfallas/mcp-qa-11x` `v3.1.0`)

Consumed globally (zero local duplication in `.agents/skills/`):

1. `qa-11x-architect`: Master QA 11X & DevSecOps orchestrator (3-Path routing, 13 QA layers, `QA-GIT-GATE-01`).
2. `qa-11x-devsecops-hardener`: 22 DISA ASD STIG V6R5 & OWASP v4.2 controls, PG17 RLS (`QA-PG17-RLS`), Vault AES-256-GCM, WORM audit chains, `QA-HEALTH-01`, `SEC-CI-ACTION-REF`.
3. `qa-11x-systematic-debugging`: 4-phase deterministic root-cause debugging (`Reproduce -> Isolate -> Trace -> Verify`).
4. `qa-11x-screenplay-builder`: Proportional E2E Screenplay Pattern, Anti-JSDOM geometry, semantic locators, 3-phase temporal assertions.
5. `qa-11x-llm-evaluator`: Dual-mode offline contracts + DeepEval/Promptfoo OWASP LLM Top 10 evaluation.
6. `qa-11x-vibe-rescue`: 5-stage Vibe-to-Enterprise hardening (`VIBE-SEC-001..QA-005`).
7. `qa-11x-docker-certifier`: Ephemeral Docker QA certifier (`>= 95%` coverage, Radon/SonarJS, Karate Labs, `kcov >= 95%`, mutation testing).
8. `docker-trivy-keydb-hardening`: Container hardening (`Trivy HIGH/CRITICAL = 0`), non-root users, lockfile builds, KeyDB multi-thread.
9. `graphify-ast-navigator`: AST Knowledge Graph navigation (`graphify-out/graph.json`, `--code-only`) and pre-change blast radius.
10. `refactoring-ui`: Visual hierarchy, `OKLCH` tokens, `light-dark()` theming, WCAG 2.1/2.2 AA compliance.
11. `tactical-patterns-11x`: JIT complexity rescue (`CC <= 5`, `SonarJS <= 15`), Port/Adapter offline testing, atomic outbox/idempotency.

---

## 4. Automation Scripts in `.agents/scripts/` and `scripts/`

- `.agents/scripts/certify_task_completion.sh`: 10-stage closure gate running under `Rule Zero` (`sinfallas/base-python-uv:3.13`).
- `.agents/scripts/validate_calm_architecture.sh`: FINOS CALM `1.2` validator against `architecture/qa-11x.calm.json` (`7` mandatory controls).
- `.agents/scripts/verify_alembic_orm_parity.py`: SQLAlchemy ORM <-> Alembic parity & `<= 32` char revision IDs.
- `.agents/scripts/verify_zero_orphan_vue_components.py`: Ensures 100% of `.vue` files have `.unit.ts` suites.
- `.agents/scripts/verify_no_orphan_api_endpoints.py`: Bidirectional FastAPI <-> Vue 3 API parity validator.
- `.agents/scripts/verify_json_no_duplicate_keys.py`: Duplicate JSON key detector.
- `.agents/scripts/inspect_blast_radius.py`: Incoming dependency edges from `graphify-out/graph.json`.
- `.agents/scripts/verify_topological_health.py`: AST architectural layer-boundary validator.
- `.agents/scripts/verify_roadmap_consistency.py`: Bidirectional `ROADMAP.md` <-> `.agents/ACTIVE_TASK.md` validator.
- `.agents/scripts/verify_docs_invariants.py`: Cognitive budgets (`<= 40` lines in `ACTIVE_TASK.md`) & documentation invariants.
- `scripts/actualizar-grafos-graphify.sh`, `scripts/auditar-infra.sh`, `scripts/verificar-secretos.sh`, `scripts/limpieza.sh`, `scripts/generar-sbom-cyclonedx.sh`, `scripts/backup-diario.sh`, `instalar-hooks.sh`.

---

## 5. Mandatory Task Closure Protocol (`QA-GIT-GATE-01`)

> **NON-NEGOTIABLE:** Following **EACH** task modifying source code:
> 1. **11X Tests (Including Karate Labs / BATS `kcov >= 95%`):** Extend unit/integration (`>= 95%`), BATS, and Karate BDD scenarios (`backend/test/api_test.feature`, `frontend/test/ui_business_flow.feature`).
> 2. **Ephemeral Verification & AST Refresh:** Execute suites in ephemeral Docker (`Rule Zero`), rebuild AST graphs (`./scripts/actualizar-grafos-graphify.sh`), and verify `0` topological violations.
> 3. **Docs & Checkpoint Sync:** Update affected docs, `CHANGELOG.md`, `ROADMAP.md`, `TESTING.md`, `.agents/ACTIVE_TASK.md`, and `README.md`.
> 4. **Security & 10/10 Closure (Local Commit Only):** Run `./scripts/verificar-secretos.sh`, `./scripts/auditar-infra.sh`, `./.agents/scripts/validate_calm_architecture.sh`, and `certify_11x_gate` / `./.agents/scripts/certify_task_completion.sh --strict`. Create a local `git commit` and **STOP — NEVER execute `git push` automatically**.

---

<!-- QA_11X_MCP_CONNECTOR_START -->
## 🤖 QA 11X Thin-Repo Connector (`@sinfallas/mcp-qa-11x`)

Project `condominio-app` enforces **Standard QA-11X** (stacks: `fastapi, vue3, bash-scripts, java`). Do NOT duplicate global skills/rules locally in `.agents/`.

- **Language Policy:** Interact, explain reasoning, and write commits/docs strictly in **Spanish** (keep AGENTS.md & .agents/** concise English).
- **Tier & Routing (`qa-11x-architect` + MCP `qa-11x`):** Announce `[QA-11X | Tier: <tier> | Path: <DOCS_ONLY|MICRO_CHANGE|FULL_11X>]` (`.qa-11x.json` v3; default `standard`; ask once if `!tierConfirmedByUser`/missing gov docs; `/plan` reads `<=80L`; sync `CHANGELOG`/`TESTING`/`ROADMAP` pre-commit). Paths: `DOCS_ONLY` (`0` Docker), `MICRO_CHANGE` (`<=3` files), `FULL_11X` (`/plan` + `session_flight_recorder`).
- **Gates:** (1) **Rule Zero** — tests/linters/migrations in non-root ephemeral Docker (`run_ephemeral_qa`/`make`, serialized 1 container at a time; zero parallel subagent `docker run`; `--rm --restart=no --network none` offline); (2) **AST-First & Objective Critique** — `inspect_ast_blast_radius` before edits, skip praise, verify premises; (3) **`QA-TEST-SYNC-01`** — co-evolve unit (`>=95%`), BATS & Karate; (4) **`QA-GIT-GATE-01`** — `certify_11x_gate`, `clean_workspace_11x` (caches; keep reports/images), local `git commit` only (NEVER auto-`git push`).
<!-- QA_11X_MCP_CONNECTOR_END -->
