# Guideline: subscriptions and available models

Updated: 2026-12-05. This file is the current target subscription inventory. It supplies concrete models, costs, billing routes, execution options and usage limits to [`guideline-parallel-agents.md`](guideline-parallel-agents.md). Model levels A–D are defined there. Update this file when subscriptions, model names or limits change; do not duplicate orchestration or implementation workflows here.

## 1. Subscriptions

| Provider | Plan | Monthly price (USD, before tax) | Approved models | Clients / execution environment |
|---|---|---:|---|---|
| Anthropic | Claude Max 5× | $100 | Opus 5.5, Sonnet 5.5, Haiku 5.5 | Claude Desktop, Claude Code CLI, VS Code extension; authenticated with Claude subscription |
| OpenAI | ChatGPT Pro 100 | $100 | GPT-6.2 Astra, GPT-6.2 Sol, GPT-6.1 Terra | ChatGPT desktop app / Work / Codex CLI and VS Code extension where supported; authenticated with ChatGPT subscription |
| OpenCode | Go | $10 | **DeepSeek V4.1 Flash 1017 only** | OpenCode desktop app, CLI, VS Code integration or supported SDK; authenticated with Go account |
| **Total** | | **$210/month** | | |

This is the intended recurring setup, not confirmation that every plan has already been activated. Prices are nominal USD before taxes and local currency conversion. Claude Max was quoted at €108.90 including VAT in the user's billing screen. Cursor is excluded; use the free VS Code editor for local work and Remote SSH to Ubuntu, with the approved agent clients. The same account's usage is shared across its clients and machines when the provider uses one subscription allowance.

The approved billing paths are the three subscriptions above. Extra paid usage, direct API billing, paid resets and additional services are not authorized by this inventory. Never store credentials in this file. Fable, Luna, other versions and other Go models are not default choices; do not silently introduce them.

## 2. Model inventory and benchmark snapshot

The following values are transcribed from the user's Artificial Analysis Intelligence Index and cost charts supplied on 2026-12-05. Intelligence is a general index score, not a coding-specific score. The dollar amounts are the chart's API-equivalent benchmark costs at the displayed reasoning settings, not the price of an actual repository task or its subscription quota consumption.

| Model (benchmark setting) | Level | Intelligence score | Benchmark cost (USD) | Preferred role |
|---|---|---:|---:|---|
| GPT-6.2 Astra (max) | A | 62 | $4.00 | Frontier orchestrator, planning, architecture and complex work |
| Claude Opus 5.5 (max) | A | 59 | $10.04 | Same role as Astra; complex work, architecture and supervision |
| GPT-6.2 Sol (max) | B | 57 | $1.01 | Main advanced executor, multi-step implementation, integration and review |
| Claude Sonnet 5.5 (max) | B | 55 | $10.02 | Advanced executor, especially established coding patterns and reviews |
| GPT-6.1 Terra (max) | C | 51 | $0.96 | Efficient intermediate coding, routine fixes and verification |
| Claude Haiku 5.5 (max) | D | 37 | $0.41* | Simple native Claude subagents, fixed steps and small code changes |
| DeepSeek V4.1 Flash 1017 (max) | D | 32 | $0.60 | Bulk reading, summaries, documentation, and tightly scoped parallel coding |

\* The Haiku cost has an asterisk in the supplied chart; its explanatory footnote was not supplied. Treat it as indicative.

Routing preferences for this inventory:

- **Opus and Astra are equivalent choices for Level A.** The user chooses between them based on available subscription usage, cost and preference. No role is reserved exclusively for either.
- Sol and Sonnet are both advanced executors; prefer Sol for economical work when the OpenAI allowance permits. Sonnet is particularly useful when a finished implementation reference exists. Do not assume Sonnet is much cheaper than Opus: their benchmark costs here are nearly identical.
- Terra is preferred over DeepSeek for intermediate coding and tasks needing independent judgment. Its intelligence score is materially higher while its benchmark cost is low. Use Sol/Sonnet for more demanding review or debugging.
- DeepSeek via Go is the preferred bulk worker for large inputs, code mapping, summaries, documentation, explicit criteria and small well-scoped changes across many independent files. Haiku is an alternative for small native Claude tasks. DeepSeek is the only approved Go model at present.

The benchmark settings are comparison points, not required reasoning settings. Use appropriate reasoning for the task. The supplied charts do not quantify tokens per task, so low dollar cost is not proof of lower token consumption. Compare actual cache/input/output usage and successful-task quota consumption rather than inferring exact quota capacity from API prices.

## 3. Usage limits and monitoring

The limits below are the December 2026 snapshot carried forward from the prior comparison and the user's subscription screenshots. Provider rules can change. Check the actual account meters before a large dispatch; do not assume a reset entitlement or invent a live percentage.

| Meter | Claude Max | ChatGPT Pro 100 (Work/Codex) | OpenCode Go (DeepSeek Flash) |
|---|---|---|---|
| 5-hour | Yes; check live reset | No five-hour limit reported in the prior plan comparison; verify in the active client | Yes; ~20% of monthly equivalent capacity (~$20) |
| Weekly | Shared allowance across models; check reset and model-specific caps | Weekly allowance; check current shared ChatGPT/Work/Codex meter | ~50% of monthly equivalent capacity (~$50); check live reset |
| Monthly | Billing renewal; not a separate token allowance | Billing renewal; not a separate token allowance | ~$100 equivalent usage; resets on new paid period |
| Monitor | [Claude Usage](https://claude.ai/settings/usage) | ChatGPT app Usage settings / [Codex usage](https://chatgpt.com/codex/settings/usage) | [OpenCode Console](https://opencode.ai/console/go) |

Claude Desktop and Claude Code share subscription usage. ChatGPT and Codex are moving toward shared usage in December 2026; do not count their quotas twice. The three subscriptions offer separate allowances from each other.

The user's Go screenshot shows **43,300 estimated requests per 5 hours** and **$100 monthly equivalent usage** for DeepSeek V4.1 Flash 1017 with the $10 Go plan. These are estimated requests, not completed agent tasks. Large contexts, output, cache ratios and repeated tool calls affect the number of tasks that fit. Go's limits are shared across its models and machines and are not additive. The approximate dollar figures for shorter windows above are estimates from the prior comparison, not separate credit balances.

Check Go usage centrally in the console. Where supported by the installed version, query the usage endpoint with the Go key already configured in a safe environment:

```bash
curl -fsS https://opencode.ai/inference/go/v1/usage \
  -H "Authorization: Bearer $OPENCODE_API_KEY"
```

Inspect the returned rolling, weekly and monthly percentages and reset times. `opencode stats` can help inspect local session statistics; the account console or usage endpoint is authoritative for account-wide Go allowance. For the other providers, use their actual account meters.

## 4. Approved execution routes

- Claude models: run through Claude Desktop or authenticated Claude Code (CLI/extension), including native subagents when the requested model is supported. Use Claude subscription billing.
- GPT models: run through the authenticated ChatGPT app / Work / Codex client. Use CLI or native subagents only when the installed version supports the requested model and subscription billing. Otherwise the user opens a new session manually with the hand-off prompt. Do not silently fall back to an older model or API billing.
- DeepSeek model: launch an external OpenCode CLI/SDK worker or use OpenCode's native agent features on the Go billing route. Do not use a direct provider model or a different Go model as fallback.

On macOS and Ubuntu, authenticate the OpenCode Go account on each machine (`opencode`, then `/connect`; select the applicable OpenCode Go connection). Use `/models` to find the exact Go model identifier and confirm billing. If regional settings are required, the user must authorize them. Configure the verified identifier as the global default in `~/.config/opencode/opencode.json` (or the configured XDG directory), preserving existing settings.

Example configuration, **only if this exact Go model ID appears in the installed client**:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "model": "opencode-go/deepseek-v4.1-flash"
}
```

Example external dispatch using the same verified identifier:

```bash
cd /absolute/path/to/assigned/worktree && \
  opencode run --model opencode-go/deepseek-v4.1-flash \
  "Read the task brief at context/implementation-plans/NN-name/worker-brief.md. Execute only the assigned task and write the requested report."
```

If the installed Go identifier differs, use that exact identifier in both examples. Verify `pwd`, `git branch --show-current`, allowed files and the credential route before starting. On Remote SSH, run the agent on the remote Ubuntu workspace, not a similarly named Mac directory. SDK and scheduled jobs must retain the intended workspace, model, session identity and subscription billing; verify that the chosen SDK execution route is supported by Go before relying on it. If not, use a supported client or hand off to the user. Never print keys or bypass the plan's usage restrictions.
