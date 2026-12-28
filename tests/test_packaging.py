"""Layout checks for installing the skills outside Claude Code.

`npx skills add` (vercel-labs/skills) copies each `skills/<name>/` folder into the agent's skill
folder (`.agents/skills/<name>/`, read by most coding agents). These checks guard what that
installer and the Agent Skills format (agentskills.io) need:

- every skill folder has a SKILL.md whose frontmatter parses as strict YAML, with `name` equal to
  the folder name and a `description` of at most 1024 characters;
- names are unique and follow the format (lowercase letters, digits, single hyphens);
- links that leave a skill folder land in another skill folder, never elsewhere in the repo,
  so they still resolve when the skills are installed side by side;
- nothing the installer drops (`metadata.json`, `__pycache__`) is linked to, and no symlinks.

Run with `make test`.
"""

import json
import os
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"
SKILLS = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir() and p.name != "__pycache__")

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
DROPPED_FILES = {"metadata.json"}
DROPPED_DIRS = {"__pycache__", "__pypackages__", ".git"}

# Skills whose frontmatter strict YAML parsers reject today. The installer skips them with
# "YAML parse error". Fix: put the description in double quotes. Then remove the name here.
KNOWN_UNQUOTED = set()


def raw_frontmatter(path):
    text = path.read_text()
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    return None if end == -1 else text[4:end]


def yaml_problems(block):
    """Strict-YAML problems in a flat `key: value` frontmatter block (stdlib only).

    Covers what trips js-yaml / PyYAML in practice: ': ' or ' #' inside a plain scalar, a plain
    scalar starting with an indicator, a double-quoted value that is not valid, a duplicate key.
    """
    problems, seen = [], set()
    for n, line in enumerate(block.splitlines(), 1):
        if not line.strip() or line.startswith((" ", "\t", "#")):
            continue  # nested values (metadata:) and comments are left to the full parser
        if ":" not in line:
            problems.append(f"line {n}: not a key: value pair")
            continue
        key, value = line.split(":", 1)
        if key in seen:
            problems.append(f"line {n}: duplicate key {key!r}")
        seen.add(key)
        value = value.strip()
        if not value:
            continue
        if value.startswith('"'):
            try:
                json.loads(value)
            except ValueError:
                problems.append(f"line {n}: {key} is not a valid double-quoted string")
        elif value.startswith("'"):
            if not (value.endswith("'") and len(value) > 1):
                problems.append(f"line {n}: {key} has an unclosed single quote")
        else:
            if value[0] in "-?:,[]{}#&*!|>%@`":
                problems.append(f"line {n}: {key} starts with YAML indicator {value[0]!r}; quote it")
            if ": " in value or value.endswith(":"):
                problems.append(f"line {n}: {key} contains ': '; quote it")
            if " #" in value:
                problems.append(f"line {n}: {key} contains ' #' (a YAML comment); quote it")
    return problems


def parse(block):
    """Frontmatter as a dict: PyYAML when installed, else the flat parser."""
    try:
        import yaml  # optional; CI runs stdlib only
    except ImportError:
        fm = {}
        for line in block.splitlines():
            if ":" in line and not line.startswith((" ", "\t")):
                k, v = line.split(":", 1)
                v = v.strip()
                fm[k.strip()] = json.loads(v) if v.startswith('"') else v.strip("'")
        return fm
    return yaml.safe_load(block)


class Frontmatter(unittest.TestCase):
    def test_strict_yaml(self):
        for d in SKILLS:
            if d.name in KNOWN_UNQUOTED:
                continue
            with self.subTest(skill=d.name):
                self.assertTrue((d / "SKILL.md").is_file(), "missing SKILL.md")
                block = raw_frontmatter(d / "SKILL.md")
                self.assertIsNotNone(block, "missing frontmatter")
                self.assertEqual(yaml_problems(block), [])

    def test_known_unquoted_still_listed(self):
        # When a listed skill is fixed, drop it from KNOWN_UNQUOTED so the strict check covers it.
        for name in sorted(KNOWN_UNQUOTED):
            d = SKILLS_DIR / name
            if not (d / "SKILL.md").exists():
                continue
            with self.subTest(skill=name):
                self.assertNotEqual(yaml_problems(raw_frontmatter(d / "SKILL.md")), [],
                                    f"{name} parses cleanly now: remove it from KNOWN_UNQUOTED")

    def test_name_and_description(self):
        names = []
        for d in SKILLS:
            with self.subTest(skill=d.name):
                f = d / "SKILL.md"
                self.assertTrue(f.is_file(), "missing SKILL.md")
                if d.name in KNOWN_UNQUOTED:
                    fm = {k.strip(): v.strip() for k, v in
                          (l.split(":", 1) for l in raw_frontmatter(f).splitlines() if ":" in l)}
                else:
                    fm = parse(raw_frontmatter(f))
                self.assertIsInstance(fm, dict)
                name, desc = fm.get("name"), fm.get("description")
                self.assertEqual(name, d.name, "name must equal the folder name")
                self.assertRegex(name, NAME_RE)
                self.assertLessEqual(len(name), 64)
                self.assertIsInstance(desc, str)
                self.assertTrue(0 < len(desc) <= 1024, f"description is {len(desc)} characters")
                names.append(name)
        self.assertEqual(len(names), len(set(names)), "skill names must be unique")


class InstalledLayout(unittest.TestCase):
    def test_links_stay_inside_installed_skills(self):
        skill_names = {d.name for d in SKILLS}
        for f in SKILLS_DIR.glob("*/**/*.md"):
            if DROPPED_DIRS & set(f.relative_to(SKILLS_DIR).parts):
                continue
            own = f.relative_to(SKILLS_DIR).parts[0]
            for target in LINK_RE.findall(f.read_text()):
                if re.match(r"^[a-z]+:", target) or target.startswith("/"):
                    continue
                resolved = pathlib.Path(os.path.normpath(f.parent / target))
                with self.subTest(file=str(f.relative_to(ROOT)), link=target):
                    self.assertTrue(resolved.is_relative_to(SKILLS_DIR),
                                    "link leaves skills/; the installer copies only skill folders")
                    parts = resolved.relative_to(SKILLS_DIR).parts
                    self.assertTrue(parts, "link points at skills/ itself")
                    if parts[0] != own:
                        self.assertIn(parts[0], skill_names, "link to a folder that is not a skill")
                        self.assertTrue((SKILLS_DIR / parts[0] / "SKILL.md").is_file(),
                                        "linked skill has no SKILL.md")
                    self.assertTrue(resolved.exists(), "broken link")
                    self.assertFalse(DROPPED_FILES & {resolved.name}, "the installer drops this file")
                    self.assertFalse(DROPPED_DIRS & set(parts), "the installer drops this folder")

    def test_no_symlinks_or_dropped_files(self):
        for p in SKILLS_DIR.rglob("*"):
            if DROPPED_DIRS & set(p.relative_to(SKILLS_DIR).parts):
                continue
            with self.subTest(path=str(p.relative_to(ROOT))):
                self.assertFalse(p.is_symlink(), "symlinks do not survive copy installs")
                self.assertNotIn(p.name, DROPPED_FILES, "the installer skips this file")


if __name__ == "__main__":
    unittest.main()


INSTALL_TEXT = [ROOT / "README.md", ROOT / "docs" / "install-other-agents.md"]


class InstallText(unittest.TestCase):
    """npx first, for any coding agent (owner, 2026-12-28); the plugin files stay for people who have it."""

    def test_readme_leads_with_npx_for_any_agent(self):
        readme = (ROOT / "README.md").read_text()
        install = readme.split("## Install", 1)[1].split("\n## ", 1)[0]
        first = re.search(r"```bash\n(.+?)\n", install).group(1)
        self.assertEqual(first, "npx skills add vakyn-ai/skills --skill '*'")
        self.assertIn("For any coding agent", readme.split("## ", 1)[0])
        self.assertIn('alt="VAKYN skills for any coding agent"', readme)

    def test_every_add_command_installs_all_skills(self):
        # The skills link to each other, so a partial install has broken links.
        for f in INSTALL_TEXT:
            for m in re.finditer(r"npx skills add [^\n`]+", f.read_text()):
                with self.subTest(file=f.name, command=m.group(0)):
                    self.assertIn("--skill '*'", m.group(0))

    def test_no_plugin_only_instructions(self):
        files = [*INSTALL_TEXT, *SKILLS_DIR.rglob("*.md"), *SKILLS_DIR.rglob("*.py")]
        for f in files:
            if "__pycache__" in f.parts:
                continue
            text = f.read_text()
            for m in re.finditer(r"/vakyn:[a-z-]+|CLAUDE_PLUGIN_ROOT|claude plugin (install|marketplace add)|/reload-plugins", text):
                line = text.count("\n", 0, m.start()) + 1
                self.fail(f"{f.relative_to(ROOT)}:{line}: '{m.group(0)}': use the npx install and plain skill names")

    def test_plugin_files_stay_valid_for_existing_users(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
        self.assertEqual(plugin["name"], "vakyn")
        self.assertEqual([p["name"] for p in market["plugins"]], ["vakyn"])
        self.assertNotIn("Claude Code skills", market["description"])


@unittest.skipUnless(os.environ.get("VAKYN_NPX_INSTALL") == "1", "set VAKYN_NPX_INSTALL=1 (needs npx and the npm registry)")
class RealInstall(unittest.TestCase):
    """`npx skills add <this folder> --skill '*' -y` into an empty project with a temporary HOME and
    XDG folders, next to another repository's skill named distill."""

    def test_install_from_this_folder(self):
        import shutil
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            home, proj = pathlib.Path(d, "home"), pathlib.Path(d, "proj")
            home.mkdir()
            proj.mkdir()
            # HOME alone is not enough: the skills CLI keeps its global lock under XDG_STATE_HOME.
            env = {"PATH": os.environ["PATH"], "HOME": str(home), "DISABLE_TELEMETRY": "1",
                   **{f"XDG_{k}_HOME": str(home / sub) for k, sub in
                      (("STATE", ".local/state"), ("CONFIG", ".config"), ("DATA", ".local/share"), ("CACHE", ".cache"))}}
            version = os.environ.get("SKILLS_CLI", "skills@1.12.2")
            r = subprocess.run(["npx", "-y", version, "add", str(ROOT), "--skill", "*", "-y"],
                               cwd=proj, env=env, capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
            installed = proj / ".agents" / "skills"
            self.assertEqual(sorted(p.name for p in installed.iterdir()), [p.name for p in SKILLS])
            other = pathlib.Path(d, "other", "skills", "distill")
            other.mkdir(parents=True)
            (other / "SKILL.md").write_text('---\nname: distill\ndescription: "Another repository\'s skill."\n---\n')
            r = subprocess.run(["npx", "-y", version, "add", str(other.parent.parent), "--skill", "*", "-y"],
                               cwd=proj, env=env, capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
            self.assertTrue((installed / "distill" / "SKILL.md").exists())
            self.assertIn("name: vakyn-distill", (installed / "vakyn-distill" / "SKILL.md").read_text())
            self.assertTrue((proj / "skills-lock.json").exists())
            # Links between skills resolve in the installed copy.
            for md in installed.rglob("*.md"):
                for m in LINK_RE.finditer(md.read_text()):
                    target = m.group(1)
                    if "://" in target or target.startswith("mailto:"):
                        continue
                    with self.subTest(file=str(md.relative_to(installed)), link=target):
                        self.assertTrue((md.parent / target).exists())
            # The installed update check knows it came from npx.
            uc = installed / "vakyn-get-started" / "examples" / "update_check.py"
            out = subprocess.run(["python3", "-c", "import runpy,sys; m=runpy.run_path(sys.argv[1]); print(m['install_kind'](sys.argv[1]))", str(uc)],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(out.stdout.strip(), "npx", out.stderr)
            shutil.rmtree(home, ignore_errors=True)


OLD_NAMES = ["batch", "cascade", "check", "convert", "distill", "get-started", "judge", "migrate", "optimize",
             "questions", "research", "share", "train-request", "workflow"]
OLD_ALT = "|".join(sorted(OLD_NAMES, key=len, reverse=True))


class SkillNames(unittest.TestCase):
    """Every skill is vakyn-<name> (0.11.0), so it does not replace another repository's skill of the same
    name in a shared .agents/skills/ folder."""

    def test_every_skill_has_the_prefix_and_matching_name(self):
        self.assertEqual(sorted(p.name for p in SKILLS), sorted(f"vakyn-{n}" for n in OLD_NAMES))
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                self.assertEqual(parse(raw_frontmatter(skill / "SKILL.md"))["name"], skill.name)

    def test_no_old_bare_name_where_a_skill_is_meant(self):
        # Words in sentences ("check the log") are fine. Not fine: an old folder in a path, `name` in
        # backticks as a skill, "the `name` skill", or "...: name." in a description.
        path = re.compile(rf"(?<![\w-])(?:skills/|\.\./)({OLD_ALT})(?=[/)#\s`'\"]|$)")
        ticked = re.compile(rf"`({OLD_ALT})`")
        desc = re.compile(rf": ({OLD_ALT})( first)?[.;,]")
        # `questions` as the request field, `check`/`cascade` as cascade step and mode values.
        value = re.compile(r"`state`|object|\bfield|hash of the question|^\| `check` \||`side_by_side`|time per step")
        files = [ROOT / "README.md", ROOT / "docs" / "install-other-agents.md", ROOT / "Makefile",
                 *(p for p in SKILLS_DIR.rglob("*") if p.suffix in (".md", ".py", ".ts", ".go", ".rs", ".sh"))]
        for f in files:
            if "__pycache__" in f.parts:
                continue
            for i, line in enumerate(f.read_text().splitlines(), 1):
                where = f"{f.relative_to(ROOT)}:{i}"
                # The move from the old names (README, cloud.md, update_check.py) names them on purpose.
                if "is now `vakyn-" in line or "short-name" in line or "short names" in line or f.name == "update_check.py":
                    continue  # the move-over command names the old folders on purpose
                for m in path.finditer(line):
                    self.fail(f"{where}: old folder '{m.group(0)}'")
                if line.startswith("description:"):
                    for m in desc.finditer(line):
                        self.fail(f"{where}: description names '{m.group(1)}', not 'vakyn-{m.group(1)}'")
                for m in ticked.finditer(line):
                    if f.name in ("api.md", "checklist.md") and m.group(1) == "questions":
                        continue
                    if value.search(line):
                        continue
                    self.fail(f"{where}: `{m.group(1)}` names a skill; write `vakyn-{m.group(1)}`")


@unittest.skipUnless(os.environ.get("VAKYN_NPX_INSTALL") == "1", "set VAKYN_NPX_INSTALL=1 (needs npx and the npm registry)")
class RealMove(unittest.TestCase):
    """From the v0.10.1 tag to this folder: add first (removes nothing), then the check names only our old folders."""

    def _env(self, home):
        return {"PATH": os.environ["PATH"], "HOME": str(home), "DISABLE_TELEMETRY": "1",
                **{f"XDG_{k}_HOME": str(home / sub) for k, sub in
                   (("STATE", ".local/state"), ("CONFIG", ".config"), ("DATA", ".local/share"), ("CACHE", ".cache"))}}

    def _move(self, replace_distill):
        import subprocess
        import tempfile
        cli = ["npx", "-y", os.environ.get("SKILLS_CLI", "skills@1.12.2")]
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            home, proj, old = d / "home", d / "proj", d / "old"
            home.mkdir()
            proj.mkdir()
            env = self._env(home)
            subprocess.run(["git", "clone", "-q", "--no-local", "-b", "v0.10.1", str(ROOT), str(old)], check=True)
            run = lambda *a: subprocess.run([*cli, *a], cwd=proj, env=env, capture_output=True, text=True, timeout=300)  # noqa: E731
            self.assertEqual(run("add", str(old), "--skill", "*", "-y").returncode, 0)
            if replace_distill:
                other = d / "other" / "skills" / "distill"
                other.mkdir(parents=True)
                (other / "SKILL.md").write_text('---\nname: distill\ndescription: "Another repository\'s skill."\n---\n\n# Distill\n')
                self.assertEqual(run("add", str(other.parent.parent), "--skill", "*", "-y").returncode, 0)
            self.assertEqual(run("add", str(ROOT), "--skill", "*", "-y").returncode, 0)
            skills = proj / ".agents" / "skills"
            script = skills / "vakyn-get-started" / "examples" / "update_check.py"
            out = subprocess.run(["python3", "-c", "import runpy,sys; m=runpy.run_path(sys.argv[1]); print(m['old_folders_notice'](sys.argv[1]))",
                                  str(script)], env=env, capture_output=True, text=True, timeout=30).stdout
            cmd = re.search(r"`(npx skills remove [^`]+)`", out).group(1)
            listed = cmd.split()[3:-1]
            expected = sorted(n for n in OLD_NAMES if not (replace_distill and n == "distill"))
            self.assertEqual(sorted(listed), expected)
            self.assertEqual(run(*cmd.split()[2:]).returncode, 0)
            left = sorted(p.name for p in skills.iterdir())
            self.assertEqual([n for n in left if not n.startswith("vakyn-")], ["distill"] if replace_distill else [])
            if replace_distill:
                self.assertIn("Another repository", (skills / "distill" / "SKILL.md").read_text())
            self.assertEqual(len([n for n in left if n.startswith("vakyn-")]), 14)

    def test_all_fourteen_ours(self):
        self._move(replace_distill=False)

    def test_distill_replaced_by_another_repository(self):
        self._move(replace_distill=True)
