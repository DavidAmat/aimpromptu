# Guideline: worktrees for parallel implementation plans

This guideline tells an AI agent how to launch, coordinate, and integrate **several independent implementation plans in parallel** using Git worktrees. It complements [guideline-implementation-plans.md](guideline-implementation-plans.md): that guideline governs the phases, sessions, files, and checklists *inside each implementation*; this one governs the **parallel batch across implementations**. The user simply opens **one Cursor or VS Code window per implementation** and runs its AI sessions.

## 1. Why and when to use this method

An implementation must have its own branch and working directory so its agents cannot overwrite the files being edited by agents implementing another feature. All implementations ultimately reach the protected `main` or `master` branch **through individual pull requests (PRs)**, never through a direct merge or push. They may finish in any order.

**Decide to use worktrees at the start of a parallel batch, before implementation begins.** First define the separate tasks, write their prompts and plans, and only then launch their worktrees. Do **not** turn an existing, actively developed `feat/*` branch into the batch's planning branch, or create other implementations from that branch merely to inherit its Markdown files. That would inherit unfinished code. Leave active features untouched; start any new batch from a clean checkout of `main`/`master`.

Use the normal single-plan workflow when only one implementation is required. Worktrees separate **implementations**, not individual phases or subphases of one plan.

## 2. Terms and ownership

- **Base branch:** the repository's protected integration branch, `main` or `master`, represented below as `BASE`.
- **Temporary planning branch:** a short-lived branch such as `feat/worktree-trigger-temp`, checked out in the **primary repository**. It holds the initial prompts, plans, and checklists and the orchestrator's batch coordination state. **It is never merged into `main`/`master`.**
- **Worktree:** a separate directory and its own `feat/<short-name>` branch, created directly from the latest remote base branch. **One implementation = one worktree = one IDE window.** The primary repository is also technically a Git worktree; here it is reserved for the temporary planning branch while the batch is active.
- **Orchestrator:** the high-level AI session coordinating the batch: planning, creating worktrees, assigning their folders, monitoring PRs and CI/CD, sequencing merges, and cleanup. It does not implement all features in its own directory.
- **Worker:** an AI session implementing one phase or subphase *inside its assigned worktree*, following [guideline-implementation-plans.md](guideline-implementation-plans.md).

Each implementation owns its feature branch, its implementation-plan folder, and its worktree directory. Agents must verify their directory and branch before editing or committing.

## 3. Prepare the entire batch before launching worktrees

**Preconditions:** the primary repository has no uncommitted changes that would be lost; `origin` and the base branch exist; and the batch is agreed. Both `context/guidelines/guideline-worktrees.md` and `guideline-implementation-plans.md` must already exist on the base branch (merge these reusable guidelines through a normal documentation PR first if needed), so every new worktree can read them. Never reset, stash, or discard someone's active work merely to prepare the batch.

From the root of the primary repository:

```bash
BASE=main  # use master if that is the repository's default branch
git status --short              # must be clean before switching
git fetch origin "$BASE"
git switch --no-track -c feat/worktree-trigger-temp "origin/$BASE"
```

Use a unique temporary branch name if one already exists. **Do not derive it from an unfinished feature branch.** The orchestrator now prepares, for *every* implementation, its own folder according to the existing implementation-plan guideline:

```text
context/implementation-plans/
  01-feature-a/
    01-prompt.md              # user's original task; immutable
    01-plan.md                # phases, dependencies, models, rules
    01-checklist.md           # task-level progress and verification
  02-feature-b/
    02-prompt.md
    02-plan.md
    02-checklist.md
  03-feature-c/
    03-prompt.md
    03-plan.md
    03-checklist.md
```

The orchestrator obtains the plan approvals required by the implementation-plan guideline, assigns unique folder identifiers, and verifies that the features can start independently. Record genuine cross-feature dependencies; do not hide shared prerequisites exclusively in the temporary branch. **Before committing the initial plans, add the agent rules in Section 6 below to Section 1 of each plan.**

Commit the initial documentation on the **temporary branch**, so other worktrees can import it by Git reference. This is **not a PR to `main`/`master`**. The orchestrator may keep a coordination-only status file here, never included in feature PRs.

**Important override:** in this parallel-batch workflow, the plan-writing step happens on the temporary planning branch **before** the per-plan `feat/<short-name>` branch is created. This overrides the initial branch-creation timing in the single-plan guideline, but not its rules for phases, sessions, checklists, or notes.

## 4. Create and seed one worktree per implementation

For each approved plan, the orchestrator performs these operations, starting from the repository root:

```bash
# Example: implementation 01-feature-a
BASE=main
git fetch origin "$BASE"
git worktree add -b feat/feature-a ../repo-feature-a "origin/$BASE"

# Import ONLY this implementation's initial documentation.
git -C ../repo-feature-a restore \
  --source feat/worktree-trigger-temp -- \
  context/implementation-plans/01-feature-a/

git -C ../repo-feature-a add context/implementation-plans/01-feature-a/
git -C ../repo-feature-a commit -m "docs: seed feature-a implementation plan"
```

Replace `main`, `feature-a`, `repo-feature-a`, and `01-feature-a` appropriately. Use **unique sibling folder names** for the worktrees. Repeat for `02-feature-b`, `03-feature-c`, and so on. Every `git worktree add` uses `origin/$BASE` as its starting point: **never use the temporary planning branch or another feature branch as the feature's base**. `git restore --source` copies only the designated plan folder; it does *not* change the feature's ancestry to the documentation branch.

Verify each worktree's branch, base, imported plans, and clean status. Set up local dependencies, databases, and distinct service ports without colliding with other worktrees.

**Copy every local environment file into the new worktree.** `git worktree add` checks out tracked files only. Servers, compose, and other local tools also need the environment files that Git ignores, so the worktree cannot start without them. Immediately after the worktree exists, copy that whole set from the primary checkout into the worktree, at the same relative paths.

The set is whatever this repository actually has. Do not assume one filename or one folder. It may be a single `.env` at the root, or several names — `.env`, `.env.local`, `.env.prod`, `.env.development`, and any other `.env` name — in the root and in nested folders (`backend/.env.local`, `database/.env.prod`, and so on). Copy each ignored or untracked file whose name is `.env` or starts with `.env.`. Leave tracked templates such as `.env.example` as the checkout already created them. Do not commit the copies, and do not print their contents. A worktree created earlier without this step gets the same copy before anyone launches a server from it.

**After seeding, the worktree owns its documentation.** The prompt stays immutable; update the plan, checklist, and notes *inside that worktree*, never in the temporary copy. The feature PR brings its folder into the base branch. A canceled, unmerged feature does **not** automatically leave its documents on `main`/`master`.

## 5. What the user does in Cursor or VS Code

The orchestrator creates worktrees and reports their **absolute folder paths**, branch names, plan paths, and a short starting prompt. **It does not open IDE windows.** The user opens one new IDE window per worktree:

1. In **VS Code** or **Cursor**, choose **File → New Window / Open Editor Window** (wording varies), then **File → Open Folder**, and select the reported worktree folder; repeat once per implementation.
2. Alternatively, when the editor's shell command is installed, open each folder directly: `code -n /absolute/path/to/worktree` (VS Code) or `cursor -n /absolute/path/to/worktree` (Cursor). If Cursor opens its Agents view instead of the editor, use **File → Open Editor Window**, then **Open Folder**.
3. In each window, start the implementation's orchestrator/worker session with the supplied plan and checklist paths. Keep all sessions for that implementation in **that window**. The primary repository's planning window may be closed; the batch orchestrator can be reopened separately when needed.

**One worktree is not one AI session.** Each implementation still follows its own phases and subphases in separate fresh AI sessions. Within a phase or subphase, subagents are permitted only for independent tasks or verification explicitly marked parallel in the plan. Do not let parallel sessions edit the same file simultaneously. No new Git branches or worktrees are created for phases or subphases.

## 6. Required instructions for every implementation agent

The orchestrator inserts/adapts this worktree-specific block in **Section 1, “How this plan works”**, of each `NN-plan.md`, alongside the existing implementation-plan rules:

```md
### Parallel worktree rules
- You are implementing only this plan in a dedicated Git worktree. Check your current folder and `feat/<short-name>` branch before any change. Never switch branches or edit another worktree's directory.
- The temporary planning branch only seeded your initial prompt, plan, and checklist. Work from this worktree's own copies. Never modify the original prompt, another implementation's plan folder, or the temporary branch.
- Continue to follow the implementation-plan guideline: one phase/subphase per AI session, scoped reads, phase notes, verified checklist entries, user confirmations, and only explicitly permitted subagents.
- You share the final target `main`/`master` with other implementations. Before proposing integration, fetch the latest base, incorporate its accepted changes, reconcile conflicts while preserving both intended behaviors, and rerun all relevant checks.
- Do not push or merge directly to the protected base. Finish through this implementation's own PR and required CI/integration checks. Report critical conflicts or unsafe trade-offs; otherwise resolve routine conflicts autonomously.
```

Replace placeholders in the plans with real branches and paths. Batch approval authorizes the final **PR-creation step**, not bypassing individual phase confirmations, reviews, or merge permissions.

## 7. Final integration: one PR per implementation, one merge at a time

**The last stage of every implementation includes integration work, not only feature coding.** Once all phases are done and confirmed, the responsible agent:

1. **Prepare:** commit its code and its own updated plan, checklist, and notes. Fetch the current remote base. Merge or rebase the latest `origin/main` / `origin/master` into the feature branch according to repository policy; first ensure other sessions are not writing or holding uncommitted changes. Never rewrite a branch shared with active agents.
2. **Reconcile:** examine incoming changes from earlier merged implementations, not only textual conflict markers. Resolve ordinary overlaps and refactor when necessary so **both sets of intended behavior remain correct**. Never resolve by blindly accepting “ours” or “theirs”; do not silently remove accepted behavior, weaken tests, or change contracts to make a check pass. Escalate only material unresolved conflicts (e.g., incompatible requirements, destructive migrations, security/data-loss risks, or an unavoidable user-facing trade-off).
3. **Verify and open its PR:** run appropriate unit, integration, regression, build, lint/type, and cross-feature checks. Fix failures, push its **own feature branch** (e.g., `git push -u origin feat/feature-a`), and open a PR targeting the protected base. Include the implementation-plan folder and a concise account of changes, checks, and relevant integration risks. The PR must satisfy required CI and review rules.
4. **Revalidate if the base moves:** a green check on an older base is **not sufficient**. If another PR merges after this branch's last synchronization, refresh from the new base, resolve any new issues, rerun checks, and update the PR as needed. Enforce **up-to-date status checks** or a **merge queue** where available.

**The batch orchestrator is the single integration coordinator.** It tracks each implementation as `planning → running → PR open → ready → merged → post-merge verified` (or `blocked/canceled`), with branch, worktree path, PR link, last tested base commit, and pipeline status. It decides which ready PR can proceed next; **never merge two implementation PRs concurrently**. Merge only through the repository's PR mechanism after required approvals and CI checks pass. The order is whichever feature is ready, not the numerical order of its folder.

After **each** PR merge, wait for the entire required post-merge CI/CD pipeline and deployment/integration verification to finish successfully **before merging the next PR**. If a pipeline fails, stop the queue and repair the base through the repository's approved PR/revert process; do not continue merging or push directly to `main`/`master`. Recheck the remaining PRs against the newly advanced base. 

## 8. Finish the batch and clean up

Only when every implementation is either **merged and post-merge verified**, or explicitly canceled with its fate documented:

1. Confirm every merged plan folder is present in the latest `main`/`master`, and that all required pipelines and integrations have succeeded. Check for outstanding branches, open PRs, uncommitted work, or files that exist only on the temporary branch.
2. Tell the user the final result and let them close the implementation IDE windows. Remove **only clean, completed** worktrees, for example `git worktree remove ../repo-feature-a`. Delete their merged local feature branches if no longer needed. Never force-remove a worktree with uncommitted work.
3. In the primary checkout, return to the updated base branch (`git fetch origin`, `git switch main` or `master`, `git pull --ff-only`). Once the temporary planning branch is no longer checked out and no unique work must be retained, delete it with `git branch -d feat/worktree-trigger-temp` **only if Git considers it merged**; otherwise, because it was deliberately never merged, verify its contents have been incorporated through the feature PRs and then delete it explicitly with `git branch -D feat/worktree-trigger-temp`. This deletion is limited to the verified temporary branch, never a feature branch with unmerged work.

**End state:** the primary checkout on the latest base, all accepted code and plans integrated through individual PRs, and no unnecessary temporary branches or worktrees.

## 9. Non-negotiable rules

- **Never** branch a new implementation from another unfinished feature or from the temporary planning branch.
- **Never** create separate worktrees or branches for phases of one implementation.
- **Never** push or merge directly to `main`/`master`, or merge the temporary branch.
- **Never** merge another PR until the previous PR's post-merge CI/CD is complete and the next PR has been revalidated against the new base.

### References

- [Git worktree documentation](https://git-scm.com/docs/git-worktree)
- [VS Code command-line options](https://code.visualstudio.com/docs/configure/command-line)
- [GitHub protected branches and required checks](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)
