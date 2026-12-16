"""
Universal Umamusume Legacy & Support Deck Optimizer
Supports:
  - MANT Fan Farming (--goal fan) with mandatory Fan Bonus % and fan/race/balance priorities
  - Team Trials Wit/Score Maxxing (--goal tt) across all 5 distances
  - Grand Masters Champions Meeting Ace Building (--goal cm --cm-preset cm23)
    with Training-Effectiveness-weighted GM support decks, exact master.mdb base affinity,
    CM target white spark matching, and live uma.moe borrow pairing.

Works for ANY account using umadump JSON exports:
  - card_data.json          (owned trainees)
  - trained_chara_data.json (owned veteran legacies)
  - support_card_data.json  (owned support cards)

Examples:
  # 1. CM23 (Pisces Cup - Nakayama 2000m) for Mr. C.B. (1 own legacy + 1 live uma.moe borrow + GM deck):
  python uma_legacy_optimizer.py --data-dir . --goal cm --cm-preset cm23 --cm-style end --trainee "mr. c.b." --source borrow

  # 2. CM23 compare own-only vs. own+borrow for Mr. C.B. (with --debug-api if troubleshooting):
  python uma_legacy_optimizer.py --data-dir . --goal cm --cm-preset cm23 --cm-style end --trainee 105701 --source both

  # 3. CM23 Grand Masters deck recommender only (offline, TE-weighted):
  python uma_legacy_optimizer.py --data-dir . --goal cm --cm-preset cm23 --cm-style end --trainee 105701 --deck-only

  # 4. MANT Fan Run (>=120% Fan Bonus mandatory):
  python uma_legacy_optimizer.py --data-dir . --goal fan --fan-priority balance --source own

  # 5. Team Trials Witmaxxing across all 5 distances:
  python uma_legacy_optimizer.py --data-dir . --goal tt --source own --tt-slot all
"""

from __future__ import annotations

import argparse
import glob
import itertools
import json
import os
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

try:
    import requests
except ImportError:
    requests = None

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

BLUE_NAMES = {1: "Spd", 2: "Stam", 3: "Pow", 4: "Guts", 5: "Wit"}
PINK_NAMES = {
    11: "Turf", 12: "Dirt",
    21: "Front", 22: "Pace", 23: "Late", 24: "End",
    31: "Sprint", 32: "Mile", 33: "Med", 34: "Long",
}
APT_GRADE = {1: "G", 2: "F", 3: "E", 4: "D", 5: "C", 6: "B", 7: "A", 8: "S"}
TRAIN_TYPE_NAMES = {0: "Spd", 1: "Stam", 2: "Pow", 3: "Guts", 4: "Wit", 5: "Pal", 6: "Grp"}
COMMAND_TO_TRAIN_TYPE = {101: 0, 105: 1, 102: 2, 103: 3, 106: 4, 0: 5}
STYLE_PINK_MAP = {"front": 21, "pace": 22, "late": 23, "end": 24}
STYLE_APT_IDX = {"front": 6, "pace": 7, "late": 8, "end": 9}

TT_SLOTS = {
    "sprint": ("Turf + Sprint", 11, 0, 31, 2),
    "mile":   ("Turf + Mile",   11, 0, 32, 3),
    "med":    ("Turf + Medium", 11, 0, 33, 4),
    "long":   ("Turf + Long",   11, 0, 34, 5),
    "dirt":   ("Dirt + Mile",   12, 1, 32, 3),
}

STYLE_UNIQUE_BONUS = {
    "front": {102001: 12, 100401: 10, 100402: 10, 102602: 10, 101401: 8, 104601: 6, 106801: 6, 106802: 8},
    "pace":  {101401: 10, 101001: 10, 100401: 8, 100601: 8, 100602: 8, 102602: 6, 104501: 6},
    "late":  {102701: 10, 105901: 12, 100601: 10, 100401: 8, 101701: 8, 100101: 8, 101401: 6, 101901: 6},
    "end":   {105901: 16, 100101: 11, 102701: 10, 101701: 10, 100601: 9, 101601: 8, 100701: 7, 100401: 5},
}

BORROW_PARENTS_FAN = [101401, 102001, 104601, 102602, 100601, 100401]
BORROW_PARENTS_TT = [100601, 101401, 102001, 101001, 100401, 102602, 101701, 102701, 104601]

# ---------------------------------------------------------------------------
# CM Presets (Universal — works for any account/trainee)
# ---------------------------------------------------------------------------
CM_PRESETS: dict[str, dict[str, Any]] = {
    "cm23": {
        "label": "CM23 Pisces Cup (Nakayama 2000m Medium Turf, Spring/Sunny/Firm/Right)",
        "surface_pink": 11,       # Turf
        "surface_idx": 0,
        "dist_pink": 33,          # Medium
        "dist_idx": 4,
        "is_long": False,
        "blue_weights": {3: 4.5, 2: 4.0, 1: 2.8, 5: 2.0, 4: 1.5},  # Power + Stam prioritized for 2000m GM
        "parent_uniques": {
            "end":   {105901: 30, 100101: 20, 102701: 16, 101701: 16, 100601: 14, 101601: 14, 100701: 10, 101502: 12},
            "late":  {105901: 30, 102701: 22, 100101: 18, 101701: 16, 100601: 14, 101601: 14, 101502: 12},
            "pace":  {101001: 24, 100601: 16, 100101: 16, 101601: 14, 101502: 14, 101401: 10},
            "front": {102001: 30, 106801: 22, 101502: 16, 100401: 14, 102602: 14},
        },
        "borrow_parents": {
            "end":   [105901, 100101, 102701, 101701, 100601, 101601, 100701],
            "late":  [105901, 102701, 100101, 101701, 100601, 101601],
            "pace":  [101001, 100601, 100101, 101601, 101502, 101401],
            "front": [102001, 106801, 101502, 100401, 102602],
        },
        # White spark group_ids (factor_id // 100) weighted for CM23 Nakayama 2000m
        "white_weights": {
            # Core accels & early/mid
            20049: 6.0,  # Nimble Navigator
            20208: 6.0,  # Take the Chance
            20249: 5.5,  # Sharp Steps
            20159: 4.5,  # Uma Stan
            20165: 4.5,  # Slipstream
            20161: 4.5,  # Tail Held High
            20046: 4.0,  # Ramp Up
            20166: 3.5,  # Playtime's Over!
            # Distance & Style corners/straights
            20111: 5.0,  # Medium Corners ○
            20110: 4.5,  # Medium Straightaways ○
            20146: 5.0,  # End Closer Corners ○
            20145: 4.5,  # End Closer Straightaways ○
            20033: 3.5,  # Corner Adept ○
            20036: 3.0,  # Straightaway Adept
            20072: 3.0,  # Up-Tempo
            # Late velocity & live track greens
            20051: 4.0,  # Homestretch Haste
            20063: 3.5,  # Masterful Gambit
            20151: 3.0,  # Intense Gaze
            20001: 4.0,  # Right-Handed ○
            20017: 4.0,  # Spring Runner ○
            20021: 3.0,  # Sunny Days ○
            20015: 3.5,  # Firm Conditions ○
            20004: 3.5,  # Nakayama Racecourse ○
            20013: 2.5,  # Standard Distance ○
            20164: 2.5,  # Lone Wolf
            # Scenario sparks (Speed/Power)
            30005: 4.5,  # Grand Masters
            30001: 2.5,  # URA Finale
        },
    },
    "cm24": {
        "label": "CM24 Aries Cup (Kyoto 3200m Long Turf, Spring/Sunny/Firm/Right)",
        "surface_pink": 11,
        "surface_idx": 0,
        "dist_pink": 34,          # Long
        "dist_idx": 5,
        "is_long": True,
        "blue_weights": {2: 5.0, 3: 4.0, 1: 2.8, 5: 1.8, 4: 1.5},
        "parent_uniques": {
            "end":   {100701: 18, 101701: 18, 100601: 16, 100101: 14, 101601: 14, 102701: 12},
            "late":  {101701: 18, 100601: 16, 101601: 16, 100101: 14, 102701: 14},
            "pace":  {101301: 18, 100601: 16, 101601: 16, 101502: 16, 104501: 14},
            "front": {102001: 28, 106801: 26, 101502: 16, 102602: 14},
        },
        "borrow_parents": {
            "end":   [100701, 101701, 100601, 101601, 100101, 102701],
            "late":  [101701, 100601, 101601, 100101, 102701],
            "pace":  [101301, 100601, 101601, 101502, 104501],
            "front": [102001, 106801, 101502, 102602],
        },
        "white_weights": {
            20055: 6.5,  # Straightaway Spurt (live on Kyoto 3200m!)
            20159: 4.5,  # Uma Stan
            20161: 4.0,  # Tail Held High
            20046: 4.0,  # Ramp Up
            20115: 5.0,  # Long Corners ○
            20114: 4.5,  # Long Straightaways ○
            20146: 4.5,  # End Closer Corners ○
            20145: 4.0,  # End Closer Straightaways ○
            20001: 4.0,  # Right-Handed ○
            20017: 4.0,  # Spring Runner ○
            20015: 3.5,  # Firm Conditions ○
            20051: 3.5,  # Homestretch Haste
            30005: 4.5,  # Grand Masters
        },
    },
}

# ---------------------------------------------------------------------------
# General Fallback Game Reference Tables (used ONLY when master.mdb is absent
# or a newly released card isn't yet present in an older master.mdb)
# ---------------------------------------------------------------------------
FALLBACK_UMA_DB: dict[int, tuple[str, tuple[int, ...], tuple[int, ...], str]] = {
    100101: ("Special Week",            (7,1,2,5,7,7,1,7,7,5), (0,20,0,0,10), "pace"),
    100201: ("Silence Suzuka",          (7,1,4,7,7,3,7,3,1,1), (20,0,0,0,10), "front"),
    100301: ("Tokai Teio",              (7,1,2,3,7,6,4,7,5,3), (20,10,0,0,0), "pace"),
    100401: ("Maruzensky",              (7,4,6,7,6,5,7,3,1,1), (10,0,0,0,20), "front"),
    100402: ("Maruzensky (Summer)",     (7,4,6,7,6,5,7,3,1,1), (15,0,0,0,15), "front"),
    100501: ("Fuji Kiseki",             (7,2,6,7,6,3,3,7,5,1), (0,0,20,0,10), "pace"),
    100601: ("Oguri Cap",               (7,6,3,7,7,6,2,7,7,4), (20,0,10,0,0), "pace"),
    100602: ("Oguri Cap (Christmas)",   (7,6,3,7,7,6,2,7,7,4), (15,15,0,0,0), "pace"),
    100701: ("Gold Ship",               (7,1,1,5,7,7,1,6,6,7), (0,20,10,0,0), "end"),
    100801: ("Vodka",                   (7,1,2,7,7,2,3,6,7,2), (0,0,20,0,10), "late"),
    100901: ("Daiwa Scarlet",           (7,1,2,7,7,6,7,7,3,1), (10,0,0,20,0), "front"),
    101001: ("Taiki Shuttle",           (7,6,7,7,3,1,5,7,3,1), (20,0,0,0,10), "pace"),
    101101: ("Grass Wonder",            (7,1,1,7,6,7,1,6,7,2), (20,0,10,0,0), "late"),
    101301: ("Mejiro McQueen",          (7,3,1,4,7,7,6,7,4,2), (0,20,0,0,10), "pace"),
    101401: ("El Condor Pasa",          (7,6,2,7,7,6,3,7,7,5), (20,0,0,0,10), "pace"),
    101501: ("T.M. Opera O",            (7,1,1,3,7,7,3,7,7,1), (0,20,0,0,10), "pace"),
    101502: ("T.M. Opera O (New Year)", (7,1,1,3,7,7,3,7,7,1), (15,15,0,0,0), "pace"),
    101601: ("Narita Brian",            (7,1,2,6,7,7,2,7,7,5), (10,20,0,0,0), "pace"),
    101701: ("Symboli Rudolf",          (7,1,3,5,7,7,6,7,7,5), (0,20,0,10,0), "late"),
    101801: ("Air Groove",              (7,1,5,6,7,3,4,7,7,1), (10,0,20,0,0), "pace"),
    101901: ("Agnes Digital",           (7,7,2,7,7,1,1,7,7,6), (8,0,8,7,7),   "late"),
    102001: ("Seiun Sky",               (7,1,1,5,7,7,7,6,4,1), (0,10,0,0,20), "front"),
    102101: ("Tamamo Cross",            (7,1,1,3,7,7,1,6,7,7), (0,20,10,0,0), "end"),
    102102: ("Tamamo Cross (Festival)", (7,3,1,5,7,7,1,7,7,7), (14,0,8,8,0),  "pace"),
    102201: ("Fine Motion",             (7,1,2,7,7,5,2,7,5,1), (0,0,15,0,15), "pace"),
    102301: ("Biwa Hayahide",           (7,2,2,5,7,7,3,7,6,3), (0,0,0,10,20), "pace"),
    102401: ("Mayano Top Gun",          (7,3,4,4,7,7,7,7,6,6), (0,20,0,10,0), "front"),
    102501: ("Manhattan Cafe",          (7,1,1,2,6,7,1,5,7,6), (0,30,0,0,0),  "late"),
    102601: ("Mihono Bourbon",          (7,1,5,6,7,6,7,6,1,1), (0,20,10,0,0), "front"),
    102602: ("Mihono Bourbon (Val)",    (7,1,5,6,7,6,7,6,1,1), (10,10,10,0,0),"front"),
    102701: ("Mejiro Ryan",             (7,1,3,5,7,6,2,6,7,2), (0,0,20,0,10), "late"),
    103001: ("Rice Shower",             (7,1,3,5,7,7,6,7,5,3), (0,10,0,20,0), "pace"),
    103201: ("Agnes Tachyon",           (7,1,1,4,7,6,3,7,6,1), (20,0,0,10,0), "pace"),
    103501: ("Winning Ticket",          (7,1,1,2,7,6,1,6,7,3), (0,10,20,0,0), "late"),
    103801: ("Curren Chan",             (7,2,7,4,1,1,6,7,3,1), (10,0,20,0,0), "pace"),
    103901: ("Kawakami Princess",       (7,1,4,5,7,4,1,6,7,3), (0,0,10,20,0), "late"),
    104001: ("Gold City",               (7,4,2,7,6,6,2,6,7,2), (10,0,10,10,0),"late"),
    104101: ("Sakura Bakushin O",       (7,1,7,6,1,1,7,7,2,1), (20,0,0,0,10), "front"),
    104501: ("Super Creek",             (7,1,1,1,7,7,4,7,6,1), (0,10,0,0,20), "pace"),
    104502: ("Super Creek (Halloween)", (7,1,1,1,7,7,4,7,6,1), (0,15,0,0,15), "pace"),
    104601: ("Smart Falcon",            (3,7,6,7,7,3,7,3,1,1), (20,0,10,0,0), "front"),
    104801: ("Tosen Jordan",            (7,1,1,2,7,6,5,7,7,1), (10,10,0,10,0),"pace"),
    105001: ("Narita Taishin",          (7,1,2,4,7,7,1,2,6,7), (10,0,0,20,0), "end"),
    105201: ("Haru Urara",              (1,7,7,6,1,1,1,1,7,6), (0,0,10,20,0), "late"),
    105202: ("Haru Urara (New Year)",   (1,7,7,6,1,1,1,1,7,6), (10,10,0,10,0),"late"),
    105601: ("Matikanefukukitaru",      (7,2,2,5,7,7,1,6,7,2), (0,20,10,0,0), "late"),
    105701: ("Mr. C.B.",                (7,1,2,6,7,7,1,4,7,7), (10,10,0,0,10),"end"),
    105901: ("Mejiro Dober",            (7,1,2,6,7,5,2,6,7,4), (0,0,10,0,20), "late"),
    106001: ("Nice Nature",             (7,1,2,5,7,7,2,6,7,4), (0,0,20,0,10), "late"),
    106101: ("King Halo",               (7,1,7,6,6,5,1,6,7,4), (0,0,20,0,10), "late"),
    106201: ("Matikanetannhauser",      (7,1,1,3,7,7,1,6,7,3), (0,20,0,10,0), "late"),
    106501: ("Daitaku Helios",          (7,2,6,7,6,1,7,7,2,1), (10,0,20,0,0), "front"),
    106601: ("Twin Turbo",              (7,1,4,7,7,1,7,1,1,1), (30,0,0,0,0),  "front"),
    106801: ("Kitasan Black",           (7,1,3,5,7,7,7,6,5,1), (20,10,0,0,0), "front"),
    106802: ("Kitasan Black (New Year)",(7,1,3,5,7,7,7,6,5,1), (10,10,0,0,10),"front"),
    107801: ("Yamanin Zephyr",          (7,6,6,7,6,1,3,7,5,1), (10,0,10,10,0),"pace"),
    109801: ("Copano Rickey",           (2,7,2,7,7,1,7,7,3,1), (10,0,10,0,10),"front"),
}

# General MLB fallback stats (also covers 2nd Anni GM cards if user's master.mdb is older)
FALLBACK_SUPPORT_DB: dict[int, dict[str, Any]] = {
    # Grand Masters 2nd Anniversary Core Cards
    30137: {"name": "[Chasing Eternal Glory] Progenitors and Guides (SSR)", "chara": 9006, "type": 6, "rb": 10, "fan": 15, "sp": 1, "te": 10, "mood": 30, "fb": 35, "prio": 0,  "stat": 108, "tt": 105, "gm": 125, "note": "GM Scenario Link, Pure Passion, Divine Speed, Uma Stan"},
    30134: {"name": "[Radiant] Mejiro Ramonu (SSR)",                        "chara": 1086, "type": 4, "rb": 10, "fan": 15, "sp": 0, "te": 20, "mood": 30, "fb": 35, "prio": 50, "stat": 106, "tt": 108, "gm": 118, "note": "20% TE (5 spd skills), Lv4 Hints, Superb Gait"},
    30135: {"name": "[Hold Aloft the Blazing Torch] Katsuragi Ace (SSR)",   "chara": 1074, "type": 0, "rb": 5,  "fan": 10, "sp": 1, "te": 0,  "mood": 30, "fb": 25, "prio": 35, "stat": 90,  "tt": 92,  "gm": 90,  "note": "+2 Spd (80 bond), +1 SP, 30% Mood"},
    30136: {"name": "[Unyielding Resolve] Symboli Kris S (SSR)",            "chara": 1083, "type": 3, "rb": 5,  "fan": 10, "sp": 0, "te": 10, "mood": 0,  "fb": 30, "prio": 50, "stat": 88,  "tt": 82,  "gm": 88,  "note": "GM Guts SSR"},
    30077: {"name": "[My Little Star] Admire Vega (SSR Pow)",               "chara": 1033, "type": 2, "rb": 10, "fan": 15, "sp": 0, "te": 20, "mood": 0,  "fb": 30, "prio": 35, "stat": 95,  "tt": 90,  "gm": 102, "note": "20% TE, 10% RB, Gold Daring Strike (key for Mr. C.B.!)"},
    20056: {"name": "[Dead End: Blocking the Path] Jungle Pocket (SR)",     "chara": 1100, "type": 0, "rb": 5,  "fan": 10, "sp": 1, "te": 0,  "mood": 20, "fb": 35, "prio": 35, "stat": 84,  "tt": 86,  "gm": 84,  "note": "+1 SP, End Closer Corners / Take the Chance / Sharp Steps"},
    # Meta Global SSRs
    30010: {"name": "[Wave of Gratitude] Fine Motion (SSR)",                "chara": 1022, "type": 4, "rb": 10, "fan": 20, "sp": 0, "te": 15, "mood": 30, "fb": 35, "prio": 35, "stat": 98,  "tt": 100, "gm": 100, "note": "15% TE, 10% RB, 30% Mood"},
    30016: {"name": "[Piece of Mind] Super Creek (SSR)",                    "chara": 1045, "type": 1, "rb": 5,  "fan": 15, "sp": 0, "te": 15, "mood": 0,  "fb": 30, "prio": 55, "stat": 95,  "tt": 92,  "gm": 96,  "note": "15% TE, Swinging Maestro"},
    30019: {"name": "[Urara's Day Off!] Haru Urara (SSR)",                  "chara": 1052, "type": 3, "rb": 10, "fan": 15, "sp": 1, "te": 15, "mood": 60, "fb": 40, "prio": 0,  "stat": 92,  "tt": 88,  "gm": 96,  "note": "15% TE, 60% Mood, +1 SP, Free FP Shop Guts Beast"},
    30028: {"name": "[Fire at My Heels] Kitasan Black (SSR)",               "chara": 1068, "type": 0, "rb": 5,  "fan": 15, "sp": 0, "te": 15, "mood": 30, "fb": 25, "prio": 100,"stat": 100, "tt": 96,  "gm": 105, "note": "15% TE, 30% Mood, 100 Prio, Professor of Curvature"},
    30052: {"name": "[From the Ground Up] Light Hello (SSR)",               "chara": 9004, "type": 5, "rb": 5,  "fan": 10, "sp": 0, "te": 10, "mood": 0,  "fb": 0,  "prio": 0,  "stat": 95,  "tt": 99,  "gm": 75,  "note": "Grand Live Pal"},
    30054: {"name": "[Daring to Dream] Nice Nature (SSR)",                  "chara": 1060, "type": 4, "rb": 15, "fan": 15, "sp": 0, "te": 15, "mood": 0,  "fb": 25, "prio": 35, "stat": 94,  "tt": 95,  "gm": 96,  "note": "15% TE, 15% RB"},
    30086: {"name": "[Peachy Silhouette] Narita Top Road (SSR)",            "chara": 1077, "type": 0, "rb": 10, "fan": 15, "sp": 0, "te": 20, "mood": 0,  "fb": 30, "prio": 35, "stat": 96,  "tt": 92,  "gm": 96,  "note": "20% TE (200k fans), 10% RB"},
    30097: {"name": "[Dear Mr. C.B.] Mr. C.B. (SSR)",                       "chara": 1057, "type": 4, "rb": 5,  "fan": 15, "sp": 1, "te": 10, "mood": 0,  "fb": 35, "prio": 50, "stat": 97,  "tt": 99,  "gm": 100, "note": "10% TE, +1 SP, Daring Strike (cannot use on Mr. C.B.)"},
    30101: {"name": "[Q≠0] Agnes Tachyon (SSR)",                            "chara": 1032, "type": 0, "rb": 0,  "fan": 0,  "sp": 2, "te": 5,  "mood": 0,  "fb": 40, "prio": 80, "stat": 98,  "tt": 102, "gm": 97,  "note": "+2 SP Bonus, 80 Prio"},
    30107: {"name": "[Sentimental Flare ♪] Maruzensky (SSR)",               "chara": 1004, "type": 0, "rb": 5,  "fan": 15, "sp": 0, "te": 20, "mood": 0,  "fb": 35, "prio": 50, "stat": 100, "tt": 96,  "gm": 102, "note": "Up to 20% TE, Top Runner"},
    30020: {"name": "[Double Carrot Punch!] Biko Pegasus (SSR)",            "chara": 1054, "type": 0, "rb": 10, "fan": 20, "sp": 0, "te": 20, "mood": 0,  "fb": 25, "prio": 55, "stat": 94,  "tt": 90,  "gm": 96,  "note": "20% TE, 10% RB, 20% Fan"},
}

FALLBACK_BORROWS_FAN = [30054, 30086, 30010, 30020, 30107, 30028, 30016]
FALLBACK_BORROWS_TT = [30101, 30010, 30097, 30052, 30028, 30107, 30016]
FALLBACK_BORROWS_GM = [30028, 30077, 30134, 30137, 30101, 30107, 30010, 30097, 30016, 30086]


# ---------------------------------------------------------------------------
# Dynamic master.mdb Loader (Auto-detects Steam/Proton/Windows game DB)
# ---------------------------------------------------------------------------
class GameCatalog:
    def __init__(self, master_mdb: Path | None = None):
        self.mdb_path = master_mdb
        self.from_mdb = False
        self.uma_db: dict[int, tuple[str, tuple[int, ...], tuple[int, ...], str]] = dict(FALLBACK_UMA_DB)
        self.support_meta: dict[int, dict[str, Any]] = {}
        self._effect_rows: dict[int, list[dict[str, Any]]] = defaultdict(list)
        self._unique_rows: dict[int, list[dict[str, Any]]] = defaultdict(list)
        self._rel_pts: dict[int, int] = {}
        self._chara_rels: dict[int, set[int]] = defaultdict(set)
        self.factor_names: dict[int, str] = {}

        if master_mdb and master_mdb.exists():
            self._load_master_mdb(master_mdb)

    @staticmethod
    def auto_find_master_mdb(data_dir: Path) -> Path | None:
        for c in (data_dir / "master.mdb", Path("master.mdb")):
            if c.exists() and c.is_file():
                return c

        home = Path.home()
        patterns = [
            str(home / ".local/share/Steam/steamapps/common/UmamusumePrettyDerby/UmamusumePrettyDerby_Data/Persistent/master/master.mdb"),
            str(home / ".steam/steam/steamapps/common/UmamusumePrettyDerby/UmamusumePrettyDerby_Data/Persistent/master/master.mdb"),
            str(home / ".local/share/Steam/steamapps/compatdata/*/pfx/drive_c/users/steamuser/AppData/LocalLow/Cygames/*/master/master.mdb"),
            str(home / ".steam/steam/steamapps/compatdata/*/pfx/drive_c/users/steamuser/AppData/LocalLow/Cygames/*/master/master.mdb"),
            "C:/Program Files (x86)/Steam/steamapps/common/UmamusumePrettyDerby/UmamusumePrettyDerby_Data/Persistent/master/master.mdb",
            str(home / "AppData/LocalLow/Cygames/*/master/master.mdb"),
        ]
        for pat in patterns:
            matches = sorted(glob.glob(pat))
            if matches:
                return Path(matches[0])
        return None

    @staticmethod
    def _interpolate_effect(row: dict[str, Any], level: int) -> int:
        milestones = [
            (1, "init"), (5, "limit_lv5"), (10, "limit_lv10"), (15, "limit_lv15"),
            (20, "limit_lv20"), (25, "limit_lv25"), (30, "limit_lv30"),
            (35, "limit_lv35"), (40, "limit_lv40"), (45, "limit_lv45"), (50, "limit_lv50"),
        ]
        pts = [(lv, int(row[col])) for lv, col in milestones if col in row and row[col] is not None and int(row[col]) >= 0]
        if not pts or level < pts[0][0]:
            return 0
        if level >= pts[-1][0]:
            return pts[-1][1]
        prev_lv, prev_val = pts[0]
        for nxt_lv, nxt_val in pts[1:]:
            if level == nxt_lv:
                return nxt_val
            if prev_lv <= level < nxt_lv:
                return int(prev_val + (nxt_val - prev_val) * (level - prev_lv) / (nxt_lv - prev_lv))
            prev_lv, prev_val = nxt_lv, nxt_val
        return pts[-1][1]

    def _load_master_mdb(self, mdb_path: Path):
        conn = sqlite3.connect(f"file:{mdb_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        # 1. Text labels
        chara_names: dict[int, str] = {}
        card_titles: dict[int, str] = {}
        sup_names: dict[int, str] = {}
        if "text_data" in tables:
            for row in cur.execute('SELECT category, "index", text FROM text_data WHERE category IN (5, 6, 75, 147)'):
                cat, idx, txt = int(row["category"]), int(row["index"]), str(row["text"]).strip()
                if cat == 6:
                    chara_names[idx] = txt
                elif cat == 5:
                    card_titles[idx] = txt
                elif cat == 75:
                    sup_names[idx] = txt
                elif cat == 147:
                    self.factor_names[idx // 100] = txt

        # 2. Trainee base aptitudes & stat growth rates
        if "card_data" in tables and "card_rarity_data" in tables:
            cd_cols = {r[1] for r in cur.execute("PRAGMA table_info(card_data)")}
            cr_cols = {r[1] for r in cur.execute("PRAGMA table_info(card_rarity_data)")}
            pow_col = "talent_pow" if "talent_pow" in cd_cols else ("talent_power" if "talent_power" in cd_cols else None)
            if pow_col and {"id", "chara_id", "talent_speed", "talent_stamina", "talent_guts", "talent_wiz"}.issubset(cd_cols) and {"card_id", "rarity", "proper_ground_turf"}.issubset(cr_cols):
                card_growth = {}
                for r in cur.execute(f"SELECT id, chara_id, talent_speed, talent_stamina, {pow_col}, talent_guts, talent_wiz FROM card_data"):
                    card_growth[int(r["id"])] = (
                        int(r["chara_id"]),
                        (int(r["talent_speed"]), int(r["talent_stamina"]), int(r[pow_col]), int(r["talent_guts"]), int(r["talent_wiz"])),
                    )
                seen_cr = set()
                for r in cur.execute(
                    "SELECT card_id, rarity, proper_ground_turf, proper_ground_dirt, "
                    "proper_distance_short, proper_distance_mile, proper_distance_middle, proper_distance_long, "
                    "proper_running_style_nige, proper_running_style_senko, proper_running_style_sashi, proper_running_style_oikomi "
                    "FROM card_rarity_data ORDER BY card_id, rarity ASC"
                ):
                    cid = int(r["card_id"])
                    if cid in seen_cr or cid not in card_growth:
                        continue
                    seen_cr.add(cid)
                    ch_id, growth = card_growth[cid]
                    apts = (
                        int(r["proper_ground_turf"]), int(r["proper_ground_dirt"]),
                        int(r["proper_distance_short"]), int(r["proper_distance_mile"]),
                        int(r["proper_distance_middle"]), int(r["proper_distance_long"]),
                        int(r["proper_running_style_nige"]), int(r["proper_running_style_senko"]),
                        int(r["proper_running_style_sashi"]), int(r["proper_running_style_oikomi"]),
                    )
                    style_idx = max(range(4), key=lambda i: apts[6 + i])
                    style_str = ("front", "pace", "late", "end")[style_idx]
                    base_name = chara_names.get(ch_id, self.uma_db.get(cid, (f"Uma #{cid}",))[0])
                    if cid % 100 != 1 and cid in card_titles:
                        full_name = f"{base_name} [{card_titles[cid].strip('[]')[:18]}]"
                    else:
                        full_name = base_name
                    self.uma_db[cid] = (full_name, apts, growth, style_str)

        # 3. Support card metadata & effect tables
        if "support_card_data" in tables and "support_card_effect_table" in tables:
            sc_cols = {r[1] for r in cur.execute("PRAGMA table_info(support_card_data)")}
            type_col = "support_card_type" if "support_card_type" in sc_cols else None
            et_col = "effect_table_id" if "effect_table_id" in sc_cols else "id"
            ue_col = "unique_effect_id" if "unique_effect_id" in sc_cols else "id"
            q_cols = f"id, chara_id, rarity, command_id, {et_col} AS effect_table_id, {ue_col} AS unique_effect_id" + (f", {type_col}" if type_col else "")
            for r in cur.execute(f"SELECT {q_cols} FROM support_card_data"):
                sid = int(r["id"])
                ch_id = int(r["chara_id"])
                rar = int(r["rarity"])
                cmd = int(r["command_id"])
                ttype = COMMAND_TO_TRAIN_TYPE.get(cmd, 5)
                if type_col and int(r[type_col]) == 3:
                    ttype = 6
                rar_tag = {1: "R", 2: "SR", 3: "SSR"}.get(rar, "")
                full_sup = sup_names.get(sid) or chara_names.get(ch_id) or f"Card #{sid}"
                self.support_meta[sid] = {
                    "id": sid,
                    "name": f"{full_sup} ({rar_tag})",
                    "chara": ch_id,
                    "rarity": rar,
                    "type": ttype,
                    "effect_table_id": int(r["effect_table_id"]),
                    "unique_effect_id": int(r["unique_effect_id"]),
                }

            for r in cur.execute("SELECT * FROM support_card_effect_table"):
                self._effect_rows[int(r["id"])].append(dict(r))

            if "support_card_unique_effect" in tables:
                for r in cur.execute("SELECT * FROM support_card_unique_effect"):
                    self._unique_rows[int(r["id"])].append(dict(r))

            self.from_mdb = True

        # 4. Exact base affinity tables
        if "succession_relation" in tables and "succession_relation_member" in tables:
            for r in cur.execute("SELECT relation_type, relation_point FROM succession_relation"):
                self._rel_pts[int(r["relation_type"])] = int(r["relation_point"])
            for r in cur.execute("SELECT relation_type, chara_id FROM succession_relation_member"):
                self._chara_rels[int(r["chara_id"])].add(int(r["relation_type"]))

        conn.close()

    def base_affinity(self, ch1: int, ch2: int) -> int:
        if ch1 == ch2 or not self._chara_rels:
            return 0
        return sum(self._rel_pts.get(rt, 0) for rt in (self._chara_rels.get(ch1, set()) & self._chara_rels.get(ch2, set())))

    def pair_base_affinity(self, trainee_ch: int, p1: dict, p2: dict) -> int:
        """Exact base affinity sum: (T,P1) + (T,P2) + (P1,P2) + grandparents."""
        tot = self.base_affinity(trainee_ch, p1["chara_id"]) + self.base_affinity(trainee_ch, p2["chara_id"]) + self.base_affinity(p1["chara_id"], p2["chara_id"])
        for gp in p1.get("gp_charas", set()):
            if gp != trainee_ch and gp != p1["chara_id"]:
                tot += self.base_affinity(trainee_ch, gp) // 2
        for gp in p2.get("gp_charas", set()):
            if gp != trainee_ch and gp != p2["chara_id"]:
                tot += self.base_affinity(trainee_ch, gp) // 2
        return tot

    def infer_missing_trainees(self, owned_cids: list[int], raw_veterans: list[dict]):
        by_cid: dict[int, list[dict]] = defaultdict(list)
        for v in raw_veterans:
            by_cid[int(v["card_id"])].append(v)
        apt_keys = [
            "proper_ground_turf", "proper_ground_dirt",
            "proper_distance_short", "proper_distance_mile", "proper_distance_middle", "proper_distance_long",
            "proper_running_style_nige", "proper_running_style_senko", "proper_running_style_sashi", "proper_running_style_oikomi",
        ]
        for cid in owned_cids:
            if cid in self.uma_db:
                continue
            vs = by_cid.get(cid, [])
            if vs:
                apts = tuple(min(int(v.get(k, 1)) for v in vs) for k in apt_keys)
                style_str = ("front", "pace", "late", "end")[max(range(4), key=lambda i: apts[6 + i])]
            else:
                apts = (7, 1, 3, 6, 7, 5, 5, 7, 6, 3)
                style_str = "pace"
            self.uma_db[cid] = (f"Uma #{cid}", apts, (10, 10, 10, 0, 0), style_str)

    def evaluate_support_card(
        self,
        sid: int,
        lb: int,
        level: int,
        max_level: int,
        best_training_hint: int | None = None,
        use_current_level: bool = False,
        is_borrow: bool = False,
    ) -> dict[str, Any]:
        eff_lv = level if use_current_level else max_level
        needs_lvl = (not is_borrow) and (level < max_level)

        if self.from_mdb and sid in self.support_meta:
            m = self.support_meta[sid]
            effs: dict[int, int] = defaultdict(int)
            et_id = m.get("effect_table_id", sid)
            ue_id = m.get("unique_effect_id", sid)
            for row in self._effect_rows.get(et_id, []):
                effs[int(row["type"])] += self._interpolate_effect(row, eff_lv)
            for urow in self._unique_rows.get(ue_id, []):
                if eff_lv >= int(urow.get("lv", 999)):
                    for suffix in ("0", "1"):
                        ut = int(urow.get(f"type_{suffix}", 0) or 0)
                        uv = int(urow.get(f"value_{suffix}", 0) or 0)
                        if 1 <= ut <= 31 and uv > 0:
                            effs[ut] += uv
                        elif ut == 101:
                            for t_col, v_col in ((f"value_{suffix}_1", f"value_{suffix}_2"), (f"value_{suffix}_3", f"value_{suffix}_4")):
                                st = int(urow.get(t_col, 0) or 0)
                                sv = int(urow.get(v_col, 0) or 0)
                                if 1 <= st <= 31 and sv > 0:
                                    effs[st] += sv
                        elif ut == 104:
                            effs[8] += int(urow.get(f"value_{suffix}_1", 0) or 0)
                        elif ut in (102, 103, 108, 109, 110, 111, 114):
                            effs[8] += 10
                        elif ut in (106, 107):
                            effs[1] += 12

            rb = effs.get(15, 0)
            fan = effs.get(16, 0)
            sp = effs.get(30, 0)
            fb = effs.get(1, 0)
            mood = effs.get(2, 0)
            te = effs.get(8, 0)
            prio = effs.get(19, 0)
            hint_lv = effs.get(17, 0)
            stat_bonus_sum = sum(effs.get(k, 0) for k in (3, 4, 5, 6, 7))
            ttype = best_training_hint if (best_training_hint is not None and m["type"] == 5 and best_training_hint in (5, 6)) else m["type"]

            base_stat = 48.0 + fb * 0.45 + te * 1.45 + mood * 0.22 + min(prio, 80) * 0.25 + stat_bonus_sum * 4.5 + (6.0 if m["rarity"] == 3 else 0.0)
            if ttype in (5, 6):
                base_stat = 78.0 + te * 1.5 + sp * 10.0 + (12.0 if m["rarity"] == 3 else 0.0)
            tt_score = base_stat + sp * 12.0 + (8.0 if ttype == 4 else 0.0) + (10.0 if ttype in (5, 6) and m["rarity"] == 3 else 0.0)
            # Grand Masters score heavily weights Training Effectiveness (TE), Mood Effect, Race Bonus, Hint Lv, and SP Bonus
            gm_score = (
                42.0
                + te * 2.4
                + mood * 0.35
                + fb * 0.50
                + stat_bonus_sum * 5.0
                + sp * 8.0
                + rb * 0.9
                + hint_lv * 3.0
                + min(prio, 80) * 0.14
                + (5.0 if m["rarity"] == 3 else 0.0)
            )
            if sid == 30137:
                gm_score = max(gm_score, 125.0)
            elif sid == 30134:
                gm_score = max(gm_score, 118.0)
            note = f"TE:{te}% Mood:{mood}% FB:{fb}% Prio:{prio} HintLv:{hint_lv}" + (f" [Lv {level}/{max_level}]" if needs_lvl else "")

            return {
                "id": sid,
                "name": ("BORROW " if is_borrow else "") + m["name"],
                "chara": m["chara"],
                "type": ttype,
                "rarity": m["rarity"],
                "lb": 4 if is_borrow else lb,
                "level": 50 if is_borrow else level,
                "max_level": 50 if is_borrow else max_level,
                "rb": rb,
                "fan": fan,
                "sp": sp,
                "te": te,
                "mood": mood,
                "hint_lv": hint_lv,
                "stat": round(min(115.0, base_stat), 1),
                "tt": round(min(118.0, tt_score), 1),
                "gm": round(min(130.0, gm_score), 1),
                "note": note,
                "is_borrow": is_borrow,
            }

        # Fallback when master.mdb is unavailable or card is newer than master.mdb
        is_ssr = sid >= 30000
        rar = 3 if is_ssr else (2 if sid >= 20000 else 1)
        meta = FALLBACK_SUPPORT_DB.get(sid)
        lb_scale = {0: 0.74, 1: 0.82, 2: 0.89, 3: 0.95, 4: 1.00}.get(lb, 0.78)
        ttype = meta["type"] if meta else (best_training_hint if best_training_hint is not None else 0)
        if ttype in (5, 6) and is_ssr and lb >= 1:
            lb_scale = max(lb_scale, 0.94)

        base_rb = meta["rb"] if meta else 5
        base_fan = meta["fan"] if meta else 15
        rb_eff = base_rb if (is_borrow or lb >= 3 or (is_ssr and lb >= 1)) else max(0, base_rb - 5)
        fan_eff = base_fan if (is_borrow or lb >= 2) else max(5, base_fan - 5)
        sp_eff = (meta["sp"] if meta else 0) if (is_borrow or lb >= 1) else 0
        te_eff = int((meta.get("te", 5) if meta else 5) * (1.0 if is_borrow else lb_scale))
        mood_eff = int((meta.get("mood", 0) if meta else 0) * (1.0 if is_borrow else lb_scale))
        stat_eff = round((meta["stat"] if meta else (74 if is_ssr else 68)) * (1.0 if is_borrow else lb_scale), 1)
        tt_eff = round((meta["tt"] if meta else (75 if is_ssr else 68)) * (1.0 if is_borrow else lb_scale), 1)
        gm_eff = round((meta.get("gm", stat_eff) if meta else (75 if is_ssr else 68)) * (1.0 if is_borrow else lb_scale), 1)
        note = (meta["note"] if meta else "Estimated (update master.mdb for exact stats)") + (f" [Lv {level}/{max_level}]" if needs_lvl else "")

        return {
            "id": sid,
            "name": ("BORROW " if is_borrow else "") + (meta["name"] if meta else f"{'SSR' if is_ssr else 'SR'} #{sid}"),
            "chara": meta["chara"] if meta else -sid,
            "type": ttype,
            "rarity": rar,
            "lb": 4 if is_borrow else lb,
            "level": 50 if is_borrow else level,
            "max_level": 50 if is_borrow else max_level,
            "rb": rb_eff,
            "fan": fan_eff,
            "sp": sp_eff,
            "te": te_eff,
            "mood": mood_eff,
            "hint_lv": 4 if sid == 30134 else 1,
            "stat": stat_eff,
            "tt": tt_eff,
            "gm": gm_eff,
            "note": note,
            "is_borrow": is_borrow,
        }

    def get_borrow_support_pool(self, goal: str, trainee_chara: int) -> list[dict[str, Any]]:
        if goal == "cm":
            # Combine top GM cards from master.mdb + key 2nd Anni GM SSRs (Progenitors, Ramonu, Ayabe Pow, Kitasan, etc.)
            seen: dict[int, dict[str, Any]] = {}
            for sid in FALLBACK_BORROWS_GM:
                meta = FALLBACK_SUPPORT_DB.get(sid)
                ch = self.support_meta[sid]["chara"] if sid in self.support_meta else (meta["chara"] if meta else -1)
                if ch != trainee_chara:
                    seen[sid] = self.evaluate_support_card(sid, lb=4, level=50, max_level=50, is_borrow=True)
            if self.from_mdb:
                all_ssrs = [
                    self.evaluate_support_card(sid, lb=4, level=50, max_level=50, is_borrow=True)
                    for sid, m in self.support_meta.items()
                    if m["rarity"] == 3 and m["chara"] != trainee_chara
                ]
                for c in sorted(all_ssrs, key=lambda x: (x["gm"], x["te"]), reverse=True)[:10]:
                    seen.setdefault(c["id"], c)
            return list(seen.values())

        if self.from_mdb:
            all_ssrs = [
                self.evaluate_support_card(sid, lb=4, level=50, max_level=50, is_borrow=True)
                for sid, m in self.support_meta.items()
                if m["rarity"] == 3 and m["chara"] != trainee_chara
            ]
            if goal == "fan":
                by_fan = sorted(all_ssrs, key=lambda c: (c["fan"], c["rb"], c["stat"]), reverse=True)[:10]
                by_rb = sorted(all_ssrs, key=lambda c: (c["rb"], c["fan"], c["stat"]), reverse=True)[:10]
                return list({c["id"]: c for c in by_fan + by_rb}.values())
            return sorted(all_ssrs, key=lambda c: (c["tt"], c["sp"], c["stat"]), reverse=True)[:14]

        ids = FALLBACK_BORROWS_FAN if goal == "fan" else FALLBACK_BORROWS_TT
        return [
            self.evaluate_support_card(sid, lb=4, level=50, max_level=50, is_borrow=True)
            for sid in ids
            if FALLBACK_SUPPORT_DB[sid]["chara"] != trainee_chara
        ]


# ---------------------------------------------------------------------------
# Universal Owned Data Loaders (100% from umadump JSONs)
# ---------------------------------------------------------------------------
def load_owned_supports(path: Path, catalog: GameCatalog, use_current_level: bool = False) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for s in raw:
        sid = int(s["support_card_id"])
        if sid < 20000:
            continue
        lb = int(s.get("limit_break_count", 0))
        ed = s.get("extra_data") or {}
        lv = int(ed.get("level", 1))
        max_lv = int(ed.get("max_level", 30 + lb * 5))
        bt = ed.get("best_training")
        out.append(
            catalog.evaluate_support_card(
                sid=sid,
                lb=lb,
                level=lv,
                max_level=max_lv,
                best_training_hint=int(bt) if bt is not None else None,
                use_current_level=use_current_level,
                is_borrow=False,
            )
        )
    return out


def load_own_veterans(path: Path, catalog: GameCatalog) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for v in raw:
        blues: dict[int, int] = defaultdict(int)
        pinks: dict[int, int] = defaultdict(int)
        white_groups: dict[int, int] = defaultdict(int)
        whites_main = 0
        whites_total = 0

        for fobj in v.get("factor_info_array", []):
            fid = int(fobj["factor_id"])
            if 100 <= fid < 1000:
                blues[fid // 100] += fid % 100
            elif 1000 <= fid < 10000:
                pinks[fid // 100] += fid % 100
            elif fid < 10000000:
                whites_main += 1
                whites_total += 1
                white_groups[fid // 100] += fid % 100

        gp_charas: set[int] = set()
        for sc in v.get("succession_chara_array", []):
            if sc.get("position_id") in (10, 20):
                gp_charas.add(int(sc["card_id"]) // 100)
                for fobj in sc.get("factor_info_array", []):
                    fid = int(fobj["factor_id"])
                    if 100 <= fid < 1000:
                        blues[fid // 100] += fid % 100
                    elif 1000 <= fid < 10000:
                        pinks[fid // 100] += fid % 100
                    elif fid < 10000000:
                        whites_total += 1
                        white_groups[fid // 100] += fid % 100

        cid = int(v["card_id"])
        cname = catalog.uma_db[cid][0] if cid in catalog.uma_db else f"Uma #{cid}"
        out.append({
            "source": "own",
            "id": str(v["trained_chara_id"]),
            "label": f"#{v['trained_chara_id']} {cname}",
            "card_id": cid,
            "chara_id": cid // 100,
            "gp_charas": gp_charas,
            "blues": dict(blues),
            "pinks": dict(pinks),
            "white_groups": dict(white_groups),
            "whites_main": whites_main,
            "whites_total": whites_total,
            "wins": int(v.get("wins", 0)),
            "saddles": set(v.get("win_saddle_id_array", [])),
            "affinity_api": None,
        })
    return out, raw


# ---------------------------------------------------------------------------
# Support Deck Recommender (MANT Fan / Team Trials / Grand Masters CM)
# ---------------------------------------------------------------------------
def recommend_support_deck(
    owned_supports: list[dict[str, Any]],
    catalog: GameCatalog,
    trainee_cid: int,
    goal: str,
    fan_priority: str = "balance",
    min_fan_bonus: int = 120,
    min_speed_cards: int = 1,
    tt_slot: str = "mile",
    cm_preset: str = "cm23",
    cm_style: str = "end",
    legacy_stam_stars: int = 0,
    allow_borrow: bool = True,
) -> dict[str, Any] | None:
    t_chara = trainee_cid // 100
    eligible_owned = [c for c in owned_supports if c["chara"] != t_chara]
    if not eligible_owned:
        return None

    borrow_pool = catalog.get_borrow_support_pool(goal, t_chara) if allow_borrow else []

    if goal == "fan":
        by_fan = sorted(eligible_owned, key=lambda c: (c["fan"], c["rb"], c["stat"]), reverse=True)[:10]
        by_rb = sorted(eligible_owned, key=lambda c: (c["rb"], c["fan"], c["stat"]), reverse=True)[:10]
        by_spd = sorted([c for c in eligible_owned if c["type"] == 0], key=lambda c: (c["fan"] + c["rb"] * 2 + c["stat"] * 0.5), reverse=True)[:5]
        by_wit = sorted([c for c in eligible_owned if c["type"] == 4], key=lambda c: (c["fan"] + c["rb"] * 2 + c["stat"] * 0.5), reverse=True)[:5]
        by_stam = sorted([c for c in eligible_owned if c["type"] == 1], key=lambda c: (c["fan"] + c["rb"] * 2 + c["stat"] * 0.5), reverse=True)[:3]
        cand_owned = list({c["id"]: c for c in (by_fan + by_rb + by_spd + by_wit + by_stam)}.values())[:18]

        def score_fan_deck(cards6: list[dict[str, Any]]) -> tuple[bool, float, dict[str, Any]]:
            tot_fan = sum(c["fan"] for c in cards6)
            tot_rb = sum(c["rb"] for c in cards6)
            tot_stat = sum(c["stat"] for c in cards6)
            tot_sp = sum(c["sp"] for c in cards6)
            tot_te = sum(c.get("te", 0) for c in cards6)
            spd_cnt = sum(1 for c in cards6 if c["type"] == 0)
            wit_cnt = sum(1 for c in cards6 if c["type"] == 4)
            stam_cnt = sum(1 for c in cards6 if c["type"] == 1)

            meets_fan = tot_fan >= min_fan_bonus
            shape_adj = (8.0 if spd_cnt in (2, 3) else 0.0) + (10.0 if wit_cnt >= 2 else 0.0)
            if legacy_stam_stars < 7 and stam_cnt == 0:
                shape_adj -= 12.0

            rb_bp = 30.0 if tot_rb >= 50 else (15.0 if tot_rb >= 45 else 0.0)
            if fan_priority == "fan":
                val = tot_fan * 10.0 + tot_rb * 2.0 + tot_stat * 0.35 + shape_adj
            elif fan_priority == "race":
                val = tot_rb * 12.0 + rb_bp + tot_fan * 1.5 + tot_stat * 0.45 + shape_adj
            else:
                val = tot_fan * 4.5 + tot_rb * 6.5 + rb_bp + tot_stat * 0.50 + tot_sp * 5.0 + shape_adj

            type_counts = defaultdict(int)
            for c in cards6:
                type_counts[c["type"]] += 1
            tpl_str = " / ".join(f"{cnt} {TRAIN_TYPE_NAMES[t]}" for t, cnt in sorted(type_counts.items()))

            return meets_fan, val, {
                "score": round(val, 1),
                "meets_min_fan": meets_fan,
                "min_fan_bonus": min_fan_bonus,
                "template": f"MANT Fan [{fan_priority.upper()}] ({tpl_str})",
                "cards": sorted(cards6, key=lambda c: (c["is_borrow"], c["type"], -c["fan"], -c["rb"])),
                "total_rb": tot_rb,
                "total_fan": tot_fan,
                "total_sp": tot_sp,
                "total_te": tot_te,
            }

        best_valid: tuple[float, dict[str, Any]] | None = None
        best_fallback: tuple[int, float, dict[str, Any]] | None = None

        def eval_combo(deck: list[dict[str, Any]]):
            nonlocal best_valid, best_fallback
            if len({c["chara"] for c in deck}) < 6 or sum(1 for c in deck if c["type"] == 0) < min_speed_cards:
                return
            meets, val, obj = score_fan_deck(deck)
            if meets:
                if best_valid is None or val > best_valid[0]:
                    best_valid = (val, obj)
            else:
                key = (obj["total_fan"], val)
                if best_fallback is None or key > (best_fallback[0], best_fallback[1]):
                    best_fallback = (obj["total_fan"], val, obj)

        if allow_borrow and borrow_pool:
            for bcard in borrow_pool:
                rem = [c for c in cand_owned if c["chara"] != bcard["chara"]]
                if fan_priority == "fan":
                    rem.sort(key=lambda c: (c["fan"], c["rb"], c["stat"]), reverse=True)
                elif fan_priority == "race":
                    rem.sort(key=lambda c: (c["rb"], c["fan"], c["stat"]), reverse=True)
                else:
                    rem.sort(key=lambda c: (c["fan"] * 1.2 + c["rb"] * 2.0 + c["stat"] * 0.25), reverse=True)
                for comb in itertools.combinations(rem[:13], 5):
                    eval_combo([bcard, *comb])
        else:
            for comb in itertools.combinations(cand_owned[:14], 6):
                eval_combo(list(comb))

        return best_valid[1] if best_valid is not None else (best_fallback[2] if best_fallback is not None else None)

    if goal == "cm":
        # Grand Masters CM Deck Recommender: 2 Spd / 2 Wit / 1 Group (Progenitors) / 1 Flex
        # Heavily values Training Effectiveness (TE), Mood Effect, Hint Lv, Race Bonus, and CM style synergy
        preset = CM_PRESETS[cm_preset]
        if preset["is_long"]:
            templates = [
                ("GM Long (2 Spd / 2 Wit / 1 Grp / 1 Stam)", {0: 2, 4: 2, 6: 1, 1: 1}),
                ("GM Long (2 Spd / 1 Wit / 1 Grp / 2 Stam)", {0: 2, 4: 1, 6: 1, 1: 2}),
            ]
        else:
            templates = [
                ("GM Standard (2 Spd / 2 Wit / 1 Grp / 1 Pow)",  {0: 2, 4: 2, 6: 1, 2: 1}),
                ("GM High-TE (2 Spd / 2 Wit / 1 Grp / 1 Guts)",  {0: 2, 4: 2, 6: 1, 3: 1}),
                ("GM 3-Wit (2 Spd / 3 Wit / 1 Grp)",             {0: 2, 4: 3, 6: 1}),
            ]

        by_type_owned: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for c in eligible_owned:
            by_type_owned[c["type"]].append(c)
        for t, lst in by_type_owned.items():
            lst.sort(key=lambda c: (c["gm"], c.get("te", 0), c["stat"]), reverse=True)
            by_type_owned[t] = lst[:6]

        best_gm: dict[str, Any] | None = None

        def score_gm_deck(cards6: list[dict[str, Any]], tpl_name: str) -> dict[str, Any]:
            tot_rb = sum(c["rb"] for c in cards6)
            tot_fan = sum(c["fan"] for c in cards6)
            tot_sp = sum(c["sp"] for c in cards6)
            tot_te = sum(c.get("te", 0) for c in cards6)
            tot_gm = sum(c["gm"] for c in cards6)

            # Style-specific key gold skill synergy bonuses for Grand Masters CM
            synergy = 0.0
            ids = {c["id"] for c in cards6}
            if 30137 in ids:
                synergy += 35.0  # Progenitors & Guides mandatory link
            if 30134 in ids:
                synergy += 22.0  # Mejiro Ramonu (20% TE + Lv4 hints)
            if cm_style == "end":
                if 30077 in ids and t_chara == 1057:
                    synergy += 26.0  # Admire Vega Power = ONLY Daring Strike source for Mr. C.B. + 20% TE!
                elif 30097 in ids and t_chara != 1057:
                    synergy += 24.0  # Mr. C.B. Wit = Daring Strike for non-C.B. End Closers
                if 30028 in ids:
                    synergy += 14.0  # Kitasan Black (15% TE + Professor of Curvature)
                if 20046 in ids:
                    synergy += 8.0   # Sweep Tosho Wit SR (10% TE, 10% RB, End Closer skills + Slipstream)
                if 20014 in ids:
                    synergy += 6.0   # Narita Taishin Spd SR (10% TE, End Closer Corners + Masterful Gambit)
                if 20037 in ids:
                    synergy += 7.0   # Fine Motion Pow SR (10% TE, Right-Handed + Nimble Navigator)

            score = tot_gm + tot_te * 0.9 + tot_rb * 0.4 + synergy
            # Sort cards by Hint Level descending (recommended slot order for Blue Goddess!)
            ordered = sorted(cards6, key=lambda c: (-c.get("hint_lv", 0), c["is_borrow"], c["type"], -c["gm"]))
            return {
                "score": round(score, 1),
                "meets_min_fan": True,
                "min_fan_bonus": 0,
                "template": tpl_name,
                "cards": ordered,
                "total_rb": tot_rb,
                "total_fan": tot_fan,
                "total_sp": tot_sp,
                "total_te": tot_te,
            }

        def try_gm_tpl(tpl_name: str, reqs: dict[int, int], fixed_borrow: dict[str, Any] | None):
            nonlocal best_gm
            rem_reqs = dict(reqs)
            used_charas = set()
            if fixed_borrow:
                bt = fixed_borrow["type"]
                if rem_reqs.get(bt, 0) <= 0:
                    return
                rem_reqs[bt] -= 1
                used_charas.add(fixed_borrow["chara"])
            choices = []
            for t, cnt in rem_reqs.items():
                if cnt <= 0:
                    continue
                avail = [c for c in by_type_owned.get(t, []) if c["chara"] not in used_charas]
                if len(avail) < cnt:
                    return
                choices.append(list(itertools.combinations(avail, cnt)))
            for prod in itertools.product(*choices):
                deck = [fixed_borrow] if fixed_borrow else []
                for grp in prod:
                    deck.extend(grp)
                if len({c["chara"] for c in deck}) < 6:
                    continue
                scored = score_gm_deck(deck, tpl_name)
                if best_gm is None or scored["score"] > best_gm["score"]:
                    best_gm = scored

        for tpl_name, reqs in templates:
            if allow_borrow and borrow_pool:
                for bcard in borrow_pool:
                    try_gm_tpl(tpl_name, reqs, bcard)
            else:
                try_gm_tpl(tpl_name, reqs, None)
        return best_gm

    # --- Team Trials Witmaxxing ---
    if tt_slot == "long":
        templates = [
            ("TT Witmax Long (1 Pal / 2 Spd / 2 Wit / 1 Stam)", {5: 1, 0: 2, 4: 2, 1: 1}),
            ("TT Witmax Long (1 Grp / 2 Spd / 2 Wit / 1 Stam)", {6: 1, 0: 2, 4: 2, 1: 1}),
            ("TT Witmax Long (2 Spd / 3 Wit / 1 Stam)",         {0: 2, 4: 3, 1: 1}),
        ]
    else:
        templates = [
            ("TT Witmax (1 Grp / 2 Spd / 3 Wit)",     {6: 1, 0: 2, 4: 3}),
            ("TT Witmax (1 Pal / 2 Spd / 3 Wit)",     {5: 1, 0: 2, 4: 3}),
            ("TT Witmax (1 Grp / 1 Spd / 4 Wit)",     {6: 1, 0: 1, 4: 4}),
            ("TT Witmax (1 Pal / 1 Spd / 4 Wit)",     {5: 1, 0: 1, 4: 4}),
            ("TT Witmax (2 Spd / 4 Wit — No Pal)",    {0: 2, 4: 4}),
        ]

    by_type_owned: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for c in eligible_owned:
        by_type_owned[c["type"]].append(c)
    for t, lst in by_type_owned.items():
        lst.sort(key=lambda c: (c["tt"] * 1.2 + c["sp"] * 18 + c["stat"] * 0.4), reverse=True)
        by_type_owned[t] = lst[:5]

    best_tt: dict[str, Any] | None = None

    def score_tt_deck(cards6: list[dict[str, Any]], tpl_name: str) -> dict[str, Any]:
        tot_rb = sum(c["rb"] for c in cards6)
        tot_fan = sum(c["fan"] for c in cards6)
        tot_sp = sum(c["sp"] for c in cards6)
        tot_te = sum(c.get("te", 0) for c in cards6)
        tot_stat = sum(c["stat"] for c in cards6)
        tot_tt = sum(c["tt"] for c in cards6)
        wit_cnt = sum(1 for c in cards6 if c["type"] == 4)
        pal_cnt = sum(1 for c in cards6 if c["type"] in (5, 6))
        score = tot_tt * 1.15 + tot_sp * 18.0 + tot_stat * 0.35 + wit_cnt * 7.0 + pal_cnt * 12.0 + tot_rb * 0.3
        return {
            "score": round(score, 1),
            "meets_min_fan": True,
            "min_fan_bonus": 0,
            "template": tpl_name,
            "cards": sorted(cards6, key=lambda c: (c["is_borrow"], c["type"], -c["tt"])),
            "total_rb": tot_rb,
            "total_fan": tot_fan,
            "total_sp": tot_sp,
            "total_te": tot_te,
        }

    def try_tt_template(tpl_name: str, reqs: dict[int, int], fixed_borrow: dict[str, Any] | None):
        nonlocal best_tt
        rem_reqs = dict(reqs)
        used_charas = set()
        if fixed_borrow:
            bt = fixed_borrow["type"]
            if rem_reqs.get(bt, 0) <= 0:
                return
            rem_reqs[bt] -= 1
            used_charas.add(fixed_borrow["chara"])
        choices = []
        for t, cnt in rem_reqs.items():
            if cnt <= 0:
                continue
            avail = [c for c in by_type_owned.get(t, []) if c["chara"] not in used_charas]
            if len(avail) < cnt:
                return
            choices.append(list(itertools.combinations(avail, cnt)))
        for prod in itertools.product(*choices):
            deck = [fixed_borrow] if fixed_borrow else []
            for grp in prod:
                deck.extend(grp)
            if len({c["chara"] for c in deck}) < 6:
                continue
            scored = score_tt_deck(deck, tpl_name)
            if best_tt is None or scored["score"] > best_tt["score"]:
                best_tt = scored

    for tpl_name, reqs in templates:
        if allow_borrow and borrow_pool:
            for bcard in borrow_pool:
                try_tt_template(tpl_name, reqs, bcard)
        else:
            try_tt_template(tpl_name, reqs, None)

    return best_tt


def print_support_deck(deck: dict[str, Any] | None, header: str):
    print(f"\n  [Recommended Support Deck — {header}]")
    if not deck:
        print("    (Could not assemble a full 6-card deck from available cards.)")
        return
    warn = ""
    if not deck.get("meets_min_fan", True):
        warn = f"  ⚠ BELOW {deck['min_fan_bonus']}% FAN TARGET (best possible with current box)"
    print(f"    Archetype: {deck['template']}{warn}")
    print(f"    Totals   : Total TE = {deck.get('total_te', 0)}% | Race Bonus = {deck['total_rb']}% | Fan Bonus = {deck['total_fan']}% | Skill Pt Bonus = +{deck['total_sp']}")
    for c in deck["cards"]:
        t_lbl = TRAIN_TYPE_NAMES.get(c["type"], "?")
        tag = "FRIEND" if c["is_borrow"] else f"OWN LB{c['lb']}"
        print(f"      - [{t_lbl:<4}] {c['name']:<48} ({tag:<7} | TE:{c.get('te',0):2d}% RB:{c['rb']:2d}% Fan:{c['fan']:2d}% SP:+{c['sp']}) — {c['note']}")


# ---------------------------------------------------------------------------
# Legacy Helpers, API Borrow Search & Combo Scoring
# ---------------------------------------------------------------------------
def upgraded_apt(base: int, pink_stars: int) -> int:
    if pink_stars >= 10:
        steps = 4
    elif pink_stars >= 7:
        steps = 3
    elif pink_stars >= 4:
        steps = 2
    elif pink_stars >= 1:
        steps = 1
    else:
        steps = 0
    return min(7, base + steps)


def fmt_sparks(spark_map: dict[int, int], names: dict[int, str]) -> str:
    return ", ".join(
        f"{v}★{names.get(k, str(k))}"
        for k, v in sorted(spark_map.items(), key=lambda kv: -kv[1])
        if v > 0
    )


def _to_chara_id(raw_id: int) -> int:
    return raw_id // 100 if raw_id >= 100000 else raw_id


def _to_card_id(raw_id: int) -> int:
    return raw_id if raw_id >= 100000 else (raw_id * 100 + 1 if raw_id >= 1000 else raw_id)


def _load_umamoe_env(data_dir: Path) -> tuple[str, str]:
    if load_dotenv:
        for env_p in (data_dir / ".env", Path(".env")):
            if env_p.exists():
                load_dotenv(env_p, override=True)
                break
    else:
        for env_p in (data_dir / ".env", Path(".env")):
            if env_p.exists():
                for line in env_p.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
                break

    base_url = os.environ.get("UMAMOE_API_BASE_URL", "https://uma.moe").strip().rstrip("/")
    api_key = os.environ.get("UMAMOE_API_KEY", "").strip().strip('"').strip("'")
    if not api_key:
        raise SystemExit("UMAMOE_API_KEY not found in .env or environment (required for --source borrow).")
    return f"{base_url}/api/v3/search", api_key


def _decode_umamoe_sparks_adaptive(raw_list: list[Any]) -> dict[int, int]:
    out: dict[int, int] = defaultdict(int)
    for entry in raw_list or []:
        if isinstance(entry, int):
            if entry >= 100:
                t, st = divmod(entry, 100)
                if 1 <= st <= 9:
                    out[t] += st
        elif isinstance(entry, dict):
            t = int(entry.get("type") or entry.get("id") or 0)
            st = int(entry.get("stars") or entry.get("value") or 0)
            if t and st:
                out[t] += st
    return dict(out)


def fetch_umamoe_borrows(
    catalog: GameCatalog,
    trainee_cid: int,
    goal: str,
    tt_slot: str,
    cm_preset: str = "cm23",
    cm_style: str = "end",
    data_dir: Path = Path("."),
    max_followers: int = 999,
    limit: int = 60,
    debug_api: bool = False,
) -> list[dict[str, Any]]:
    if requests is None:
        raise SystemExit("The 'requests' package is required for --source borrow. Run: pip install requests python-dotenv")

    search_url, api_key = _load_umamoe_env(data_dir)
    headers = {
        "X-API-Key": api_key,
        "Accept": "application/json",
        "User-Agent": "uma-legacy-optimizer/1.0",
    }
    session = requests.Session()
    trainee_chara = _to_chara_id(trainee_cid)

    def api_get(params: dict[str, Any], tag: str) -> list[dict[str, Any]]:
        try:
            resp = session.get(search_url, headers=headers, params=params, timeout=20)
        except requests.RequestException as exc:
            print(f"  [uma.moe {tag}] Network error: {exc}")
            return []
        if not resp.ok:
            print(f"  [uma.moe {tag}] HTTP {resp.status_code}: {resp.text[:250]}")
            return []
        try:
            payload = resp.json()
        except ValueError:
            print(f"  [uma.moe {tag}] Non-JSON response: {resp.text[:250]}")
            return []
        items = payload.get("items") or []
        if debug_api:
            print(f"  [DEBUG uma.moe {tag}] URL={resp.url}")
            print(f"  [DEBUG uma.moe {tag}] total={payload.get('total')} returned={len(items)}")
        return items

    probe_items = api_get({"search_type": "inheritance", "page": 0, "limit": 3, "max_follower_num": max_followers}, "probe")
    if not probe_items:
        print("  [uma.moe] Probe returned 0 items. Re-run with --debug-api to inspect the response.")
        return []

    sample_inh = probe_items[0].get("inheritance") or {}
    sample_mp = int(sample_inh.get("main_parent_id") or 0)
    uses_card_id = sample_mp >= 100000
    if debug_api:
        print(f"  [DEBUG uma.moe sample] id_mode={'6-digit card_id' if uses_card_id else '4-digit chara_id'} | sample_inh={sample_inh}")

    def fmt_id(cid: int) -> int:
        return cid if uses_card_id else _to_chara_id(cid)

    if goal == "fan":
        raw_parents = BORROW_PARENTS_FAN
    elif goal == "cm":
        raw_parents = CM_PRESETS[cm_preset]["borrow_parents"].get(cm_style, CM_PRESETS[cm_preset]["borrow_parents"]["end"])
    else:
        raw_parents = BORROW_PARENTS_TT

    parent_ids = [pid for pid in raw_parents if _to_chara_id(pid) != trainee_chara]
    borrows: dict[str, dict[str, Any]] = {}

    def ingest(items: list[dict[str, Any]], fallback_pid: int):
        for item in items:
            inh = item.get("inheritance") or {}
            acc = str(item.get("account_id", ""))
            if not acc or acc in borrows:
                continue
            raw_mp = int(inh.get("main_parent_id") or fallback_pid)
            mcid = _to_card_id(raw_mp)
            mchara = _to_chara_id(raw_mp)
            gp = {
                _to_chara_id(int(inh.get("parent_left_id") or 0)),
                _to_chara_id(int(inh.get("parent_right_id") or 0)),
            } - {0}
            mname = catalog.uma_db[mcid][0] if mcid in catalog.uma_db else f"Uma #{raw_mp}"
            borrows[acc] = {
                "source": "borrow",
                "id": acc,
                "label": f"BORROW {acc} ({item.get('trainer_name', '?')}) {mname}",
                "card_id": mcid,
                "chara_id": mchara,
                "gp_charas": gp,
                "blues": _decode_umamoe_sparks_adaptive(inh.get("blue_sparks", [])),
                "pinks": _decode_umamoe_sparks_adaptive(inh.get("pink_sparks", [])),
                "white_groups": _decode_umamoe_sparks_adaptive(inh.get("white_sparks", [])),
                "whites_main": int(inh.get("main_white_count") or 0),
                "whites_total": int(inh.get("white_count") or 0),
                "wins": int(inh.get("win_count") or 0),
                "saddles": set(),
                "affinity_api": int(inh.get("affinity_score") or 0),
            }

    for pid in parent_ids:
        params: dict[str, Any] = {
            "search_type": "inheritance",
            "page": 0,
            "limit": limit,
            "max_follower_num": max_followers,
            "main_parent_id": fmt_id(pid),
            "exclude_parent_id": fmt_id(trainee_cid),
            "player_chara_id": fmt_id(trainee_cid),
            "blue_sparks_9star": "true",
            "min_white_count": 10 if goal == "fan" else 14,
            "sort_by": "affinity_score",
            "sort_order": "desc",
        }
        items = api_get(params, f"parent={fmt_id(pid)}")
        if not items:
            relaxed = {
                "search_type": "inheritance",
                "page": 0,
                "limit": limit,
                "max_follower_num": max_followers,
                "main_parent_id": fmt_id(pid),
                "blue_sparks_9star": "true",
            }
            items = api_get(relaxed, f"parent={fmt_id(pid)}-relaxed")
        ingest(items, pid)

    if not borrows:
        broad = api_get(
            {"search_type": "inheritance", "page": 0, "limit": 100, "max_follower_num": max_followers, "blue_sparks_9star": "true"},
            "broad-fallback",
        )
        ingest(broad, 0)

    if debug_api:
        print(f"  [DEBUG uma.moe] Total unique borrow records fetched for {catalog.uma_db[trainee_cid][0]}: {len(borrows)}")
    return list(borrows.values())


def stratified_pool(vets: list[dict], key_fn, per_chara: int = 6) -> list[dict]:
    by_ch: dict[int, list[dict]] = defaultdict(list)
    for v in vets:
        by_ch[v["chara_id"]].append(v)
    pool = []
    for lst in by_ch.values():
        lst.sort(key=key_fn, reverse=True)
        pool.extend(lst[:per_chara])
    return pool


def combine_sparks(p1: dict, p2: dict) -> tuple[dict[int, int], dict[int, int]]:
    blues: dict[int, int] = defaultdict(int, p1["blues"])
    pinks: dict[int, int] = defaultdict(int, p1["pinks"])
    for k, v in p2["blues"].items():
        blues[k] += v
    for k, v in p2["pinks"].items():
        pinks[k] += v
    return dict(blues), dict(pinks)


def valid_trio(trainee_cid: int, p1: dict, p2: dict) -> bool:
    t_ch = trainee_cid // 100
    return p1["chara_id"] != t_ch and p2["chara_id"] != t_ch and p1["chara_id"] != p2["chara_id"]


def score_fan_combo(catalog: GameCatalog, trainee_cid: int, p1: dict, p2: dict) -> dict | None:
    if not valid_trio(trainee_cid, p1, p2):
        return None
    name, apts, _, style = catalog.uma_db[trainee_cid]
    turf, dirt, sprint, mile, med, lng, *_ = apts
    blues, pinks = combine_sparks(p1, p2)

    u_turf = upgraded_apt(turf, pinks.get(11, 0))
    u_dirt = upgraded_apt(dirt, pinks.get(12, 0))
    u_sprint = upgraded_apt(sprint, pinks.get(31, 0))
    u_mile = upgraded_apt(mile, pinks.get(32, 0))
    u_med = upgraded_apt(med, pinks.get(33, 0))
    u_long = upgraded_apt(lng, pinks.get(34, 0))

    apt_score = (
        (30 if u_turf >= 7 else u_turf * 3.0)
        + (48 if u_dirt >= 7 else (28 if u_dirt == 6 else u_dirt * 3.0))
        + (24 if u_mile >= 7 else u_mile * 2.5)
        + (34 if u_med >= 7 else u_med * 3.5)
        + (38 if u_long >= 7 else (22 if u_long == 6 else u_long * 2.5))
        + (12 if u_sprint >= 6 else u_sprint * 1.5)
    )
    blue_score = blues.get(2, 0) * 3.4 + blues.get(3, 0) * 2.2 + blues.get(1, 0) * 2.0 + blues.get(5, 0) * 1.3 + blues.get(4, 0) * 0.6

    if p1["saddles"] and p2["saddles"]:
        shared_g1 = len(p1["saddles"] & p2["saddles"])
        aff_score = shared_g1 * 1.1 + (p1["wins"] + p2["wins"]) * 0.25
    else:
        shared_g1 = 0
        aff_score = ((p1["affinity_api"] or 0) + (p2["affinity_api"] or 0)) * 0.18 + (p1["wins"] + p2["wins"]) * 0.45

    white_score = (p1["whites_total"] + p2["whites_total"]) * 0.65
    uniq_map = STYLE_UNIQUE_BONUS.get(style, {})
    uniq_score = uniq_map.get(p1["card_id"], 0) + uniq_map.get(p2["card_id"], 0)
    omni_bonus = (10.0 if (turf >= 7 and dirt >= 4 and mile >= 6 and med >= 6) else 0.0) + (4.0 if style in ("front", "pace") else 0.0)

    total = apt_score + blue_score + aff_score + white_score + uniq_score + omni_bonus
    apt_summary = f"T:{APT_GRADE[u_turf]} D:{APT_GRADE[u_dirt]} S:{APT_GRADE[u_sprint]} Mi:{APT_GRADE[u_mile]} Me:{APT_GRADE[u_med]} L:{APT_GRADE[u_long]}"
    return {
        "score": round(total, 1),
        "trainee": name,
        "trainee_cid": trainee_cid,
        "p1": p1,
        "p2": p2,
        "detail": apt_summary,
        "blues": fmt_sparks(blues, BLUE_NAMES),
        "pinks": fmt_sparks(pinks, PINK_NAMES),
        "stam_stars": blues.get(2, 0),
        "whites": p1["whites_total"] + p2["whites_total"],
        "shared_g1": shared_g1,
        "matched_whites": [],
    }


def score_cm_combo(catalog: GameCatalog, trainee_cid: int, cm_preset: str, cm_style: str, p1: dict, p2: dict) -> dict | None:
    if not valid_trio(trainee_cid, p1, p2):
        return None
    preset = CM_PRESETS[cm_preset]
    name, apts, _, _ = catalog.uma_db[trainee_cid]
    blues, pinks = combine_sparks(p1, p2)

    surf_pink, surf_idx = preset["surface_pink"], preset["surface_idx"]
    dist_pink, dist_idx = preset["dist_pink"], preset["dist_idx"]
    style_pink, style_idx = STYLE_PINK_MAP[cm_style], STYLE_APT_IDX[cm_style]

    u_surf = upgraded_apt(apts[surf_idx], pinks.get(surf_pink, 0))
    u_dist = upgraded_apt(apts[dist_idx], pinks.get(dist_pink, 0))
    u_style = upgraded_apt(apts[style_idx], pinks.get(style_pink, 0))
    if u_surf < 7 or u_dist < 7 or u_style < 7:
        return None  # Must start at A in surface, distance, and running style

    # 1. Blue sparks weighted for CM (Power + Stamina for CM23 GM, Stamina + Power for Long CM24)
    bw = preset["blue_weights"]
    blue_score = sum(blues.get(k, 0) * w for k, w in bw.items())

    # 2. Pink sparks for Distance S (most valuable!), Turf S, Style S
    pink_score = pinks.get(dist_pink, 0) * 5.0 + pinks.get(surf_pink, 0) * 2.2 + pinks.get(style_pink, 0) * 1.5

    # 3. Parent Unique skill synergy (e.g. Mejiro Dober + Special Week / Ryan / Rudolf / Oguri for CM23 End Closer)
    uniq_map = preset["parent_uniques"].get(cm_style, {})
    uniq_score = uniq_map.get(p1["card_id"], 0) + uniq_map.get(p2["card_id"], 0)

    # 4. Target CM white sparks (accels, mid-race, track greens, GM spark)
    w_weights = preset["white_weights"]
    comb_w: dict[int, int] = defaultdict(int, p1.get("white_groups", {}))
    for g, st in p2.get("white_groups", {}).items():
        comb_w[g] += st
    target_w_score = 0.0
    matched_names = []
    for g, w in w_weights.items():
        st = comb_w.get(g, 0)
        if st > 0:
            target_w_score += min(st, 6) * (w * 0.65)
            matched_names.append(f"{catalog.factor_names.get(g, str(g))}({st}★)")
    raw_white_score = (p1["whites_total"] + p2["whites_total"]) * 0.35

    # 5. Exact master.mdb base affinity + shared G1 wins / API affinity
    base_aff = catalog.pair_base_affinity(trainee_cid // 100, p1, p2)
    if p1["saddles"] and p2["saddles"]:
        shared_g1 = len(p1["saddles"] & p2["saddles"])
        aff_score = base_aff * 0.45 + shared_g1 * 1.2 + (p1["wins"] + p2["wins"]) * 0.18
    else:
        shared_g1 = 0
        api_aff = (p1["affinity_api"] or 0) + (p2["affinity_api"] or 0)
        aff_score = base_aff * 0.45 + api_aff * 0.16 + (p1["wins"] + p2["wins"]) * 0.30

    total = blue_score + pink_score + uniq_score + target_w_score + raw_white_score + aff_score
    detail = f"{cm_preset.upper()} {cm_style.title()} | {PINK_NAMES[dist_pink]}:{pinks.get(dist_pink,0)}★ BaseAff:{base_aff}"
    return {
        "score": round(total, 1),
        "trainee": name,
        "trainee_cid": trainee_cid,
        "p1": p1,
        "p2": p2,
        "detail": detail,
        "blues": fmt_sparks(blues, BLUE_NAMES),
        "pinks": fmt_sparks(pinks, PINK_NAMES),
        "stam_stars": blues.get(2, 0),
        "whites": p1["whites_total"] + p2["whites_total"],
        "shared_g1": shared_g1,
        "matched_whites": matched_names[:8],
    }


def score_tt_combo(catalog: GameCatalog, trainee_cid: int, slot_key: str, p1: dict, p2: dict) -> dict | None:
    if not valid_trio(trainee_cid, p1, p2):
        return None
    name, apts, growth, style = catalog.uma_db[trainee_cid]
    slot_lbl, surf_pink, surf_idx, dist_pink, dist_idx = TT_SLOTS[slot_key]
    blues, pinks = combine_sparks(p1, p2)

    if upgraded_apt(apts[surf_idx], pinks.get(surf_pink, 0)) < 7 or upgraded_apt(apts[dist_idx], pinks.get(dist_pink, 0)) < 7:
        return None

    if slot_key == "long":
        blue_score = blues.get(5, 0) * 4.5 + blues.get(2, 0) * 3.5 + blues.get(1, 0) * 3.0 + blues.get(3, 0) * 2.0 + blues.get(4, 0) * 1.0
    else:
        blue_score = blues.get(5, 0) * 5.2 + blues.get(1, 0) * 3.2 + blues.get(3, 0) * 2.5 + blues.get(2, 0) * 1.4 + blues.get(4, 0) * 1.0

    pink_s_score = pinks.get(dist_pink, 0) * 3.5 + pinks.get(surf_pink, 0) * 2.0
    white_score = (p1["whites_total"] + p2["whites_total"]) * 1.45

    if p1["saddles"] and p2["saddles"]:
        shared_g1 = len(p1["saddles"] & p2["saddles"])
        aff_score = shared_g1 * 0.9
    else:
        shared_g1 = 0
        aff_score = ((p1["affinity_api"] or 0) + (p2["affinity_api"] or 0)) * 0.18

    growth_score = growth[4] * 1.5 + growth[0] * 0.8 + growth[2] * 0.4
    uniq_map = STYLE_UNIQUE_BONUS.get(style, {})
    uniq_score = (uniq_map.get(p1["card_id"], 0) + uniq_map.get(p2["card_id"], 0)) * 0.6

    total = blue_score + pink_s_score + white_score + aff_score + growth_score + uniq_score
    return {
        "score": round(total, 1),
        "trainee": name,
        "trainee_cid": trainee_cid,
        "p1": p1,
        "p2": p2,
        "detail": f"{slot_lbl} | Spd+{growth[0]}% Wit+{growth[4]}%",
        "blues": fmt_sparks(blues, BLUE_NAMES),
        "pinks": fmt_sparks(pinks, PINK_NAMES),
        "stam_stars": blues.get(2, 0),
        "whites": p1["whites_total"] + p2["whites_total"],
        "shared_g1": shared_g1,
        "matched_whites": [],
    }


def print_results_with_deck(
    title: str,
    rows: list[dict],
    top_n: int,
    owned_supports: list[dict],
    catalog: GameCatalog,
    goal: str,
    fan_priority: str,
    min_fan_bonus: int,
    min_speed_cards: int,
    tt_slot: str,
    cm_preset: str,
    cm_style: str,
    allow_sup_borrow: bool,
):
    print(f"\n=== {title} ===")
    if not rows:
        print("  (No valid setups matched.)")
        return
    for idx, r in enumerate(rows[:top_n], start=1):
        print(f" {idx:2d}. [{r['score']:5.1f}] {r['trainee']:<24} | {r['detail']} | Wht:{r['whites']:2d} G1:{r['shared_g1']:2d}")
        print(f"      P1: {r['p1']['label']} (W:{r['p1']['wins']}, Wht:{r['p1']['whites_total']})")
        print(f"      P2: {r['p2']['label']} (W:{r['p2']['wins']}, Wht:{r['p2']['whites_total']})")
        print(f"      Blue: [{r['blues']}] | Pink: [{r['pinks']}]")
        if r.get("matched_whites"):
            print(f"      Key CM Whites: {', '.join(r['matched_whites'])}")

    top_row = rows[0]
    deck = recommend_support_deck(
        owned_supports=owned_supports,
        catalog=catalog,
        trainee_cid=top_row["trainee_cid"],
        goal=goal,
        fan_priority=fan_priority,
        min_fan_bonus=min_fan_bonus,
        min_speed_cards=min_speed_cards,
        tt_slot=tt_slot,
        cm_preset=cm_preset,
        cm_style=cm_style,
        legacy_stam_stars=top_row["stam_stars"],
        allow_borrow=allow_sup_borrow,
    )
    print_support_deck(deck, f"{top_row['trainee']} ({top_row['stam_stars']}★ Stam from legacies)")


def main(args):
    data_dir = Path(args.data_dir)
    mdb_path = Path(args.master_mdb) if args.master_mdb else GameCatalog.auto_find_master_mdb(data_dir)
    catalog = GameCatalog(mdb_path)

    cards = json.loads((data_dir / "card_data.json").read_text(encoding="utf-8"))
    owned_cids = [int(c["card_id"]) for c in cards]
    vets, raw_vets = load_own_veterans(data_dir / "trained_chara_data.json", catalog)
    catalog.infer_missing_trainees(owned_cids, raw_vets)
    owned_supports = load_owned_supports(data_dir / "support_card_data.json", catalog, use_current_level=args.use_current_level)
    allow_sup_borrow = args.support_borrow == "auto"

    if catalog.from_mdb:
        print(f"[Catalog] Loaded exact game data from master.mdb: {catalog.mdb_path}")
    else:
        print("[Catalog] master.mdb not found; using general fallback tables + umadump inference.")

    if args.trainee.lower() != "all":
        q = args.trainee.lower()
        owned_cids = [cid for cid in owned_cids if q in catalog.uma_db[cid][0].lower() or q == str(cid)]
        if not owned_cids:
            raise SystemExit(f"No owned Uma matched --trainee '{args.trainee}'.")

    if args.deck_only:
        targets = owned_cids[:5]
        slots = [args.tt_slot] if (args.goal == "tt" and args.tt_slot != "all") else (list(TT_SLOTS.keys()) if args.goal == "tt" else ["mile"])
        for cid in targets:
            for sk in slots:
                deck = recommend_support_deck(
                    owned_supports=owned_supports,
                    catalog=catalog,
                    trainee_cid=cid,
                    goal=args.goal,
                    fan_priority=args.fan_priority,
                    min_fan_bonus=args.min_fan_bonus,
                    min_speed_cards=args.min_speed_cards,
                    tt_slot=sk,
                    cm_preset=args.cm_preset,
                    cm_style=args.cm_style,
                    legacy_stam_stars=args.assumed_stam_stars,
                    allow_borrow=allow_sup_borrow,
                )
                if args.goal == "fan":
                    lbl = f"{catalog.uma_db[cid][0]} — MANT Fan Run"
                elif args.goal == "cm":
                    lbl = f"{catalog.uma_db[cid][0]} — {CM_PRESETS[args.cm_preset]['label']} ({args.cm_style.title()})"
                else:
                    lbl = f"{catalog.uma_db[cid][0]} — TT {TT_SLOTS[sk][0]}"
                print_support_deck(deck, lbl)
        return

    print(
        f"Loaded {len(cards)} owned Umas, {len(vets)} veterans, {len(owned_supports)} SR/SSR supports | "
        f"Goal={args.goal.upper()} | Source={args.source.upper()}"
        + (f" | FanPriority={args.fan_priority.upper()} (Min {args.min_fan_bonus}%)" if args.goal == "fan" else "")
        + (f" | Preset={args.cm_preset.upper()} Style={args.cm_style.upper()}" if args.goal == "cm" else "")
    )

    if args.goal == "fan":
        own_pool = stratified_pool(
            vets,
            lambda v: v["pinks"].get(12, 0) * 12 + v["pinks"].get(34, 0) * 4 + v["blues"].get(2, 0) * 3.5 + v["whites_total"] * 0.8 + v["wins"] * 0.5,
            per_chara=6,
        )
        if args.source in ("own", "both"):
            best_own = []
            for cid in owned_cids:
                combos = [r for i in range(len(own_pool)) for j in range(i + 1, len(own_pool)) if (r := score_fan_combo(catalog, cid, own_pool[i], own_pool[j]))]
                combos.sort(key=lambda x: -x["score"])
                best_own.extend(combos[: (args.top if len(owned_cids) == 1 else 1)])
            best_own.sort(key=lambda x: -x["score"])
            print_results_with_deck("MANT FAN FARMING — OWN LEGACIES ONLY", best_own, args.top, owned_supports, catalog, "fan", args.fan_priority, args.min_fan_bonus, args.min_speed_cards, "mile", args.cm_preset, args.cm_style, allow_sup_borrow)

        if args.source in ("borrow", "both"):
            borrow_targets = owned_cids if len(owned_cids) <= 3 else sorted(owned_cids, key=lambda cid: (catalog.uma_db[cid][1][0] >= 7, catalog.uma_db[cid][1][1] * 2 + catalog.uma_db[cid][1][3] + catalog.uma_db[cid][1][4] + catalog.uma_db[cid][1][5]), reverse=True)[:4]
            best_borrow = []
            for cid in borrow_targets:
                borrows = fetch_umamoe_borrows(catalog, cid, goal="fan", tt_slot="mile", data_dir=data_dir, max_followers=args.max_followers, debug_api=args.debug_api)
                combos = [r for p1 in own_pool for b in borrows if (r := score_fan_combo(catalog, cid, p1, b))]
                combos.sort(key=lambda x: -x["score"])
                best_borrow.extend(combos[: (args.top if len(borrow_targets) == 1 else 3)])
            best_borrow.sort(key=lambda x: -x["score"])
            print_results_with_deck("MANT FAN FARMING — 1 OWN + 1 LIVE UMA.MOE BORROW", best_borrow, args.top, owned_supports, catalog, "fan", args.fan_priority, args.min_fan_bonus, args.min_speed_cards, "mile", args.cm_preset, args.cm_style, allow_sup_borrow)

    elif args.goal == "cm":
        preset = CM_PRESETS[args.cm_preset]
        bw = preset["blue_weights"]
        dp = preset["dist_pink"]
        ww = preset["white_weights"]
        umap = preset["parent_uniques"].get(args.cm_style, {})

        def own_cm_key(v: dict) -> float:
            b_sc = sum(v["blues"].get(k, 0) * w for k, w in bw.items())
            w_sc = sum(min(v.get("white_groups", {}).get(g, 0), 6) * w * 0.6 for g, w in ww.items())
            return b_sc + v["pinks"].get(dp, 0) * 5.0 + umap.get(v["card_id"], 0) + w_sc + v["whites_total"] * 0.35 + v["wins"] * 0.25

        own_pool = stratified_pool(vets, own_cm_key, per_chara=8)

        if args.source in ("own", "both"):
            best_own = []
            for cid in owned_cids:
                combos = [r for i in range(len(own_pool)) for j in range(i + 1, len(own_pool)) if (r := score_cm_combo(catalog, cid, args.cm_preset, args.cm_style, own_pool[i], own_pool[j]))]
                combos.sort(key=lambda x: -x["score"])
                best_own.extend(combos[: (args.top if len(owned_cids) == 1 else 1)])
            best_own.sort(key=lambda x: -x["score"])
            print_results_with_deck(
                f"{preset['label']} [{args.cm_style.upper()}] — OWN LEGACIES ONLY",
                best_own, args.top, owned_supports, catalog, "cm", args.fan_priority, 0, 0, "med", args.cm_preset, args.cm_style, allow_sup_borrow
            )

        if args.source in ("borrow", "both"):
            s_idx, d_idx, st_idx = preset["surface_idx"], preset["dist_idx"], STYLE_APT_IDX[args.cm_style]
            eligible = [cid for cid in owned_cids if catalog.uma_db[cid][1][s_idx] >= 5 and catalog.uma_db[cid][1][d_idx] >= 5 and catalog.uma_db[cid][1][st_idx] >= 5]
            borrow_targets = eligible if len(owned_cids) <= 3 else eligible[:3]
            best_borrow = []
            for cid in borrow_targets:
                borrows = fetch_umamoe_borrows(catalog, cid, goal="cm", tt_slot="med", cm_preset=args.cm_preset, cm_style=args.cm_style, data_dir=data_dir, max_followers=args.max_followers, debug_api=args.debug_api)
                combos = [r for p1 in own_pool for b in borrows if (r := score_cm_combo(catalog, cid, args.cm_preset, args.cm_style, p1, b))]
                combos.sort(key=lambda x: -x["score"])
                best_borrow.extend(combos[: (args.top if len(borrow_targets) == 1 else 3)])
            best_borrow.sort(key=lambda x: -x["score"])
            print_results_with_deck(
                f"{preset['label']} [{args.cm_style.upper()}] — 1 OWN + 1 LIVE UMA.MOE BORROW",
                best_borrow, args.top, owned_supports, catalog, "cm", args.fan_priority, 0, 0, "med", args.cm_preset, args.cm_style, allow_sup_borrow
            )

    else:
        slots = list(TT_SLOTS.keys()) if args.tt_slot == "all" else [args.tt_slot]
        own_pool = stratified_pool(vets, lambda v: v["blues"].get(5, 0) * 6 + v["blues"].get(1, 0) * 3 + v["blues"].get(3, 0) * 2.5 + v["whites_total"] * 1.8 + v["wins"] * 0.3, per_chara=6)

        for slot_key in slots:
            slot_lbl = TT_SLOTS[slot_key][0].upper()
            if args.source in ("own", "both"):
                best_own = []
                for cid in owned_cids:
                    combos = [r for i in range(len(own_pool)) for j in range(i + 1, len(own_pool)) if (r := score_tt_combo(catalog, cid, slot_key, own_pool[i], own_pool[j]))]
                    combos.sort(key=lambda x: -x["score"])
                    best_own.extend(combos[: (args.top if len(owned_cids) == 1 else 1)])
                best_own.sort(key=lambda x: -x["score"])
                print_results_with_deck(f"TEAM TRIALS WITMAXXING [{slot_lbl}] — OWN LEGACIES ONLY", best_own, min(args.top, 4 if args.tt_slot == "all" else args.top), owned_supports, catalog, "tt", args.fan_priority, 0, 0, slot_key, args.cm_preset, args.cm_style, allow_sup_borrow)

            if args.source in ("borrow", "both"):
                _, _, surf_idx, _, dist_idx = TT_SLOTS[slot_key]
                eligible = [cid for cid in owned_cids if catalog.uma_db[cid][1][surf_idx] >= 5 and catalog.uma_db[cid][1][dist_idx] >= 5]
                eligible.sort(key=lambda cid: (catalog.uma_db[cid][1][surf_idx] + catalog.uma_db[cid][1][dist_idx], catalog.uma_db[cid][2][4], catalog.uma_db[cid][2][0]), reverse=True)
                borrow_targets = eligible if len(owned_cids) <= 2 else eligible[:2]
                best_borrow = []
                for cid in borrow_targets:
                    borrows = fetch_umamoe_borrows(catalog, cid, goal="tt", tt_slot=slot_key, data_dir=data_dir, max_followers=args.max_followers, debug_api=args.debug_api)
                    combos = [r for p1 in own_pool for b in borrows if (r := score_tt_combo(catalog, cid, slot_key, p1, b))]
                    combos.sort(key=lambda x: -x["score"])
                    best_borrow.extend(combos[: (args.top if len(borrow_targets) == 1 else 2)])
                best_borrow.sort(key=lambda x: -x["score"])
                print_results_with_deck(f"TEAM TRIALS WITMAXXING [{slot_lbl}] — 1 OWN + 1 LIVE BORROW", best_borrow, min(args.top, 4 if args.tt_slot == "all" else args.top), owned_supports, catalog, "tt", args.fan_priority, 0, 0, slot_key, args.cm_preset, args.cm_style, allow_sup_borrow)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Universal Umamusume Trainee + Legacy + Support Deck Optimizer")
    p.add_argument("--data-dir", default=".", help="Directory containing umadump JSONs (card_data.json, trained_chara_data.json, support_card_data.json)")
    p.add_argument("--master-mdb", default="", help="Optional path to Umamusume master.mdb (auto-detected if omitted)")
    p.add_argument("--goal", choices=["fan", "tt", "cm"], default="cm", help="'fan' = MANT Fan Farming, 'tt' = Team Trials Witmaxxing, 'cm' = Grand Masters CM Ace")
    p.add_argument("--cm-preset", choices=list(CM_PRESETS.keys()), default="cm23", help="CM preset for --goal cm (cm23 = Pisces Cup Nakayama 2000m, cm24 = Aries Cup Kyoto 3200m)")
    p.add_argument("--cm-style", choices=["front", "pace", "late", "end"], default="end", help="Target running style for --goal cm")
    p.add_argument("--fan-priority", choices=["fan", "race", "balance"], default="balance", help="Fan-run deck objective (all enforce --min-fan-bonus)")
    p.add_argument("--min-fan-bonus", type=int, default=120, help="Mandatory minimum Fan Bonus %% for --goal fan (default: 120)")
    p.add_argument("--min-speed-cards", type=int, default=1, help="Minimum Speed cards required in --goal fan decks (default: 1)")
    p.add_argument("--source", choices=["own", "borrow", "both"], default="both", help="Legacy source: 2 owned, 1 owned + 1 borrow, or both")
    p.add_argument("--support-borrow", choices=["auto", "none"], default="auto", help="'auto' = 5 owned + 1 MLB borrow, 'none' = 6 owned supports")
    p.add_argument("--use-current-level", action="store_true", help="Evaluate owned support cards at current level instead of max level for their LB")
    p.add_argument("--deck-only", action="store_true", help="Only print recommended support decks without scanning legacies")
    p.add_argument("--assumed-stam-stars", type=int, default=9, help="Assumed legacy Stamina stars when using --deck-only")
    p.add_argument("--tt-slot", choices=["all", "sprint", "mile", "med", "long", "dirt"], default="all", help="Team Trials distance slot")
    p.add_argument("--trainee", default="all", help="Owned trainee name/ID (e.g. 'mr. c.b.', '105701', 'maruzensky', or 'all')")
    p.add_argument("--max-followers", type=int, default=999, help="Max follower count for uma.moe borrows")
    p.add_argument("--top", type=int, default=6, help="Rows to print per table")
    p.add_argument("--debug-api", action="store_true", help="Print uma.moe request URLs, counts, and sample record")
    main(p.parse_args())
