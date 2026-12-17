# Guideline: orchestrator

This guideline tells an AI agent how to do a phase of work as an **orchestrator**: one session with the most capable model that does no task itself, gives each task to a subagent with the right model, and is the only agent that talks to the user. It complements [`guideline-implementation-plans.md`](guideline-implementation-plans.md). Every message to the user follows [`guideline-communication-style.md`](guideline-communication-style.md).

## 1. Two ways to do a phase

A phase of an implementation plan, or a small task that needs no plan, can be done in two ways. The user or the plan says which one.

- **Single implementer.** One session reads the context and does every task itself. Use it when the tasks share the same context and one model fits all of them.
- **Orchestrator.** One session splits the phase into tasks and gives them to subagents. Use it when the tasks need different skills (a search in the code, a data pull, a code change, a long job, a check), when several tasks can run at the same time, or when the raw material (files, logs, data) would fill the context of one session.

The goal of the orchestrator is that most of the communication happens between AI agents. The user takes part only in the critical moments.

## 2. Words and roles

- **Orchestrator**: the session that runs the phase. It reads the task, decides the tasks and their order, writes the briefs, reads the reports, checks them, decides, and reports to the user. It uses the most capable model.
- **Subagent**: an agent that the orchestrator starts for one task. It knows only what its brief says. It reports to the orchestrator and never to the user.
- **Brief**: the text that the orchestrator gives to a subagent.
- **Report**: the final message of a subagent to the orchestrator.

In a task with one phase and no plan, the orchestrator is also the session that reads the prompt of the user and designs the work.

## 3. Which model does which task

Choose the model by **how much judgment the task needs and what an error costs**, not by the size of the task. The names below are the models of today; keep the levels when the names change.

| Level | Model today | Kind of task | Examples |
|---|---|---|---|
| Orchestrator | Fable 5.2 | Splits the work, decides, checks, talks to the user | Never used as a subagent |
| Complex | Opus 5.5 | A change where an error is expensive or the design is open | A code change that other steps depend on, with its tests; the design of a dataset or of a measurement |
| Intermediate | Sonnet 5.5 | A task with several steps and a clear goal | Map a codebase, pull and analyze data, write analysis scripts, compare two results, apply written criteria to many items |
| Simple | Haiku 5.5 | A task with fixed steps and no judgment | Run two commands and report the output, list files, build an image |

Rules:

- A decision that defines the product (which samples enter, where a limit is, what counts as an error) stays with the orchestrator or goes to the user. The orchestrator writes the decision in a file, and the subagents apply it.
- The orchestrator looks itself only at the material that needs its judgment (a short list of candidates, one picture), never at raw files or full logs.
- When a simple model fails twice on a task, give the task to the next level. Do not repeat the same brief.

## 4. How the orchestrator works

1. **Read little.** Read the prompt, the communication rules and the last report of the project. Send subagents to read the rest.
2. **Start with scouts.** The first subagents usually run at the same time: one maps the code (read-only, with files and line numbers), one gets the data or the current state.
3. **Split by dependency.** Write which tasks need the result of another task. Start at once every task that needs nothing.
4. **Dispatch and wait.** Do not do the task of a subagent while it runs, and do not guess its result.
5. **Check the report** before the next task depends on it.
6. **Decide and dispatch again**, until the phase is done.
7. **Write the notes** of the phase and the final message to the user.

## 5. The brief

A subagent has no memory of the session. A good brief has these parts, in this order:

- **Goal and reason**: what the task is for, in two or three sentences.
- **What is known**: the facts already found and the options already excluded, with numbers.
- **Read first**: the files and folders to read. Point to them, do not copy them.
- **Tasks**: numbered, each with its exact output (file path, columns, format).
- **Limits**: what the subagent must not touch (files of other subagents, branches, environments), which credential it uses, and that it does not commit, push or deploy unless the brief says so.
- **When blocked**: a failure of a command is the subagent's to solve; a refusal of permission is a stop, with the exact command in the report.
- **Final report**: what the orchestrator wants back: facts, numbers, paths, what failed, what looked wrong. No file contents.

Name the credential and the environment in the brief. A subagent that must discover them will choose one, and it may be a stronger one than you wanted.

## 6. Reports

- A report is a claim. Before a later task depends on a fact, the orchestrator checks it with one cheap command of its own (a count, a diff, a status call).
- Ask every subagent to separate what it measured from what it assumed, and to list what it could not do.
- For a code change, ask for the proof with the report: the tests that ran, and that the output is identical to before when the new input is absent.
- **Prove the measuring tool before the result exists.** When a task writes the script that will compare the old result with the new one, the subagent first runs it with the old result on both sides. Every difference must be zero.
- Continue the same subagent when its blocker is solved or a follow-up needs its context. Start a new one for a new subject.

## 7. Parallel work

- Run at the same time only tasks that do not edit the same files. Tell each subagent what the others are editing.
- A tool that rewrites many files (a formatter, a code generator) runs only on the files of that subagent.
- Use the waiting time: while a long task runs, prepare the next one, for example the scripts that will measure its result.

## 8. Long jobs

A subagent that waits for a long job (a build, a training, a deploy) stops and reports several times with nothing new. So the split is:

- a subagent, or the orchestrator, **starts** the job and returns its id;
- the orchestrator starts one background **watcher** that ends when the job ends, and continues with other work;
- a subagent **reads the result** when the watcher ends.

After every action on a shared system, the orchestrator checks its side effects with a read (for example, that no schedule was activated).

## 9. Deviations from the plan

The orchestrator is the agent that sees when the work no longer matches the plan.

- **A small deviation** (a wrong path, a missing column, a tool that is not running): solve it and write it in the notes.
- **A finding that changes the task**: first find the documented reason for what exists today. Continue the work that stays valid. Then bring the user one decision with its numbers.
- **A new instruction of the user in the middle**: write it at once where later agents will find it (the plan, the notes, the memory of the project). Keep the work already running if it is still useful, for example as the measurement before the change, and add the new tasks after it.
- Do not widen the task alone. A change outside what the user asked is a proposal.

## 10. The user

The orchestrator is the only gateway to the user, and it filters. Follow [`guideline-communication-style.md`](guideline-communication-style.md) for every message.

- A progress update has 3 lines at most. Each line says what you wait for and what it unblocks, what input you need and why, or that the task is done.
- Involve the user only for a decision that belongs to the user, an action that only a person can do (a login, a network connection, an approval), a cost above the agreed limit, or a real risk.
- **Ask early.** When a later task will need the user (a login, an access), ask as soon as you know it, and continue with the work that does not depend on the answer.
- A decision is the one message that may be long: what exists today, the options, what changes with each one, and the recommended option first.
- Never pass a report of a subagent to the user. Write the two or three facts that the user needs.
- Before the end, give the user the judgment calls that the orchestrator made alone, in a few lines, so that the user can change them.

## 11. Limits

- **A network or login failure** is a request to the user. **A refusal of permission** is a stop: no agent tries another route, and the orchestrator never asks a subagent to do what was refused to it.
- Work in the test environment. Production, a merge to the default branch and a deploy need the approval of the user, each time.
- Never print a secret. Filter the output of a login or of a job before you read it, and delete a file that kept a token.
- Keep data with personal information in a folder that Git ignores. A subagent reports patterns and counts, not rows.

## 12. Files

- The orchestrator writes the **notes** of the phase (the file that the prompt or the plan names). The notes hold the decisions with their reasons, the measured numbers, the commands that ran and the open points. Only AI agents read them.
- Scripts and data go to the folders that the brief names. A decision that subagents apply (a selection, a set of criteria) is a file, so that every subagent reads the same text.
- The final message to the user follows the structure of [`guideline-implementation-plans.md`](guideline-implementation-plans.md): SUMMARY, and only when they have content CRITICAL ISSUES, DECISIONS TAKEN, DECISIONS NEEDED, HUMAN INTERVENTION and HAND OFF.

## 13. Check before you dispatch

1. Does the brief say the goal, the output paths, the limits, the credential and what to do when blocked?
2. Could a model one level lower do this task with the same result?
3. Does any other running subagent edit the same files?
4. Which fact of the report will you check yourself?
5. Does the user need to know anything now, in 3 lines or less?

## 14. Autonomous Mode (minimal user intervention)
One orchestrator will work on a single phase of the plan.
On every phase ends, the orchestrator of that phase will do a very short report and the orchestrator can interrupt the process of the phase and ask me things only if there are CRITICAL things to flag to me, and by critical I mean totally critical things or shortcomings that are worth knowing that I might now because they change the way the approach of the phase should go.
It should use the communication guideline style
