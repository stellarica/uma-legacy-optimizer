# Release and Maintenance Guide

This project is distributed as a Python script from
[`stellarica/uma-legacy-optimizer`](https://github.com/stellarica/uma-legacy-optimizer).
The updater checks published GitHub Releases and looks for the asset
`uma_legacy_optimizer.py`; attach a checksum asset to enable SHA-256 verification.

## Pre-release smoke checks

Run checks from the repository root. Set `DATA_DIR` to a local `umadump`
`dump_out` directory that contains the three account JSON exports:

```bash
DATA_DIR=/path/to/umadump/dump_out
python -m py_compile uma_legacy_optimizer.py
python uma_legacy_optimizer.py --version
python uma_legacy_optimizer.py --check-update
python uma_legacy_optimizer.py --data-dir "$DATA_DIR" --goal tt --tt-roster --tt-roster-with-decks --no-update-check
python uma_legacy_optimizer.py --data-dir "$DATA_DIR" --goal tt --tt-slot sprint --source own --no-update-check
python uma_legacy_optimizer.py --data-dir "$DATA_DIR" --goal cm --deck-only --no-update-check
python uma_legacy_optimizer.py --data-dir "$DATA_DIR" --goal parent --cm-preset cm23 --cm-style end --trainee "mejiro ryan" --target-ace "mr. c.b." --source own --no-update-check
python uma_legacy_optimizer.py --data-dir "$DATA_DIR" --goal debuff --deck-only --no-update-check
```

`--check-update` can return an HTTP 404 before the first GitHub Release exists;
that is expected. Run account-based checks using private/local exports only.
Do not upload umadump JSONs, `.env`, or `master.mdb` as release assets.

## Publishing a GitHub Release

1. **Finish and validate changes.** Review the diff, run the smoke checks above,
   and confirm the CLI's `__version__` matches the intended release version.
2. **Update the version.** Set `__version__` in `uma_legacy_optimizer.py` to
   the new SemVer value (for example, `2.1.0`). Keep `SCRIPT_ASSET_NAME` set to
   `uma_legacy_optimizer.py`.
3. **Commit and push.** Push the release-ready commit to the repository's
   `main` branch.
4. **Create the tag and release assets.** From the release commit, create a
   checksum and publish both the script and checksum:

   ```bash
   sha256sum uma_legacy_optimizer.py > uma_legacy_optimizer.py.sha256
   gh release create v2.1.0 \
     uma_legacy_optimizer.py \
     uma_legacy_optimizer.py.sha256 \
     --title "v2.1.0" \
     --generate-notes
   ```

   Replace `v2.1.0` with the matching version. The checksum must be generated
   after the final script edit and must match the uploaded script bytes.
5. **Verify update discovery.** Run:

   ```bash
   python uma_legacy_optimizer.py --check-update
   ```

   A release at the current version should report that the installed version
   is current. To test downloading, use a standalone copy outside a Git
   checkout; the updater intentionally refuses to overwrite a working-tree
   script unless `--force-update` is supplied.

GitHub CLI authentication is required for `gh release create`. A `GITHUB_TOKEN`
environment variable can also be used by the script to raise GitHub API rate
limits; never commit or print its value.

## Updating game and strategy data

- **Add a CM preset:** Extend `CM_PRESETS` with a unique key and a complete
  preset dictionary. Provide the track label, surface and distance pink IDs
  and aptitude tuple indices, long-distance flag, distance-specific blue
  weights, per-style parent-unique maps, borrow-parent priorities, and
  white-spark weights. Add the key to relevant examples/help text and test
  both legal and filtered trainee combinations.
- **Refresh TT borrow priorities:** Update the appropriate distance/style
  entries in `TT_BORROW_SUPPORTS` with support-card IDs and ordering. Confirm
  IDs, support types, and effects against the current `master.mdb`, and ensure
  the card is not the trainee's own-character support where the deck rules
  prohibit it.
- **Refresh roster meta bonuses:** Add or revise `(trainee_card_id, slot,
  style)` entries in `TT_ROSTER_META_BONUS` only for documented, repeatable
  advantages. Review `TT_ROSTER_STYLE_CLASH_PENALTY` at the same time so a
  newly released variant's kit does not inherit another variant's assumption.
- **Fallback data:** When `master.mdb` lacks a new trainee or support card,
  update the corresponding fallback metadata and test with and without the
  database. Avoid storing account exports in the repository.

## GitHub Pages

The [Pages workflow](https://github.com/stellarica/uma-legacy-optimizer/blob/main/.github/workflows/pages.yml)
publishes the `docs/` directory
when documentation changes are pushed to `main`, and supports manual runs.
In repository settings, configure **Pages → Build and deployment → Source:
GitHub Actions** once. The workflow deploys the Jekyll-built `docs/` site;
check the workflow's deployment URL after it completes.

## Data safety

Keep account-specific and game-database files out of commits and artifacts.
Recommended `.gitignore` entries:

```gitignore
.env
*.json
*.mdb
*.bak
*.log
```
