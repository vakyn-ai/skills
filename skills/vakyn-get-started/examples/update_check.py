"""Tell the person once when a newer release of the VAKYN skills is out, and name old skill folders to remove.

GET /v1/models (free, no key) returns `skills.latest` and the update commands. Prints one line when this copy
is older, and nothing otherwise; never fails the caller (no network, a server without the field).
Base URL from VAKYN_BASE_URL, default https://api.vakyn.com.

Before 0.11.0 the skills had short names (`check`, `distill`…). After `npx skills add vakyn-ai/skills`, those
folders stay next to the new `vakyn-…` ones. This script names only the old folders that are really ours, by
the lock file's source or by their content, never by name alone (another repository's `distill` keeps its
place), and prints the remove command for those. It removes nothing itself.
"""

import json
import os
import pathlib
import urllib.request

# This copy's version; `make release` keeps it equal to .claude-plugin/plugin.json.
VERSION = "0.10.1"


def parse(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return None


def install_kind(path=__file__):
    """How this copy was installed: "plugin" (the earlier Claude Code plugin, under ~/.claude/plugins/),
    "npx" (a skill folder such as .agents/skills/get-started, put there by `npx skills add`), or
    "unknown" (a clone of the repository)."""
    real = pathlib.Path(path).resolve()
    if "/.claude/plugins/" in real.as_posix():
        return "plugin"
    root = real.parents[3] if len(real.parents) > 3 else real.parent
    return "unknown" if (root / ".claude-plugin" / "plugin.json").exists() else "npx"


def update_notice(models, version=VERSION, kind=None):
    """The line to show for a /v1/models response, or None when this copy is current."""
    skills = (models or {}).get("skills") or {}
    latest, mine = parse(skills.get("latest")), parse(version)
    if not latest or not mine or latest <= mine:
        return None
    # Not `update_other_agents`: from 0.11.0 the website keeps the move from the old folder names
    # (0.10.1 and earlier) there, for the copies that still read it.
    npx = skills.get("update_npx", "npx skills update -y")
    plugin = skills.get("update", "claude plugin update vakyn@vakyn-ai")
    kind = kind or install_kind()
    how = {"npx": f"Update with `{npx}`.",
           "plugin": f"Update with `{plugin}`."}.get(kind, f"Update with `{npx}` (Claude Code plugin: `{plugin}`).")
    return f"A newer release of the VAKYN skills is out ({skills['latest']}; this copy is {version}). {how}"


# Folder names before 0.11.0 (`start` was get-started's name before 0.10.0).
OLD_NAMES = ("batch", "cascade", "check", "convert", "distill", "get-started", "judge", "migrate", "optimize",
             "questions", "research", "share", "start", "train-request", "workflow")
OUR_SOURCES = ("vakyn-ai/skills", "github.com/vakyn-ai/skills")


def _lock_entries(skills_dir, is_global):
    """The skills CLI's lock entries for this install: skills-lock.json next to the project's .agents/ for a
    project install, the global lock (XDG_STATE_HOME/skills, or ~/.agents) for -g."""
    if is_global:
        state = os.environ.get("XDG_STATE_HOME") or str(pathlib.Path.home() / ".local" / "state")
        candidates = [pathlib.Path(state) / "skills" / ".skill-lock.json", pathlib.Path.home() / ".agents" / ".skill-lock.json"]
    else:
        candidates = [skills_dir.parent.parent / "skills-lock.json"]
    for c in candidates:
        try:
            return json.loads(c.read_text()).get("skills") or {}
        except (OSError, ValueError):
            continue
    return {}


def _ours_by_content(folder, name):
    """Our pre-0.11.0 SKILL.md: frontmatter `name: <name>` and a first heading that starts with "# VAKYN"."""
    try:
        text = (folder / "SKILL.md").read_text()
    except OSError:
        return False
    head = text.split("\n---", 2)
    if not text.startswith("---") or len(head) < 2 or f"\nname: {name}\n" not in head[0] + "\n":
        return False
    first = next((line for line in text.splitlines() if line.startswith("# ")), "")
    return first.startswith("# VAKYN")


def old_folders(path=__file__):
    """Old short-name folders next to this skill that are ours: (names, is_global). Another repository's
    skill of the same name is left out: by its lock source when the lock has it, else by its content."""
    me = pathlib.Path(path).resolve().parents[1]          # .../skills/vakyn-get-started
    skills_dir = me.parent
    if me.name != "vakyn-get-started" or install_kind(path) != "npx":
        return [], False
    is_global = skills_dir == pathlib.Path.home().resolve() / ".agents" / "skills"
    lock = _lock_entries(skills_dir, is_global)
    found = []
    for name in OLD_NAMES:
        folder = skills_dir / name
        if not (folder / "SKILL.md").exists():
            continue
        entry = lock.get(name) or {}
        source = f"{entry.get('source', '')} {entry.get('sourceUrl', '')}"
        if any(s in source for s in OUR_SOURCES) or _ours_by_content(folder, name):
            found.append(name)
    return found, is_global


def old_folders_notice(path=__file__):
    names, is_global = old_folders(path)
    if not names:
        return None
    cmd = "npx skills remove " + ("-g " if is_global else "") + " ".join(names) + " -y"
    return (f"Old VAKYN skill folders from before 0.11.0 are still installed: {', '.join(names)}. "
            f"The vakyn-… skills replace them; remove the old ones with `{cmd}`.")


def main():
    old = old_folders_notice()
    if old:
        print(old)
    base = os.environ.get("VAKYN_BASE_URL") or "https://api.vakyn.com"
    try:
        with urllib.request.urlopen(f"{base.rstrip('/')}/v1/models", timeout=5) as r:
            notice = update_notice(json.load(r))
    except Exception:
        return
    if notice:
        print(notice)


if __name__ == "__main__":
    main()
