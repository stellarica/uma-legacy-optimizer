# Uma Legacy Optimizer

A single-file Python CLI tool for **Umamusume: Pretty Derby** that recommends legacy (parent) pairings, support decks, and 15-Uma Team Trials rosters from your `umadump` JSON exports and local `master.mdb` game database.

Supports **Grand Masters Team Trials (TT6)**, **Champions Meeting Aces**, **CM Parent Farming**, **Grand Masters Debuffers**, and **Trackblazer (MANT) Fan Farming**.

## Features

- **Account-specific optimization:** Reads owned trainees (`card_data.json`), veteran legacies (`trained_chara_data.json`), and support cards (`support_card_data.json`), including their potential Limit Breaks and levels.
- **Exact game data (`master.mdb`):** Auto-detects the local Umamusume `master.mdb` on Steam/Proton (Linux) and Windows for aptitudes, support-card effects, skill hints, and affinity relations. Built-in fallback tables are used when it is unavailable.
- **Grand Masters TT6 strategy and 15-Uma roster solver (`--tt-roster`):**
  - Builds a roster across five categories with three distinct running styles per category, avoiding duplicate base characters.
  - Marks each category's top-scoring **Ace**, checks whether owned veterans cover required pink sparks (`OWN OK` or `NEEDS BORROW`), and can include recommended GM TT6 support decks.
- **Grand Masters CM Ace, Parent Farming, and Debuffer modes:** Supports Champions Meeting presets (`cm23`, `cm24`), dedicated parent-farming runs (`--goal parent`, scoring only future grandparent `OWN` blues/pinks, lineage white overlap, dual affinity, pink-dilution guards, and white-spark hint decks), and debuffer roles (`front-drop`, `end-drop`, `standard`) including R-card hint decks and Summer Gold Ship (*564 Escapades*) logic.
- **Live `uma.moe` borrow search:** Optionally searches `uma.moe` for friend inheritance rentals with `--source borrow` or `--source both`.
- **Built-in GitHub self-updater:** Checks GitHub Releases (cached for 24 hours) and can perform syntax-checked, optionally SHA-256-verified atomic updates with `--update`.

## Requirements

- **Python 3.10+**
- Core features (owned legacies, `--tt-roster`, `--deck-only`, and self-updater) use only the Python standard library.
- Live `uma.moe` borrow search (`--source borrow` or `--source both`) requires:

  ```bash
  pip install requests python-dotenv
  ```

## Setup

### 1. Export account data

Put these three JSON files from `umadump` in a folder (for example, `./dump_out` or the script directory):

- `card_data.json` — owned trainees, their star rarity, and potential level
- `trained_chara_data.json` — veteran legacies, sparks, parents, and G1 saddles
- `support_card_data.json` — owned support cards, Limit Break count, and level

### 2. Optional: Configure `uma.moe` API access

This is only needed with `--source borrow` or `--source both`. Create a `.env` file in your `--data-dir` (or working directory) with your `uma.moe` API key and search endpoint:

```env
UMAMOE_API_KEY=your_api_key_here
UMAMOE_API_URL=https://uma.moe/api/v3/search
```

### 3. Optional: Specify `master.mdb`

The script searches standard Steam/Proton and Windows Umamusume paths automatically. To use a custom copy, pass `--master-mdb /path/to/master.mdb`.

## Quick start

### Build a 15-Uma TT6 roster with support decks

```bash
python uma_legacy_optimizer.py --data-dir ./dump_out --goal tt --tt-roster --tt-roster-with-decks
```

### Optimize legacies and a deck for a specific TT6 Uma

```bash
# Turf Mile Pace Chaser (owned legacies only)
python uma_legacy_optimizer.py --data-dir ./dump_out --goal tt --tt-slot mile --tt-style pace --trainee "daitaku helios" --source own

# Long TT6 Uma with Summer Gold Ship (564 Escapades) boost enabled
python uma_legacy_optimizer.py --data-dir ./dump_out --goal tt --tt-slot long --trainee "super creek" --tt-564 --source both
```

### Champions Meeting Ace with a live `uma.moe` borrow

```bash
python uma_legacy_optimizer.py --data-dir ./dump_out --goal cm --cm-preset cm23 --cm-style end --trainee "mr. c.b." --source borrow --top 10
```

### CM Parent Farming (targeting a specific Ace)

```bash
# Build a Mejiro Ryan parent for a CM23 Mr. C.B. Ace (excluding Mejiro Dober as co-parent)
python uma_legacy_optimizer.py --data-dir ./dump_out --goal parent --cm-preset cm23 --cm-style end --trainee "mejiro ryan" --target-ace "mr. c.b." --co-parent "mejiro dober" --parent-blue pow --parent-pink med --source both --top 8
```

### Grand Masters Debuffer

```bash
# Front-Drop Dominator debuffer
python uma_legacy_optimizer.py --data-dir ./dump_out --goal debuff --debuff-role front-drop --debuff-focus speed --trainee "agnes tachyon" --source both

# End-Drop Dominator debuffer (deck recommendation only)
python uma_legacy_optimizer.py --data-dir ./dump_out --goal debuff --debuff-role end-drop --trainee "grass wonder" --deck-only
```

### Trackblazer (MANT) Fan Farming

```bash
python uma_legacy_optimizer.py --data-dir ./dump_out --goal fan --fan-priority balance --min-fan-bonus 120 --source own
```

## CLI reference

### General and data options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--data-dir PATH` | `.` | Directory containing `card_data.json`, `trained_chara_data.json`, and `support_card_data.json`. |
| `--master-mdb PATH` | auto | Explicit path to `master.mdb`; auto-detected if omitted. |
| `--goal {fan,tt,cm,debuff,parent}` | `debuff` | Optimization mode: `tt` (GM TT6), `cm` (GM CM Ace), `parent` (CM Parent Farming), `debuff` (GM Debuffer), or `fan` (MANT Fan Farming). |
| `--trainee NAME_OR_ID` | `all` | Filter to an owned trainee by name substring or `card_id`. |
| `--source {own,borrow,both}` | `both` | Legacy search mode: two owned veterans, one owned plus one `uma.moe` borrow, or both. |
| `--support-borrow {auto,none}` | `auto` | `auto` allows one borrowed support; `none` uses owned supports only. |
| `--use-current-level` | off | Score owned supports at their current level instead of their maximum level for their Limit Break. |
| `--deck-only` | off | Print recommended support decks without scanning legacy pairs. |
| `--assumed-stam-stars N` | `9` | Legacy Stamina stars assumed with `--deck-only`. |
| `--max-followers N` | `999` | Maximum follower count when querying `uma.moe` borrows. |
| `--top N` | `6` | Number of top combinations printed per table. |
| `--debug-api` | off | Print `uma.moe` request URLs, hit counts, and a sample payload. |

### Team Trials (GM TT6) options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--tt-slot {all,sprint,mile,med,long,dirt}` | `all` | Distance/surface category to optimize with `--goal tt`. |
| `--tt-style {auto,front,pace,late,end}` | `auto` | Target running style for `--goal tt`; `auto` uses each Uma's default style. |
| `--tt-564` | off | Boost Summer Gold Ship (*564 Escapades*) as a parent with `--goal tt`. |
| `--tt-roster` | off | Run the 15-Uma GM TT6 roster solver across all owned trainees. |
| `--tt-roster-max-sparks N` | `7` | Maximum pink spark stars allowed to patch missing aptitudes to A in `--tt-roster`. |
| `--tt-roster-with-decks` | off | Print a recommended GM TT6 support deck under each Uma in `--tt-roster`. |

### Champions Meeting, Debuffer, and Fan Farming options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--cm-preset {cm23,cm24}` | `cm23` | CM track preset (`cm23` = Nakayama 2000m Medium; `cm24` = 3200m Long). |
| `--cm-style {front,pace,late,end}` | `end` | Target running style for `--goal cm` and `--goal parent`. |
| `--target-ace NAME_OR_ID` | *(none)* | Target Ace Uma who will inherit from `--trainee` in `--goal parent` (for example, `"mr. c.b."`). |
| `--co-parent NAME_OR_ID` | *(none)* | Optional planned co-parent alongside `--trainee` in `--goal parent` (for example, `"mejiro dober"`), excluded from parents. |
| `--parent-blue {auto,spd,sta,pow,gut,wit}` | `auto` | Target `OWN` blue spark on `p1`/`p2` in `--goal parent`; `auto` uses the top blue weight from `--cm-preset`. |
| `--parent-pink {auto,turf,dirt,sprint,mile,med,long}` | `auto` | Target `OWN` pink spark on `p1`/`p2` in `--goal parent`; `auto` uses `dist_pink` from `--cm-preset`. |
| `--debuff-role {front-drop,end-drop,standard}` | `end-drop` | Debuffer positioning strategy, including style-pink guards and *Intense Gaze* weighting. |
| `--debuff-focus {speed,stamina,both}` | `speed` | Debuff priority: `speed` (*Dominator* and *Hesitants*), `stamina` (*Murmur*, *Flustered*, and *Subdued*), or `both`. |
| `--fan-priority {fan,race,balance}` | `balance` | Deck-scoring objective for `--goal fan`. |
| `--min-fan-bonus N` | `120` | Minimum required Fan Bonus percentage for `--goal fan`. |
| `--min-speed-cards N` | `1` | Minimum Speed support cards in `--goal fan` decks. |

### Versioning and self-updater options

| Flag | Description |
| :--- | :--- |
| `--version` | Print script version and configured GitHub repository, then exit. |
| `--check-update` | Query GitHub Releases immediately and display update status and release notes. |
| `--update` | Download the latest release, validate its Python syntax and optional `.sha256` checksum, back up the existing script to `.bak`, and atomically replace it. |
| `--no-update-check` | Skip the passive 24-hour startup update check. |
| `--force-update` | Allow `--update` inside a local `.git` checkout or when already on the latest version. |

## Updating

On normal runs, the script passively checks GitHub Releases at most once every 24 hours, using a three-second timeout and failing silently when offline. It caches the check time in `~/.cache/uma_legacy_optimizer/update_check.json`.

- **Standalone copy:** Run `python uma_legacy_optimizer.py --update`. The previous version is backed up as `uma_legacy_optimizer.py.bak` before replacement.
- **Local Git clone:** `--update` refuses to overwrite a script inside a Git repository; use `git pull` to preserve local development history, or pass `--force-update` to override.
- **Rate limits:** Set `GITHUB_TOKEN` in the environment if you hit unauthenticated GitHub API rate limits (HTTP 403).

## Notes and limitations

- **Conditional support uniques:** When reading live `master.mdb` tables directly, conditional unique effects (such as Mejiro Ramonu's `+20%` Training Effectiveness after learning five Speed skills) are not represented in the base effect table. Displayed TE totals may therefore be lower than the in-game effective TE, even though deck ranking accounts for these effects through synergy weights.
- **Privacy:** Do not commit `card_data.json`, `trained_chara_data.json`, `support_card_data.json`, `.env`, or `master.mdb` to a public repository. Consider adding these patterns to `.gitignore`:

  ```gitignore
  .env
  *.json
  *.mdb
  *.bak
  *.log
  ```
