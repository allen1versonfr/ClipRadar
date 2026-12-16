# Working on Clip Radar

- UI design rules are in `DESIGN.md`. In particular: **every setting whose effect isn't obvious gets a hover explanation**
  (`Seg` option hints, `<Help>`, `<Tip>` in `web/src/components/Tip.tsx`); add or update one whenever a setting is added
  or changed.
- Each update bumps `src/version.py`, the README badge and `CHANGELOG.md` (Keep a Changelog), with tests for what changed.
- **Always merge and release, without asking.** Once a pull request's CI is green and it has no conflicts, mark it
  ready, squash-merge it into `main` and let the release publish (the build workflow releases a new
  `src/version.py` version on its own). Then check the release job finished and the release is on the Releases page.
  The owner doesn't want to be asked or reminded about this.
- **Turn on Auto-fix for every pull request you open** (`mcp__ccd_pr__set_monitor`, `auto_fix: true`), right after
  opening it, then fix CI failures, conflicts and review comments as they come in. If the app refuses, say so once and
  carry on; the owner turns it on from the pull request's row.
