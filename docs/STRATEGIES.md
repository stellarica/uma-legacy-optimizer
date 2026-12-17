# Strategy and Scoring Reference

This guide describes the heuristic scoring implemented in
[`uma_legacy_optimizer.py`](https://github.com/stellarica/uma-legacy-optimizer/blob/main/uma_legacy_optimizer.py).
Scores rank candidate setups; they are not predictions of an in-game win rate. Constants and card
metadata are maintained near the scoring functions and the `CM_PRESETS`,
`TT_BORROW_SUPPORTS`, and `TT_ROSTER_META_BONUS` tables.

## GM TT6 (`--goal tt` and `--tt-roster`)

### Legacy-pair scoring

`--goal tt` first rejects parent pairs that cannot raise the selected surface,
distance, and (when explicitly selected) running-style aptitudes to A. Eligible
pairs are scored using distance-specific blue weights, pink aptitude stars,
matched white sparks, total white sparks, affinity/G1 saddles, growth, and
optionally the Summer Gold Ship (`--tt-564`) parent bonus.

| Category | Weighting |
| :--- | :--- |
| Blue sparks | Sprint: Speed 5.0, Power 3.8, Guts 2.2, Wit 1.8, Stamina 0.4 per star. Mile/Dirt: Speed 5.4, Power 3.2, Stamina 1.6, Wit 1.8, Guts 1.5. Medium: Speed 5.2, Power 2.8, Wit 1.8, Guts 1.4; Stamina is 3.4 per star through 6★, then 1.2. Long: Speed 5.0, Stamina 4.2, Power 2.2, Wit 1.8, Guts 1.2. |
| Pink sparks | Distance stars 3.5 each, surface stars 2.2, and the effective style stars 0.8. Aptitudes still have to pass the A-grade gate. |
| White sparks | Targeted, style-aware TT6 groups are scored with diminishing returns (at most six stars per group), plus 0.85 per total white spark. |
| Pair affinity | Base affinity, shared G1 saddles, or API affinity contribute to the final score. |
| Growth and unique | Growth weights vary by distance. With `--tt-564`, Summer Gold Ship as a parent adds 24 points. |

There is no hard Speed-star cap in this legacy-pair scorer. Medium-distance
Stamina has diminishing weight above 6★.

### 15-Uma roster (`--tt-roster`)

Each owned trainee is scored as a candidate for every category and style. A
candidate must be able to reach A in the category's surface aptitude, distance
aptitude, and selected style within `--tt-roster-max-sparks` (default 7).

The candidate score combines a base of 50, rarity points (rarities 1–5:
`-22, -12, 0, +10, +18`), +3 for each aptitude already A, a 1.45-point
penalty per required pink star, distance-specific growth weights, and
compatible innate gold-skill points. A gold skill gets full credit if the
trainee's talent meets its unlock rank, or 0.55× if it does not. The default
style adds 3 points; `TT_ROSTER_META_BONUS` and
`TT_ROSTER_STYLE_CLASH_PENALTY` add slot/style-specific adjustments.

The solver forms category trios with three distinct styles where feasible. A
trio score is the top candidate's score ×1.15 plus the other two scores, with a
small +2 bonus when the trio includes Front and Pace. If fewer than 15
distinct-style trios are available for a category, the fallback permits
repeated styles but penalizes each repeated-style deficit by 28 points. It then
uses a deterministic beam search (width 250), processing the most constrained
category first and forbidding duplicate base characters across all five
categories. The highest-scoring member of each category is marked Ace.

Pink spark source labels are a separate feasibility check against owned
veterans; they do not alter the roster candidate score.

### GM support deck templates

The TT6 deck recommender builds role templates and ranks legal six-card
combinations using GM card value, Training Effectiveness, Skill Pt Bonus, Race
Bonus, stat value, and TT-specific synergy. It avoids duplicate support-card
characters and may reserve one borrowed support when borrowing is enabled.

| Category | Main templates / special cases |
| :--- | :--- |
| Sprint, Mile, Dirt | `2 Spd / 1 Guts / 2 Wit / 1 Grp`, `2 Spd / 2 Guts / 1 Wit / 1 Grp` (Solo-Wit), and `1 Spd / 2 Guts / 2 Wit / 1 Grp` when the trainee has at least 15% Speed growth. |
| Medium | `2 Spd / 1 Guts / 2 Wit / 1 Grp`, Solo-Wit, `2 Spd / 1 Stam / 2 Wit / 1 Grp`, and a 1-Speed option at 15%+ Speed growth. The Stamina option is favored when legacy Stamina is low. |
| Long | `2 Spd / 1 Stam / 2 Wit / 1 Grp`, `1 Spd / 2 Stam / 2 Wit / 1 Grp`, or the Rice Shower Power template (`2 Spd / 1 Pow / 2 Wit / 1 Grp`). Power requires the Rice Shower Power support as the borrow. |
| Long dual-heal | For configured Umas such as base Super Creek, additional `2 Spd / 1 Guts / 2 Wit / 1 Grp` and Solo-Wit templates are considered. |

Solo-Wit templates require the designated high-value Wit support under the
scorer's rules. `TT_BORROW_SUPPORTS` supplies distance/style priorities; update
that table as support-card availability and strategy change.

## CM Ace (`--goal cm`)

`CM_PRESETS` defines each track's label, surface and distance aptitude
indices, distance type, blue weights, style-specific parent-unique weights,
borrow preferences, and white-spark weights. The current presets are:

| Preset | Track | Main blue priorities |
| :--- | :--- | :--- |
| `cm23` | Nakayama 2000m Medium Turf | Power 4.5, Stamina 4.0, Speed 2.8; Wit and Guts are lower-weighted. |
| `cm24` | Kyoto 3200m Long Turf | Stamina 5.0, Power 4.0, Speed 2.8; Wit and Guts are lower-weighted. |

Candidate pairs are rejected unless the trainee reaches A in the preset's
surface and distance and the selected style. Remaining score terms include
the preset's weighted blue sparks; distance/surface/style pink sparks (5.0,
2.2, and 1.5 per star); parent-unique weights for the selected style; matched
white sparks (0.65 × configured weight × up to six stars per group); total
white sparks (0.35 each); affinity and G1 saddles; and style-appropriate
growth.

The recommended CM deck uses the GM support-deck evaluator: it compares
eligible six-card templates using card GM value, Training Effectiveness,
Skill Pt Bonus, Race Bonus, stat value, and scenario/mode synergy. The deck is
a recommendation based on owned cards and the optional support borrow, not a
simulation of training outcomes.

## GM Debuffer (`--goal debuff`)

The debuffer scorer prioritizes Wit and Stamina blues while discouraging
excessive Speed/Power inheritance:

`Wit × 5.2 + Stamina × 3.8 + Guts × 0.4 + (Speed + Power) × 0.15`.

When Speed plus Power reaches 10★, stars above 9 incur a 1.8-point penalty
each. Role-specific behavior is:

| Role | Scoring and safety behavior |
| :--- | :--- |
| `front-drop` | Penalizes inherited Front aptitude stars to avoid raising Front aptitude; removes End-only Intense Gaze and End Savvy weighting, and adds Front Runner Savvy. |
| `end-drop` | Penalizes inherited End aptitude stars to keep the runner back; weights Intense Gaze and removes Front Runner Savvy. |
| `standard` | Does not apply the Front/End drop positioning penalty. |

The selected CM preset supplies the distance aptitude target. A distance pink
can help a trainee below A reach A. The score also combines role/focus-specific
debuff white sparks, configured parent-unique bonuses (Summer Gold Ship's 564
Escapades bonus is particularly strong), and affinity/G1-saddle value.

`--debuff-focus speed` targets Dominator/Hesitant-style hints; `stamina` targets
Murmur, Flustered, and Subdued-style hints; `both` combines those groups.
Debuff decks include R cards when available, score unique hint coverage highly,
reward useful Wit counts and hint levels/frequency, and limit decks to at most
one group support. The deck report annotates relevant covered hints.

## MANT Fan Farming (`--goal fan`)

`--min-fan-bonus` is a hard deck constraint, defaulting to 120%. The recommender
first prefers legal decks meeting that threshold. If no eligible combination
can meet it, it returns the best available deck with a below-target warning.

| `--fan-priority` | Deck score emphasis |
| :--- | :--- |
| `fan` | Fan Bonus ×10, Race Bonus ×2, plus stat and deck-shape adjustments. |
| `race` | Race Bonus ×12, breakpoint bonus (+15 at 45% RB and +30 at 50% RB), Fan Bonus ×1.5, plus stat and shape. |
| `balance` | Fan Bonus ×4.5, Race Bonus ×6.5, breakpoint bonus, stat ×0.5, Skill Pt Bonus ×5, plus shape. |

The shape adjustments favor two or three Speed cards and at least two Wit
cards; a deck without Stamina is penalized when legacy Stamina is below 7★.
The minimum Speed-card count is controlled by `--min-speed-cards`.
