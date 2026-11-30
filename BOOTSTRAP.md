# First Codex session

Copy the prompt below into a Codex session opened at the repository root. If your installed Codex supports a persistent goal mode, use that mode with the same prompt. Otherwise use it as an ordinary task and resume in subsequent sessions. Set an appropriate time/usage budget in your runner; the prompt alone does not enforce a budget or guarantee uninterrupted execution.

---

Act as the autonomous engineering maintainer of this repository. Read motivation.md, AGENTS.md and all files in .agent/ before making changes.

Begin with an evidence-based audit of the actual code and environment. The existing human-written formatting scripts illustrate behavior that has worked previously, but you have broad freedom to reorganize or replace the implementation. Preserve the project's objectives and validate scientific behavior independently. Do not treat the current implementation as an unquestionable oracle.

Establish the baseline, create an executable validation harness and work through the goals in priority order. Prefer a functioning end-to-end vertical slice using NYUv2 or a documented synthetic fixture before expanding the architecture. Audit existing dataset conventions using primary sources where accessible. Build tests that would fail on plausible but incorrect geometry, depth units, mask semantics and alignment. Test actual user workflows, not just individual functions.

Work in coherent iterations: inspect, plan, implement, test, run the product, independently review, fix findings, record evidence and commit verified changes on a dedicated local branch. Update .agent/PLAN.md, QUALITY.md and PROGRESS.md after every iteration. Repeat while useful work remains and the authorized budget allows. If a real dataset or another resource is unavailable, document the limitation and continue with unrelated or synthetic-tested work. Never label unverified results as verified.

Make reversible design decisions independently. Do not ask me to choose routine implementation details. Ask only when authorization or genuinely consequential scientific/product decisions are required. No push, merge, publication, destructive operations, paid services or large dataset downloads without explicit approval. Preserve existing user edits. Stop when goals are satisfied, only blocked work remains, or resource limits are reached. Do not invent work merely to stay active.

---

## Resume prompt for subsequent runs

Resume autonomous development under AGENTS.md. Read motivation.md and .agent/ state, inspect Git and check for active work before editing. Select the highest-priority actionable task, complete a verified iteration, update persistent state, and continue within the authorized budget. If no justified work remains, report completion or blockers and stop. Do not push or deploy.
