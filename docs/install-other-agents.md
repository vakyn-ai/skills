# Install the VAKYN skills in any coding agent

The skills follow the [Agent Skills](https://agentskills.io) format, so any agent that reads
`SKILL.md` folders can use them: Claude Code, Codex, Cursor, Gemini CLI, OpenCode and many more.
The [`skills`](https://github.com/vercel-labs/skills) installer copies them in with one command.
You need Node.js 22.20 or newer for `npx`.

## Install

From your project folder:

```bash
npx skills add vakyn-ai/skills --skill '*'
```

It finds the coding agents on your machine, or asks which ones. To name them yourself:

```bash
npx skills add vakyn-ai/skills --skill '*' -a claude-code -a codex -a cursor -a gemini-cli
```

Install all the skills (`--skill '*'`). They link to each other's reference pages, and those links
only resolve when the skills sit side by side.

Where they land, for example:

| Agent | This project | All projects (`-g`) |
|---|---|---|
| Codex, Cursor, Gemini CLI, OpenCode and most others | `.agents/skills/` | `~/.agents/skills/` |
| Claude Code | `.claude/skills/`, linked to `.agents/skills/` | `~/.claude/skills/` |

The agents share one copy in `.agents/skills/`. Commit that folder and `skills-lock.json` to give
your team the same skills.

Options:

- `-g`: install once for every project instead of this one.
- `-y`: skip the questions (scope, copy or link).
- `--copy`: copy files instead of linking them, for systems without symlinks.

Start a new session afterwards. Check that the agent sees them:

- Claude Code: type `/` and look for `vakyn-get-started`, or ask which skills it has.
- Codex: type `/skills`, or name one in a prompt with `$vakyn-get-started` or `$vakyn-workflow`.
- Cursor and others: ask the agent which skills it has.
- OpenCode: run `opencode debug skill`.

## Update

```bash
npx skills update -p -y      # skills installed in this project
npx skills update -g -y      # skills installed with -g
```

`update` compares each skill with the repository and reinstalls the ones that changed. Skills
installed from a local folder are not tracked; run `add` again to refresh them.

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

Installed the earlier Claude Code plugin? Remove it first (`claude plugin uninstall vakyn@vakyn-ai`),
then install with `npx`, so the skills don't show up twice.

## Remove

```bash
npx skills remove --all              # every skill in this project, from every agent
npx skills remove vakyn-check -y     # one skill
npx skills remove -g --all           # skills installed with -g
```

## If the clone fails

`npx skills add` clones with your normal Git sign-in. If HTTPS asks for a password and fails,
use the SSH address:

```bash
npx skills add git@github.com:vakyn-ai/skills.git --skill '*'
```

To try a branch, add `#<branch>` to the address.

## Without the installer

Copy the folders yourself. Keep them side by side:

```bash
git clone --depth 1 https://github.com/vakyn-ai/skills /tmp/vakyn-skills
mkdir -p .agents/skills && cp -r /tmp/vakyn-skills/skills/* .agents/skills/
mkdir -p .claude/skills && cp -r /tmp/vakyn-skills/skills/* .claude/skills/   # Claude Code reads .claude/skills
```
