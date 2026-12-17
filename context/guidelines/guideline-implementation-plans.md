# Guideline: implementation plans

This guideline tells an AI agent how to plan a large task and run it in several AI sessions. Use it when the user asks for an implementation plan. Every message to the user follows [`guideline-communication-style.md`](guideline-communication-style.md).

## 1. Why this method exists

Repositories are large, and a task often changes several parts of them. A session that reads everything fills its context and works badly. So the task is split into phases, and each phase runs in a new AI session that reads only the context of that phase. Files are the only memory between sessions.

For a task too large for one orchestrator, the user may choose [plans of plans](guideline-plans-of-plans.md) instead.

## 2. Words and roles

- **Implementation plan**: the file that describes the phases, their order, and what each phase reads and does.
- **Phase**: a part of the work that one AI session can do with one shared context (the same files, folders, documentation or data). A large phase is split into **subphases** (2.1, 2.2), and each subphase gets its own session. A phase or a subphase holds **tasks**.
- **Orchestrator**: the session that writes the plan. It uses the most capable model.
- **Worker**: the session that does one phase or one subphase. It uses a cheaper model that fits the work.
- **Subagent**: an agent that a worker starts inside its own session.

Use only these words for these things, also in the notes.

## 3. Folders and file names

```text
context/implementation-plans/
  NN-short-name/
    NN-prompt.md                        # the task, written by the user; never changed
    NN-plan.md                          # the implementation plan
    NN-checklist.md                     # one box per task
    NN-implementation-phase-X.md        # notes of Phase X
    NN-implementation-subphase-X-Y.md   # notes of Subphase X.Y, when Phase X has subphases
```

`NN` is the number of the folder (the next free number in `context/implementation-plans/`), and every file of the folder starts with it. The short name is only in the folder name. Other files (data, drafts, scripts) go where the plan says.

**One branch per plan.** All the work of a plan happens in one Git branch, `feat/<short-name>`, with the short name of the folder (for `03-ingredient-search/`, the branch is `feat/ingredient-search`). Never create a branch for a phase or a subphase: parallel sessions work in the same branch.

## 4. The life of a plan

1. The user writes `NN-prompt.md`.
2. The orchestrator creates the branch `feat/<short-name>` from the default branch, before it writes any file. It reads the prompt and only the context it needs to design the phases. It asks its open questions as decisions, in the format of the communication style, and waits for the answers.
3. It writes the plan and the checklist. The plan is accepted when it is written. It does not ask the user to approve it, and it does not wait. It writes every answer and decision of the user into the plan at once, with the date and the user's reason. What the prompt already says stays in the prompt.
4. It gives the hand off prompt of the first phase in the same turn, or one per session when several phases start at the same time (section 7).
5. Each worker does its phase, writes its notes, ticks the checklist and writes the final message.

## 5. How to write the plan

Size a phase so that one session can read its context and do all its tasks. Split a phase into subphases when its tasks need different context, or when its context does not fit in one session. Few phases are better than many.

```md
# NN. <Name>: implementation plan
<the task in 3 lines, and a link to NN-prompt.md>
Branch: feat/<short-name>

## 0. Status
| Phase | Title | Model | Status |     (not started, in progress, done)
Order: 1 + 2, then 3, then 4      (phases joined by + run at the same time)

## 1. How this plan works         (the block of section 6, adapted)
## 2. Rules for every phase       (shared definitions, limits, what is never done)
## 3. Decisions of the user       (date, decision, reason of the user or "no reason given")

## 4. Phase 1: <title>
**Model:** <model>. **Depends on:** <phases>. **Can run at the same time as:** <phases>.
**Why.** <one or two sentences>
**Read first:** <files, folders, sections of documentation, data to query, notes of earlier phases>
**Tasks:**
- **1.1** <task>
- **1.2** <task> (parallel with 1.3; subagent: <model>)
- **1.4** <check of 1.1 to 1.3> (subagent: <model>)
**Done when:** <an observable result, not "the command ran">

## 5. Phase 2: <title>
...

## N. Change log
| Date | Phase | Change |
```

Rules:

- **Read first** lists all the context that the worker loads. It can name notes that do not exist yet, for example `NN-implementation-phase-2.md` in the list of Phase 3: the worker of Phase 2 will write them.
- Name the model of every session and every subagent: the most capable models plan, cheaper models implement, the cheapest models read large amounts of text.
- A task stops only when a person must act (a login) or the user must check something critical in the UI of finished work. Never stop to approve the plan, the scope, a phase or a subphase.
- Write every shared definition (a name, a metric, the shape of a response that two parallel phases use) once, in section 2.
- A phase starts as soon as the phases it depends on are done. **Order** and **Depends on** must agree.
- The plan and the checklist follow the communication style, except their own numbers (phases, tasks, decisions) and links to files.

## 6. The block "How this plan works"

The orchestrator copies this block into section 1 of each plan and adapts it, so that a worker needs only the plan.

```md
## 1. How this plan works
- One phase or subphase, one AI session. Read this plan, the checklist and the **Read first** list of your phase. Read nothing else until a task needs it. Do only the tasks of your phase.
- Work only in the branch feat/<short-name>. Check it before you start. Never create a branch for a phase. At the end of your phase, commit only the files of your phase. Push or open a pull request only when the user asks.
- If a phase that yours depends on is not fully ticked, stop and tell the user.
- Use subagents only for the tasks marked parallel and for the checks that the plan names, with the model named there.
- Tick a box in NN-checklist.md only when the task is verified. If the result changed the plan, add one line under the box.
- Write NN-implementation-phase-X.md while you work. It is read only by AI agents.
- If the plan is wrong, edit your phase or a later phase, and add a row to the change log. Do not edit a phase that is done: add a new phase. Never edit NN-prompt.md.
- When a choice of the user is needed, stop and ask at that moment. Do everything else yourself.
- When other sessions run at the same time, read a shared file again just before you edit it, and edit only the rows of your phase.
- At the start, set your phase to "in progress" in the status table. At the end: notes, checklist, status table, final message.
- When the phase is done, read the status table again. Hand off only a phase that is not started and whose dependencies are done. If there is none, name the running phase to wait for. Do not wait for the user to confirm the phase.
```

## 7. Parallel work

- Phases or subphases that do not depend on each other run at the same time, each in its own session. The session that starts them gives one hand off prompt per session, in one message.
- A phase gets only one hand off prompt (block of section 6).
- Two phases that edit the same file never run at the same time.
- Inside a session, subagents do only the tasks marked parallel and the checks of finished work (tests, or a review by an agent with no memory of the session). Each gets a short brief: exact input, output file, limits (for example: no push, no deploy).

## 8. The checklist

One box per task, with the same number as in the plan, grouped by phase. There is no box for the user to confirm the phase. The phase is done when its boxes are ticked and its checks pass.

```md
## Phase 1: <title> (<model>)
- [x] 1.1 <task> (<result in a few words>)
- [ ] 1.2 <task>
```

## 9. The implementation notes

The worker writes them while it works and finishes them at the end of the phase. Only AI agents of later phases read them, so they can be technical and do not follow the communication style. They record everything that the plan did not foresee.

```md
# Phase X: <title>
## Result               (what exists now, with paths)
## What was done        (short)
## Verification         (what was checked, and how)
## Findings             (facts that later phases need)
## Changes to the plan  (what changed in NN-plan.md, and why)
## Open points          (what is not done, and why)
```

## 10. Messages to the user

**In the middle of a phase.** If the plan is wrong, edit it and continue. Do not stop to ask for approval. Stop only for a critical decision (the communication style, section 6), a cost above the agreed limit, or an action only a person can do (a login). Write each decision in the format of the communication style. Write the answer into the plan, then continue.

**At the end of a phase.** The plan is already accepted. Do not ask the user to approve the plan, the phase or a subphase. Only SUMMARY is required. Do not write a section that has no content.

```md
# SUMMARY             what was done, in a few lines
# CRITICAL ISSUES     something goes against the plan or the prompt
# DECISIONS TAKEN     choices the worker made alone that the user may want to change
# DECISIONS NEEDED    critical choices the user must make (Decision 1, Decision 2...)
# HUMAN INTERVENTION  only a critical check in the UI of finished work, or an action only a person can do. Never the approval of a plan, a phase or a subphase. If there is nothing of this kind, leave this section out and do not tell the user to check anything
# HAND OFF            in the same message, as soon as the phase is done
```

## 11. The hand off prompt

Give it in the chat, never in a file, in the same message as the end of the phase, when the boxes are ticked. Do not wait for the user. It is 2 or 3 lines: `@` relative paths of the plan, the checklist and the notes that the next phase needs, then "Start Phase X." Code and documentation stay in **Read first**. Say the model to use just before the block, not inside it.

```text
You are working on an implementation plan. Read @context/implementation-plans/NN-name/NN-plan.md, @context/implementation-plans/NN-name/NN-checklist.md and @context/implementation-plans/NN-name/NN-implementation-phase-1.md. Start Phase 2.
```

For a subphase, end with "Start Phase 2, subphase 2.1." For parallel phases or subphases, give one block per session, each with its model.
