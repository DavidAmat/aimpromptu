# Guideline: parallel agents

This file says which subscriptions exist, how their usage works, and which model does which kind of work. How an orchestrator runs a phase is in [`guideline-orchestrator.md`](guideline-orchestrator.md). Do not repeat that method here.

The names are the models of November 2026. Keep the level when a name changes. The practice comes from task 06 and task 07.

## 1. Subscriptions

| Subscription | Plan | What it runs | Meter |
|---|---|---|---|
| Cursor | Pro+, $60/month | Two pools: **Cursor models** and **Other models** | Each pool is a percentage from 0 to 100. Both renew every 28 days |
| Claude | Max. It started as 5× at $100/month. On 2026-11-26 the user said the plan is bigger (10×) | Fable, Opus, Sonnet, Haiku. A session the user opens, or a subagent inside that session | A 5-hour window and a weekly limit. The weekly limit can be reset to 0% once a month |
| ChatGPT | $20/month | A GPT-6 model in the ChatGPT app | A 5-hour window and a weekly limit |

Rules:

- A Claude model runs only on the Claude subscription. Never through Cursor: that spends the Other models pool. In Phase 1 of task 07, Opus through Cursor cost about 27 points of that pool.
- No agent runs the `codex` command. The Codex CLI cannot start the newest GPT-6 models. The user starts each ChatGPT session by hand in the app, from a prompt file.
- This file does not store live percentages. When a phase needs many cheap workers, ask once: "Which percentage do you want me to do?" Write the answer in the plan of the phase. Keep enough Claude usage for the orchestrator to finish the phase.

## 2. The two preferred models of Cursor

One preferred model per pool. They cost less than Claude, and they are the ones that passed the audits of task 07.

| Pool | Preferred model | Id | Use |
|---|---|---|---|
| Cursor models | Grok 4.7 High Fast | `grok-4.7-high-fast` | Medium coding: forms, dialogs, lists with row actions, and a hard page that only reads data. A bit below Opus. Fast, and it spends this pool quickly |
| Other models | DeepSeek V4.1 Flash | `deepseek-v41-flash-1017-high` | Easy coding and mechanical work: catalogues, read-only lists, scripts, a correction that already has the exact lines. In Phase 3 it spent about 2 points for its pages |

Composer 2.5 is on the Cursor models pool and is cheaper. Use it only to read code. It is not the writer. If it fails an audit, the replacement is Grok 4.7.

A Cursor session starts from the command line (`cursor-agent`), with one prompt that is complete alone and one output file. Do not chat with the session after that.

## 3. ChatGPT

- The model for this project is **GPT 6.2 Luna**, chosen in the app. Phase 1 also tried GPT-5.6 Luna, Terra and Sol. Those are not the default.
- The 5-hour window accepts about two heavy requests. Give the user two prompts at a time. Each prompt covers 4 or 5 related pages, taken from the half that would have gone to Grok.
- The prompt is complete. The session writes one note file and stops. The batch is done when that file exists.
- The first batch of a model is an audit by Opus. No second pair of prompts before that audit passes.

## 4. Claude: which model

Choose by how much judgment the task needs and what an error costs.

| Model | Use |
|---|---|
| Fable 5.2 | The orchestrator when the design is open: the shape of a new system, a decision the whole task depends on, a review of a few pictures. It reads short reports only. It never codes, it is never a subagent, and it never reads code or page reports in bulk |
| Opus 5.5 | The supervisor, and the coder when no finished example exists or an error is expensive: accounting, a data load, a form that writes data, charts, a merge with conflicts. It audits the first result of a cheap model. The check stays high level: read the code, lint, types, tests, one picture |
| Sonnet 5.5 | The normal coder once a finished example exists. The prompt names the files to copy and one finished task of the same kind. Also a study, backend types, a comparison, and a compile from a written list. this model is almost as performant as Opus 5.5 in coding tasks. The only thing is that it doesn't have any good ability to create new things, or to be creative on the UIs, or to check UIs, etc...  it is very good when we handle a coding task in which we have one reference of the coding style that we want to apply (or some kind of other script that has been already done). We want to apply it to another one so that we have a kind of reference and we want to code something using that reference. |
| Haiku 5.5 | Fixed steps and no judgment: list files, run two commands, check that paths exist, a small icon from a finished spec. Very small coding tasks like modifying some lines of code of a given file. Good if we want to parallelize a lot of changes to small files or few lines of code with already a reference on how they should be |

Task 06 is a migration of logic that already exists, so its orchestrator is Opus 5.5, its workers are Sonnet 5.5, the data load and the accounting stay on Opus 5.5, and a subagent that only reads is Haiku 5.5. Fable stays for a task whose design is open, as in task 07.

From 2026-11-26 several Opus and Sonnet agents may run at the same time. Before that, the cap was two Opus agents: in Phase 1, six Haiku sessions at once filled the 5-hour window.

If a model fails twice, move the task one level up. DeepSeek or ChatGPT goes to Grok. Grok goes to Sonnet. Sonnet goes to Opus. Do not repeat the same brief.

## 5. Common practice

- **Read many pages.** Composer 2.5, DeepSeek, GPT 6.2 Luna and Haiku, in parallel. One session writes one report file. A few Opus sessions read those reports.
- **Easy code, in parallel.** DeepSeek. One session gets 3 to 5 related pages, about 2,500 old lines at most.
- **Medium code, in parallel.** Grok 4.7, plus two ChatGPT batches when its 5-hour window allows.
- **Code that copies a finished example.** Sonnet 5.5. Name the example in the prompt.
- **New design, or an expensive error.** Opus 5.5. One session gets 4 or 5 related pages.
- **Orchestrate.** Fable when the design is open. Opus when the logic is already decided.
- **Same files.** Only sessions that do not edit the same files run at the same time. Tell each one what the others edit.
- **One prompt, one file.** An external session is not a chat. It is finished when its output file exists.
- **Audit first.** One Opus check of the first result, then the fleet.
- **A limit stops a session.** Do not swap its model. Continue the other sessions. Propose a move to Grok only if the Claude limit stops the work twice.
