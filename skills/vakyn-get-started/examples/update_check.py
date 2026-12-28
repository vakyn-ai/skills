"""Tell the person once when a newer release of the VAKYN skills is out.

GET /v1/models (free, no key) returns `skills.latest` and the update commands. Prints one line when this copy
is older, and nothing otherwise; never fails the caller (no network, a server without the field).
Base URL from VAKYN_BASE_URL, default https://api.vakyn.com.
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


def main():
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
