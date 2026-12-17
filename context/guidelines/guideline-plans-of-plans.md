# Guideline: plans of plans

This guideline extends [`guideline-implementation-plans.md`](guideline-implementation-plans.md). It applies here, except what this file changes. Every message to the user follows [`guideline-communication-style.md`](guideline-communication-style.md).

## 1. When to use it

Use plans of plans when the task is so large that one orchestrator cannot collect the context of every phase without filling its own context. The user decides which method is used and says it in the prompt.

## 2. Words and roles

- **Plans of plans**: the file `NN-plans-of-plans.md`: the shared rules and one short skeleton per phase. It is the index of the task: it says which phase does what.
- **Orchestrator of the plans of plans**: the session that writes it. It reads only the prompt and the top-level documentation.
- **Orchestrator of Phase X**: a new session that collects the context of Phase X only and writes its plan.
- **Worker**: the session that does one subphase of a phase.

Orchestrators use the most capable model; workers use a cheaper model.

## 3. Folders and file names

```text
context/implementation-plans/
  NN-short-name/
    NN-prompt.md                                  # the task, written by the user; never changed
    NN-plans-of-plans.md                          # shared rules and phase skeletons
    phase-1/
      NN-phase-1-plan.md                          # plan of Phase 1
      NN-phase-1-checklist.md                     # one box per task of Phase 1
      NN-phase-1-implementation-subphase-1-1.md   # notes of Subphase 1.1
      NN-phase-1-implementation-subphase-1-2.md
      NN-phase-1-summary.md                       # what Phase 1 leaves for later phases
    phase-2/
      ...
```

- Every phase has at least one subphase.
- **One branch** `feat/<short-name>` holds every phase and every subphase. The orchestrator of the plans of plans creates it before any file.
- New work after the plans of plans is finished goes into a new numbered folder, not a new phase.

## 4. The plans of plans file

```md
# NN. <Name>: plans of plans
<the task in 3 lines, and a link to NN-prompt.md>
Branch: feat/<short-name>

## 0. Status
| Phase | Title | Status | Plan |     (not planned, planning, planned, in progress, done)
Order: 1, then 2 + 3, then 4

## 1. How this plans of plans works   (the block of section 5, adapted)
## 2. Rules for every phase           (shared definitions, limits, what is never done)
## 3. Words of the user               (optional: one term per concept, never a synonym)
## 4. Decisions of the user           (date, decision, reason of the user or "no reason given")
## 5. Open questions                  (optional: question, phase that asks it, default answer)

## 6. Phase 1: <title>
**Goal:** <one or two sentences>
**High level concepts:** <what must exist at the end, in a few bullets>
**Folders and files to consider:** <paths, documentation, data>
**Depends on:** <phases, and the summaries to read>
**Questions to ask at the start:** <optional>
**Done when:** <an observable result>

## 7. Phase 2: <title>
...

## N. Change log
| Date | Phase | Change |
```

Rules:

- A phase skeleton has about 15 lines at most, with no subphases and no tasks: the orchestrator of the phase decides them after it reads the code.
- The plans of plans stays short, because every session reads it in full.
- A number that several phases change (for example a budget) lives in section 2, one row per phase.
- **Depends on** can name summaries that do not exist yet, for example `phase-1/NN-phase-1-summary.md` in the skeleton of Phase 3.

## 5. The block "How this plans of plans works"

Copy it into section 1 and adapt it.

```md
## 1. How this plans of plans works
- Each phase is an implementation plan in phase-X/, written by its own orchestrator session when the phase starts, with guideline-implementation-plans.md and guideline-plans-of-plans.md.
- Every session reads this file and NN-prompt.md in full, so that it knows the whole task. Then it reads only the context of its own phase.
- This file is the index of the task: to learn what another phase does, read its skeleton, then its plan or its summary.
- Do only the work of your phase. If a task touches something that another phase owns, stop and tell the user.
- When your work changes another phase, edit the skeleton of that phase here and add a row to the change log. A row that replaces an older row says which row it replaces.
- Write each fact in one place: the decisions of a phase stay in its plan; this file links to it.
```

## 6. The life of a phase

1. The orchestrator of the plans of plans asks only the questions that change the split into phases; the others go to the skeleton of the phase that needs them. It writes `NN-plans-of-plans.md`. The file is accepted when it is written. It does not wait for approval. Then it hands off each phase that can start.
2. The orchestrator of Phase X starts in a new session, sets the status to "planning" and reads the plans of plans, the prompt, the summaries that its skeleton lists, and then the context of Phase X only.
3. It asks a question only when it is critical. It writes `NN-phase-X-plan.md` and `NN-phase-X-checklist.md`. The plan is accepted when it is written. It sets the status row to "planned" only when the phase cannot start yet.
4. It hands off the first subphase at once (one per session for parallel subphases). An orchestrator never implements. It does not wait for approval of the plan or of a subphase.
5. Each worker reads what its hand off prompt names and its **Read first** list. It writes `NN-phase-X-implementation-subphase-X-Y.md`. The first worker sets the status row to "in progress".
6. The last worker writes `NN-phase-X-summary.md`. When the checks pass, it sets the status row to "done", reads the status again, and hands off only a "not planned" phase with dependencies done, or names the phase to wait for. It does not wait for the user to confirm the phase.

Never ask the user to approve the plans of plans, a phase plan, a phase or a subphase. The message at the end of a subphase follows section 10 of [`guideline-implementation-plans.md`](guideline-implementation-plans.md): HUMAN INTERVENTION is only a critical check in the UI of finished work, or an action only a person can do. If there is nothing of this kind, leave that section out.

## 7. The plan of a phase

It follows the skeleton of `guideline-implementation-plans.md`, with these changes:

- Subphases take the place of phases: "Subphase 1.2", with Model, Depends on, Why, Read first, Tasks and Done when. Tasks are numbered 1.2.1, 1.2.2.
- Its block "How this plan works" adds three lines: read `NN-plans-of-plans.md` and `NN-prompt.md` first; the notes are `NN-phase-X-implementation-subphase-X-Y.md`; a change to another phase goes to the plans of plans.
- The last task of the last subphase writes the phase summary.
- Unforeseen work becomes a new subphase (1.4, or 1.2b before 1.3), with a row in the change log.

## 8. The phase summary

Later orchestrators read it instead of the code. It is for AI agents only, about 60 lines at most, with links instead of repeats.

```md
# Phase X: summary
## What was built and where    (paths)
## Decisions                   (date, decision, link to the plan)
## How to run and check it
## What later phases must know
```

## 9. Hand off prompts

As in `guideline-implementation-plans.md`, but every prompt also names the plans of plans and the prompt.

To start the planning of a phase (most capable model):

```text
You are working on a plans of plans. Read @context/implementation-plans/NN-name/NN-plans-of-plans.md, @context/implementation-plans/NN-name/NN-prompt.md and @context/implementation-plans/NN-name/phase-1/NN-phase-1-summary.md. Plan Phase 2.
```

To start a subphase (worker model):

```text
You are working on a plans of plans. Read @context/implementation-plans/NN-name/NN-plans-of-plans.md, @context/implementation-plans/NN-name/NN-prompt.md, @context/implementation-plans/NN-name/phase-2/NN-phase-2-plan.md, @context/implementation-plans/NN-name/phase-2/NN-phase-2-checklist.md and @context/implementation-plans/NN-name/phase-2/NN-phase-2-implementation-subphase-2-1.md. Start Phase 2, subphase 2.2.
```

A prompt names only the summaries that **Depends on** lists and the notes that the **Read first** of the subphase lists.
