<img alt="VAKYN skills for any coding agent" src="docs/media/header-any-agent.png">

# VAKYN skills

For any coding agent: Claude Code, Codex, Cursor, Gemini CLI, OpenCode and any other agent that
reads skills.

Find the decisions a chat model makes in your app, move them to VAKYN, and check the result on
your own data before you switch.

[![test](https://github.com/vakyn-ai/skills/actions/workflows/test.yml/badge.svg)](https://github.com/vakyn-ai/skills/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

VAKYN is a decision model. You send it a document and typed questions. It answers each one with
a probability:

```
message: "Since this morning nobody on our team can sign in. We have a client demo at 3pm."

Is the customer unable to use the product?   noul   → yes               0.91
Which team should handle this?               choice → access            0.93
How soon does this need a reply?             score  → within the hour   0.77   (can wait 0.01 · today 0.22)
```

It also reads values out of the document with where it found them (a total, a date, an order number),
estimates numbers the document does not state with an 80% range, and shows the sentences behind
each answer. Shortcut endpoints cover common jobs: sort texts into labels, match two lists, rank
items, fill a JSON Schema, cut a long document down. There is one model: VAKYN v2 (`vakyn-2`).

These skills teach your coding agent to build with it.

## Install (30 seconds)

From your project folder:

```bash
npx skills add vakyn-ai/skills --skill '*'
```

It finds the coding agents on your machine, or asks which ones. Then start a new session.

```bash
npx skills add vakyn-ai/skills --skill '*' -a claude-code -a codex   # chosen agents
npx skills add vakyn-ai/skills --skill '*' -g                        # every project
npx skills update -y                                                 # update
```

Keep `--skill '*'`: the skills link to each other. More options: [docs/install-other-agents.md](docs/install-other-agents.md).

## Get a key

The skills call VAKYN Cloud, the hosted API at `https://api.vakyn.com`. There is nothing to
install or run.

1. Sign in at [vakyn.com/console](https://vakyn.com/console) with Google, GitHub or X.
2. Add a balance under [Billing](https://vakyn.com/console/billing), or redeem a code. You pay per
   input token; output is free, and calls the API answers with an error cost nothing. Prices: [vakyn.com/docs/models](https://vakyn.com/docs/models).
3. Create a key under [API keys](https://vakyn.com/console/keys). It starts with `vk_` and is shown once.

Save it once, in a file only you can read, so every project, script and skill finds it:

```bash
mkdir -p ~/.config/vakyn && umask 077 && cat > ~/.config/vakyn/env <<'ENV'
VAKYN_BASE_URL=https://api.vakyn.com
VAKYN_API_KEY=paste-your-key-here
ENV
```

Paste your key into `~/.config/vakyn/env` in your editor (never into the chat), then load it in
every new terminal with this line in `~/.zshrc` or `~/.bashrc`:

```bash
[ -f ~/.config/vakyn/env ] && set -a && . ~/.config/vakyn/env && set +a
```

Windows, and a different key per project: [the get-started skill's key guide](skills/vakyn-get-started/references/cloud.md#save-the-key).

Not sure where to start? Ask your agent `I want to try VAKYN, what do I do?` and the
`vakyn-get-started` skill walks you through it: console, balance, key, first call. More in the [quickstart](https://vakyn.com/docs/quickstart).

## Run it on your own servers

When your data can't leave your network, VAKYN can run on your own servers, set up with us:
[vakyn.com/contact](https://vakyn.com/contact). The requests and answers stay the same.

## Try it

Ask in plain words. Your agent picks the skill.

```
Where could VAKYN help in this repo?
Make VAKYN pick the tool in agent.py.
Build a router for our returns emails.
Why did it pick billing for this message?
Here's a week of side-by-side logs. Can we switch?
Label the 40,000 rows in reviews.csv by topic and sentiment.
Grade our support bot's replies with this rubric and gate the CI on it.
```

Or ask for one by name: "use the vakyn-convert skill".

A real run on a small helpdesk app (Python, OpenAI SDK), trimmed:

```
> Where could VAKYN help in this repo?

The report is in vakyn-research.md. I didn't change any code or make any calls.

Top 3 places VAKYN could help:
1. Ticket routing (helpdesk/triage.py:28): picks one of 4 teams with gpt-4o, about
   2,000 times a day. The team list already exists and a wrong pick is cheap to fix.
2. Spam check (helpdesk/triage.py:23): a yes/no question on all ~3,000 emails a day.
   Only mark spam when VAKYN is confident.
3. Urgency rating (helpdesk/triage.py:39): a 1–5 score that decides whether someone
   gets paged. High risk, so run it alongside gpt-4o first.

Stays with the chat model: the draft reply (replies.py:12) and the weekly summary.

Next: run the vakyn-convert skill on the routing spot, then test it with the vakyn-check skill on about
30 past tickets.
```

## The skills

| | Skill | What it does |
|---|---|---|
| **Start** | `vakyn-get-started` | Gets you going on VAKYN Cloud: console, balance, key saved on your machine, a first call. Checks if VAKYN fits. |
| **Find** | `vakyn-research` | Finds the decisions in your app or process and ranks them in `vakyn-research.md`. Changes nothing. |
| **Build** | `vakyn-questions` | Picks the question type (`noul`, `choice`, `score`, extract or `estimate`), writes options and levels, fixes a bad answer. |
| | `vakyn-convert` | Turns a prompt, an output schema or a tool list (OpenAI, Anthropic, MCP) into VAKYN calls and code in your language (Python, TypeScript, Go, Rust). |
| | `vakyn-workflow` | Designs a new decision workflow: route, triage, pick a tool, check a claim, rate with a rubric, pick the best match, spot risk, guard an agent's calls, fill a form, and more. |
| | `vakyn-cascade` | A cheap chat model drafts, VAKYN checks the draft against its sources, only failed drafts go to the expensive model. |
| | `vakyn-judge` | Grades chat-model or agent outputs against your rubric, aligns it with your experts, runs in CI. |
| | `vakyn-batch` | Runs a CSV, Parquet or SQL table through VAKYN: pilot, resume, progress, answer columns, a review file for unsure rows. |
| | `vakyn-distill` | Turns an agent that repeats a written procedure into a program of code, VAKYN questions and small agent steps, and moves traffic to it in stages. |
| | `vakyn-migrate` | Moves code from other decision APIs and framework adapters to plain HTTP calls to VAKYN Cloud. |
| **Prove** | `vakyn-check` | Tests against your chat model on 30 records, reads side-by-side logs, sets thresholds, checks calibration and drift, reviews before go-live. |
| | `vakyn-optimize` | Tunes a question's wording from your labeled cases: groups the mistakes, adds one rule per kind, keeps a rewrite only if it scores better, confirms on cases it never saw. |
| | `vakyn-share` | Turns a decision into a short playground link (`vakyn.com/p/…`) that someone else opens to see the request, run it and debug it. |
| **Train** | `vakyn-train-request` | Looks at your setup and results and writes `vakyn-proposal.md`: what VAKYN should be trained on for your use case. You read it first; it is sent to us only after your yes. |

A typical path:

1. `vakyn-research` finds where VAKYN fits.
2. `vakyn-convert`, `vakyn-workflow`, `vakyn-cascade` or `vakyn-judge` builds it; `vakyn-batch` runs it over what you already have.
3. `vakyn-check` proves it on your data before you switch, and again after every change.
4. `vakyn-optimize` rewrites a question's wording from the mistakes in your labeled cases, when accuracy is short.
5. `vakyn-train-request` asks us to train VAKYN on your decisions when wording is not enough: the VAKYN loop.

## What the skills always do

- **Check every request before it is sent:** right shapes, limits, described options, an escape
  option such as `other` or `none`, one question per proposition.
- **Keep exact work in code.** Arithmetic, dates, thresholds and rules stay in your code. VAKYN
  answers the judgment.
- **Give unsure answers a path:** a person, a chat model, or a review queue.
- **Run side by side first.** A converted app keeps using your chat model and logs both answers
  until you switch.
- **Ask before spending.** Before a run of more than a handful of requests on VAKYN Cloud, the agent
  estimates the cost from the live prices in `GET /v1/models` and waits for your yes.
- **Never invent answers.** If VAKYN is not reachable, the agent says so and still writes the
  request and the code.
- **Keep your key out of the chat.** It lives in `VAKYN_API_KEY`.

Generated code calls the API over plain HTTP: Python's standard library, `fetch` in TypeScript,
`net/http` in Go, `reqwest` in Rust, or curl. Only Rust needs packages (`reqwest`, `tokio`,
`serde_json`); the others install nothing.
API details: [vakyn.com/docs/api](https://vakyn.com/docs/api).

## How we test it

- **Graded runs.** Each skill except vakyn-share has cases that run Claude Code headless with the skills on a real
  request, such as "convert this triage prompt" or "find the decisions in this app", and a grader
  scores the result. See [evals/](evals/README.md).
- **Real answers.** Every request the skills write during those runs, and every example request
  in this repo, passes the pre-send checklist and is sent to a running VAKYN server.
- **Every push** runs offline checks on manifests, skills, links, wording and example requests.

## What you need

- A coding agent that reads skills: Claude Code, Codex, Cursor, Gemini CLI, OpenCode or another.
- Node.js 22.20 or newer, for `npx`.
- A VAKYN Cloud API key ([get one](#get-a-key)).

<details>
<summary><strong>Update</strong></summary>

```bash
npx skills update -y
```

Installed before 0.11.0? The skills were renamed `vakyn-…` (`check` is now `vakyn-check`), and
`npx skills update` alone does not move you: it keeps the old folders and skips the new ones.

1. Install the new names (add `-g` if you installed with `-g`). This removes nothing:

   ```bash
   npx skills add vakyn-ai/skills --skill '*' -y
   ```

2. List the old folders that are ours, and get the command to remove just those (another
   repository's skill with the same name is left out):

   ```bash
   python3 .agents/skills/vakyn-get-started/examples/update_check.py      # -g: ~/.agents/skills/...
   ```

   Run the `npx skills remove …` command it prints.

Installed the earlier Claude Code plugin? Move to npx so the skills don't show up twice:
`claude plugin uninstall vakyn@vakyn-ai`, then the install command above.

</details>

<details>
<summary><strong>Where the skills land</strong></summary>

In `.agents/skills/`, which most coding agents read; Claude Code gets a link in `.claude/skills/`.
Every folder starts with `vakyn-`, so they sit next to other repositories' skills without
replacing them. Remove them by name (`npx skills remove vakyn-check -y`), or every skill in the
project with `npx skills remove --all`. Details: [docs/install-other-agents.md](docs/install-other-agents.md).

</details>

<details>
<summary><strong>Develop</strong></summary>

```bash
npx skills add . --skill '*' -a claude-code   # try the skills from this folder
make test                                 # offline: manifests, skills, links, voice, example requests
VAKYN_API_KEY=... make test-live          # send every example request to VAKYN_BASE_URL (default: VAKYN Cloud)
VAKYN_API_KEY=... make eval TAG=get-started     # headless Claude Code runs per skill, graded
make release VERSION=x.y.z                # validate, bump, tag, push
```

`make eval` uses your Claude account (about $0.15–0.40 per case).

</details>

## License

MIT
