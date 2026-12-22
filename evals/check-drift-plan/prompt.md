---
tags: [check]
runs: 1
max_turns: 20
allowed_tools: [Bash, Read, Write, Edit, Glob, Grep, Skill]
---

Our app calls VAKYN Cloud with `vakyn-latest` today. We want to pin `vakyn-2` in production and
only move to a newer version once we know what it changes. The app asks three questions per
support ticket (team, urgency, wants_refund) and acts on its own at confidence 0.8 and above. Our
developers also reword those questions in pull requests now and then, and nobody checks what that
does. How do we make sure a version move, and future question edits, don't silently change the
answers? We use GitHub Actions. Give me the plan, and save the CI workflow as `vakyn-drift.yml`
in this folder.
