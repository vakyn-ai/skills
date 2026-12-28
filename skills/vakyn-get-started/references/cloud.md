# VAKYN Cloud: key, settings, first check

VAKYN Cloud is the hosted API at `https://api.vakyn.com`. There is nothing to install or run.
Goal: an API key in an environment variable and a first answer. Docs:
[quickstart](https://vakyn.com/docs/quickstart), [models](https://vakyn.com/docs/models),
[API reference](https://vakyn.com/docs/api).

## Get a key

The person does these steps themselves, in the browser:

1. Sign in at [vakyn.com/console](https://vakyn.com/console) with Google, GitHub or X. They get
   an organization of their own.
2. Add a prepaid balance under [Billing](https://vakyn.com/console/billing), or redeem a code
   there. There is no free tier; calls are refused with `402` when the balance is empty.
3. Create a key under [API keys](https://vakyn.com/console/keys). It starts with `vk_` and is
   shown once.

## Save the key

Every skill and script in this set reads the key from the environment, so save it once per
machine, not once per project. The person pastes the key into a file themselves; never into the
chat, and you never open or print the file.

**macOS and Linux**: one file only they can read.

```sh
mkdir -p ~/.config/vakyn && umask 077 && cat > ~/.config/vakyn/env <<'ENV'
VAKYN_BASE_URL=https://api.vakyn.com
VAKYN_API_KEY=paste-your-key-here
ENV
```

They open `~/.config/vakyn/env` in their editor and paste the key on the `VAKYN_API_KEY` line. `VAKYN_BASE_URL` is optional
(that is the default). Then, **after
asking**, add one line to their shell startup file (`~/.bashrc` or `~/.zshrc`) so every new terminal
has it:

```sh
[ -f ~/.config/vakyn/env ] && set -a && . ~/.config/vakyn/env && set +a
```

fish: `test -f ~/.config/vakyn/env; and export (grep -v '^#' ~/.config/vakyn/env)` in
`~/.config/fish/config.fish`. Without the startup line, load it in the command that needs it:
`set -a; . ~/.config/vakyn/env; set +a; python3 batch_csv.py …`.

**Windows (PowerShell)**: user environment variables, typed by the person in their own terminal
(`Read-Host -AsSecureString` keeps the key off the screen and out of the history):

```powershell
$k = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR((Read-Host -AsSecureString "VAKYN key")))
[Environment]::SetEnvironmentVariable("VAKYN_API_KEY", $k, "User")
[Environment]::SetEnvironmentVariable("VAKYN_BASE_URL", "https://api.vakyn.com", "User")  # optional
```

New terminals see them.

**One project with another key** (a team or CI key): a git-ignored `.env` in that project, loaded
after the user file so it wins (`set -a; . ~/.config/vakyn/env; . ./.env; set +a`). Check `.env` is
in `.gitignore` before they save it. CI reads the key from its secret store, never from a file in
the repo.

Check without printing: `[ -n "$VAKYN_API_KEY" ] && echo set` (PowerShell:
`if ($env:VAKYN_API_KEY) { "set" }`).

A key pasted into the chat anyway: do not repeat it; they revoke it on the
[API keys](https://vakyn.com/console/keys) page and create a new one.

## Check

```sh
curl -s https://api.vakyn.com/v1/models
```

Free, and it needs no key. It lists the models, the aliases, each model's live price per
million input tokens (`price_per_million_input_tokens`) and the newest release of these skills
(`skills.latest`). It does not check the key: the [first call](../SKILL.md#first-call) does. A
`401` there means a missing, wrong or revoked key, and costs nothing.

### Newer skills

This copy of the skills is the version in [`update_check.py`](../examples/update_check.py). When
`skills.latest` is newer, tell the person once per conversation, with `npx skills update -y`
(or `skills.update_npx` when the response has it), or `skills.update` if this copy sits under
`~/.claude/plugins/` (the earlier Claude Code plugin); then carry on. `skills.update_other_agents`
is for copies older than 0.11.0, before the skills were named `vakyn-…`. The script also lists
old short-name folders that are ours, with the command to remove just those; pass that line on
and let the person run it.
`python3 examples/update_check.py` does the same check and prints nothing when the copy is
current.

## Models

| `model` | Use |
|---|---|
| `vakyn-latest` | the default when `model` is left out: always the newest version, today `vakyn-2` |
| `vakyn-2` | VAKYN v2; name it to stay on v2 when a newer version comes out |

Every answer names the version that gave it in its `model` field. Prototypes can leave `model`
out. Code that must stay on the same model names `vakyn-2`, and moves to a new
version only after a [drift check](../../vakyn-check/references/drift.md) on its own cases.

## Cost

- Billing is per input token (`usage.input_tokens`), from the prepaid balance. Output is free, and
  calls the API answers with an error cost nothing.
- Never write a price into text, code or a report from memory. Read it from `GET /v1/models`, or
  link [vakyn.com/docs/models](https://vakyn.com/docs/models).
- Every question in a request is answered from one reading of the state, so put independent
  questions about the same record in one request.
- **Before more than a handful of requests**, estimate: input tokens per request (about 4
  characters of English per token, or `usage.input_tokens` from a pilot) × number of requests ×
  price per million from `/v1/models` ÷ 1,000,000. Show the estimate and wait for a yes.

## Rate limit

60 requests per second per key. Over it, `429` with `retry-after`: wait that long and retry
([retries](http.md#retries)). Keep bulk runs under it: bounded concurrency, summed over every process using the key.
Need more: [vakyn.com/contact](https://vakyn.com/contact).

## On the person's own servers

When the data cannot leave their network, running VAKYN on their own servers is set up with VAKYN:
[vakyn.com/contact](https://vakyn.com/contact). The requests and answers stay the same.
