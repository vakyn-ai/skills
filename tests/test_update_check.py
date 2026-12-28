"""The skills' update check: a notice for an older copy, silence otherwise."""

import importlib.util
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("update_check", ROOT / "skills/vakyn-get-started/examples/update_check.py")
update_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update_check)


def models(latest):
    return {"models": [], "skills": {"latest": latest, "update": "claude plugin update vakyn@vakyn-ai",
                                     "update_other_agents": "npx skills update -y"}}


class UpdateCheck(unittest.TestCase):
    def test_version_matches_the_plugin(self):
        plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
        self.assertEqual(update_check.VERSION, plugin["version"])

    def test_older_copy_gets_one_line_with_both_commands(self):
        notice = update_check.update_notice(models("0.10.0"), "0.9.0", kind="unknown")
        self.assertIn("0.10.0", notice)
        self.assertIn("claude plugin update vakyn@vakyn-ai", notice)
        self.assertIn("npx skills update -y", notice)
        self.assertLess(notice.index("npx skills"), notice.index("claude plugin"), "npx comes first")
        self.assertNotIn("\n", notice)

    def test_each_install_gets_its_own_command(self):
        npx = update_check.update_notice(models("0.10.0"), "0.9.0", kind="npx")
        self.assertIn("npx skills update -y", npx)
        self.assertNotIn("claude plugin", npx)
        plugin = update_check.update_notice(models("0.10.0"), "0.9.0", kind="plugin")
        self.assertIn("claude plugin update vakyn@vakyn-ai", plugin)
        self.assertNotIn("npx", plugin)

    def test_npx_ignores_the_move_text_kept_for_old_copies(self):
        m = models("0.12.0")
        m["skills"]["update_other_agents"] = "npx skills remove batch ... && npx skills add vakyn-ai/skills --skill '*' -y"
        notice = update_check.update_notice(m, "0.11.0", kind="npx")
        self.assertIn("`npx skills update -y`", notice)
        self.assertNotIn("remove", notice)
        m["skills"]["update_npx"] = "npx skills update -p -y"
        self.assertIn("`npx skills update -p -y`", update_check.update_notice(m, "0.11.0", kind="npx"))

    def test_install_kind_from_the_path(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            plugin = d / ".claude/plugins/cache/vakyn-ai/vakyn/0.10.1/skills/vakyn-get-started/examples/update_check.py"
            npx = d / "proj/.agents/skills/vakyn-get-started/examples/update_check.py"
            link = d / "proj/.claude/skills/vakyn-get-started"
            for f in (plugin, npx):
                f.parent.mkdir(parents=True)
                f.write_text("")
            (d / ".claude/plugins/cache/vakyn-ai/vakyn/0.10.1/.claude-plugin").mkdir()
            (d / ".claude/plugins/cache/vakyn-ai/vakyn/0.10.1/.claude-plugin/plugin.json").write_text("{}")
            link.parent.mkdir(parents=True)
            link.symlink_to(npx.parent.parent)
            self.assertEqual(update_check.install_kind(plugin), "plugin")
            self.assertEqual(update_check.install_kind(npx), "npx")
            self.assertEqual(update_check.install_kind(link / "examples/update_check.py"), "npx")
        self.assertEqual(update_check.install_kind(), "unknown")  # this clone

    def test_same_or_newer_copy_stays_quiet(self):
        self.assertIsNone(update_check.update_notice(models("0.9.0"), "0.9.0"))
        self.assertIsNone(update_check.update_notice(models("0.8.1"), "0.9.0"))

    def test_missing_or_odd_field_stays_quiet(self):
        self.assertIsNone(update_check.update_notice({"models": []}, "0.9.0"))
        self.assertIsNone(update_check.update_notice(models("next"), "0.9.0"))
        self.assertIsNone(update_check.update_notice(None, "0.9.0"))


if __name__ == "__main__":
    unittest.main()


class OldFolders(unittest.TestCase):
    """0.11.0 names only the old short-name folders that are ours: by lock source or content, never by name."""

    def _install(self, root, old):
        skills = root / "proj" / ".agents" / "skills"
        script = skills / "vakyn-get-started" / "examples" / "update_check.py"
        script.parent.mkdir(parents=True)
        script.write_text((ROOT / "skills/vakyn-get-started/examples/update_check.py").read_text())
        lock = {}
        for name, (heading, source) in old.items():
            (skills / name).mkdir()
            (skills / name / "SKILL.md").write_text(f'---\nname: {name}\ndescription: "x"\n---\n\n{heading}\n')
            if source:
                lock[name] = {"source": source, "sourceType": "github"}
        (root / "proj" / "skills-lock.json").write_text(json.dumps({"version": 1, "skills": lock}))
        return script

    def test_ours_listed_others_left_out(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            script = self._install(pathlib.Path(d), {
                "check": ("# VAKYN check: test on your data", "vakyn-ai/skills"),
                "share": ("# VAKYN share: a short link", None),               # no lock entry: by content
                "distill": ("# Distill", "0x4139/praxis"),                     # another repo's distill
                "research": ("# Research notes", None),                       # same name, not ours
                "batch": ("# VAKYN batch: run a file", "someone/else"),       # lock says not ours, content does
            })
            names, is_global = update_check.old_folders(script)
            self.assertEqual(names, ["batch", "check", "share"])
            self.assertFalse(is_global)
            notice = update_check.old_folders_notice(script)
            self.assertIn("`npx skills remove batch check share -y`", notice)
            self.assertNotIn("distill", notice)
            self.assertNotIn("research", notice)

    def test_nothing_old_prints_nothing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            script = self._install(pathlib.Path(d), {"distill": ("# Distill", "0x4139/praxis")})
            self.assertEqual(update_check.old_folders(script), ([], False))
            self.assertIsNone(update_check.old_folders_notice(script))

    def test_a_clone_or_plugin_is_not_scanned(self):
        self.assertEqual(update_check.old_folders(), ([], False))  # this repository
