# Project collaboration instructions

## Multi-agent relay handoff (Mandatory for Codex, Antigravity, and all agents)

Multiple AI coding agents work in relay on this repository with separate chat
histories. Never rely on the user repeating previous chat context.

- **Automatic startup sync**: Before planning, answering, or editing files in a
  new or resumed session, ALWAYS inspect `git status --short --branch`, run
  `git log -n 5 --oneline`, and read BOTH the **Latest Relay Handoff** block at
  the top of `docs/development-handoff.md` (above the `---` divider) AND the
  latest session entry at the top of `docs/conversation-log.md`.
- **Mandatory phase-end update**: Whenever you complete a meaningful phase,
  feature increment, bug fix, or `data/local/` cache/bundle rebuild — or must
  stop due to a blocker or resource limit — update the **Latest Relay Handoff**
  block at the top of `docs/development-handoff.md` before finishing (moving
  any superseded snapshot into the history section below `---` when needed so
  the top stays under ~60 lines), and commit the handoff update cleanly on
  `main` or the active branch.
- **Detailed conversation log (`docs/conversation-log.md`)**: Whether running as
  `Codex`, `Antigravity`, or any other agent, record all substantive user
  conversations (requirements Q&A, design evaluations, troubleshooting,
  operational instructions, and user decisions — even pure Q&A sessions with no
  code changes) at the **top** of `docs/conversation-log.md` (newest session
  first, grouping turns by session/phase with Asia/Taipei timestamps, agent
  identity, user questions verbatim or faithfully summarized, key
  analysis/decisions/evidence, actions & commits, and open follow-ups). Never
  write passwords, API keys, tokens, OTP codes, private account details, or
  secret file contents into `docs/conversation-log.md` — redact them. Commit
  updates cleanly (e.g. `docs: log <topic> conversation`) before wrapping up.
- **Required handoff fields**:
  1. Timestamp (Asia/Taipei), agent identity (`Codex` / `Antigravity`), branch,
     and latest commit hash.
  2. Scope completed and key modified files/specs.
  3. Untracked `data/local/` state changes (completed API fetches, rebuilt
     SQLite/XLSX outputs, and do-not-delete / do-not-refetch warnings).
  4. Exact verification commands run *after* the last edit and observed results,
     plus anything not verified (e.g., localhost HTTP / live browser / node).
  5. Concrete next tasks and concurrency constraints (never edit the same
     working tree or run competing Fugle/Massive download workers simultaneously).
- **Keep top status current**: Never bury the latest status underneath older
  sections; also keep the top summary in `docs/development-status.md` aligned
  when baseline test counts or active milestones advance.

## New requirements triage (Specs & Tests)

Whenever the user proposes a new requirement, changes product scope, or refines
operational preferences:

1. **Evaluate & record in specs first**: Assess whether the requirement belongs
   in `docs/requirements-summary.md` and the active `specs/<feature>/spec.md`
   (alongside plan/tasks when structural). Record confirmed rules and
   acceptance criteria cleanly before or together with implementation; if an item
   is deferred or blocked on external accounts/decisions, mark that boundary
   explicitly instead of pretending it is delivered.
2. **Design & verify corresponding tests**: Per `.specify/memory/constitution.md`
   Principle II, add automated tests covering happy paths, error/missing-input
   states, security boundaries, and failure isolation (adopting TDD for
   deterministic core/delivery state transitions). Never treat code-only edits
   without aligned specs and tests as complete.

## Refactoring requires explicit approval

Before each new refactoring scope, present the concrete affected modules,
expected before/after differences, risks and verification plan, and wait for the
user's explicit approval before changing executable code. A request to assess
maintainability or create a branch, a passing test suite, and routine Git workflow
authorization do not constitute approval to implement a refactor.

This specific approval gate takes precedence over continuous authorized work and
routine Git autonomy below. Existing refactor commits `7f4763d` / `48ac4ec` remain
preserved for review; do not continue their implementation, integrate newer main,
merge them into main, or deploy them until the user approves the concrete scope.
Read-only assessment and recording the user's requirements may proceed.

## Continuous authorized work

The user has explicitly asked the agent to keep developing without waiting for
routine "continue" messages. A phase completion, test pass, commit, or handoff
note is a checkpoint, not a reason to end the turn. Continue with the next
independent, authorized work unit while resources allow. Ask only when a concrete
missing decision or authorization is necessary, and keep unaffected work moving.
Assess resources before each phase as required by the constitution. Do not claim
an exact token/quota remainder when it is unavailable. Preserve verified work and
recoverable instructions when an actual platform/resource limit prevents further
progress; do not invent a need for confirmation to stop at a milestone.

## Git progress tracking

The user has explicitly delegated Git workflow decisions to the coding agent.
Record every meaningful advance in Git without requesting routine permission to
create branches, commit, merge, or revert changes within the authorized work.

- Meaningful advances include confirmed requirement changes, completed design
  artifacts, working feature increments, bug fixes, and verified refactoring.
  Commit the relevant changes before reporting that advance as complete.
- Inspect `git status` and the relevant diff before staging. Stage explicit paths
  or hunks; preserve unrelated user changes and never discard them to get a clean
  working tree.
- Use `main` for the accepted baseline and completed, verified increments. Use
  short-lived `docs/`, `feat/`, `fix/`, or `chore/` branches for coherent work.
  Keep ongoing requirements discovery on `docs/project-discovery`; do not create
  a separate branch for each conversation message.
- Keep commits focused and use descriptive messages such as `docs: clarify
  screening ownership` or `feat: add daily screening report`. Create multiple
  commits when the changes represent separate outcomes.
- Validate according to the change. For documentation, inspect the content and
  run `git diff --check` on the changed files. For executable changes, run the
  relevant tests and checks. Do not imply application tests passed when only
  documents changed.
- Merge a completed branch after its relevant checks pass. Use fast-forward
  merges when practical. Add release tags only for actual verified releases.
- Prefer `git revert` when undoing committed progress so the reason and prior
  state remain visible. Before any destructive history or worktree operation,
  preserve recoverable work and verify the exact scope.
- Keep virtual environments, caches, credentials, private keys, local account
  state, and generated local artifacts out of commits. Track the shared
  `.agents/skills/` and `.specify/` project tooling; preserve `.specify/.gitignore`
  exclusions for machine-local state.
- Report the current branch and new commit hash when a meaningful advance is
  committed. If a commit cannot be made, state the concrete reason.
- No remote is configured at baseline. Local commits are not an off-machine
  backup. Do not invent a remote destination or publish project files while
  only local progress tracking is requested.

## Commit identity

Use an existing configured Git identity when one is available. If neither a
repository nor global identity is configured, automated commits may use the
transparent per-command identity `Codex <codex@local.invalid>`:

```sh
git -c user.name=Codex -c user.email=codex@local.invalid commit -m '<message>'
```

Do not infer the user's real name or email, or change their global Git identity.
The user can supply their preferred identity later.
