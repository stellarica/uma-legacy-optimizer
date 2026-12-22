#!/usr/bin/env python3
"""
Structured JSON bridge for uma_legacy_optimizer.py.
Runs identically in:
  1. Pyodide (WebAssembly in the browser on GitHub Pages)
  2. Native Python via web_server.py (local server with master.mdb & live uma.moe borrows)

Keeps uma_legacy_optimizer.py 100% unmodified and standalone.
"""

from __future__ import annotations

import json
import os
import shlex
import time
from pathlib import Path
from typing import Any

import uma_legacy_optimizer as opt


def _clean_card(c: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": c.get("id"),
        "name": c.get("name", ""),
        "chara": c.get("chara"),
        "type": c.get("type"),
        "type_label": opt.TRAIN_TYPE_NAMES.get(c.get("type", 0), "?"),
        "lb": c.get("lb", 0),
        "rarity": c.get("rarity", 0),
        "is_borrow": bool(c.get("is_borrow", False)),
        "te": c.get("te", 0),
        "rb": c.get("rb", 0),
        "fan": c.get("fan", 0),
        "sp": c.get("sp", 0),
        "gm": round(float(c.get("gm", 0.0)), 1),
        "hint_lv": c.get("hint_lv", 0),
        "hint_freq": c.get("hint_freq", 0),
        "note": c.get("note", ""),
    }


def _clean_deck(deck: dict[str, Any] | None) -> dict[str, Any] | None:
    if not deck:
        return None
    return {
        "score": deck.get("score", 0.0),
        "template": deck.get("template", ""),
        "meets_min_fan": bool(deck.get("meets_min_fan", True)),
        "min_fan_bonus": deck.get("min_fan_bonus", 0),
        "total_te": deck.get("total_te", 0),
        "total_rb": deck.get("total_rb", 0),
        "total_fan": deck.get("total_fan", 0),
        "total_sp": deck.get("total_sp", 0),
        "covered_debuffs": list(deck.get("covered_debuffs") or []),
        "covered_whites": list(deck.get("covered_whites") or []),
        "cards": [_clean_card(c) for c in deck.get("cards", [])],
    }


def _clean_parent(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": p.get("source", "own"),
        "id": str(p.get("id", "")),
        "label": p.get("label", ""),
        "card_id": p.get("card_id"),
        "chara_id": p.get("chara_id"),
        "wins": p.get("wins", 0),
        "whites_main": p.get("whites_main", 0),
        "whites_total": p.get("whites_total", 0),
        "own_blues": opt.fmt_sparks(p.get("own_blues") or {}, opt.BLUE_NAMES),
        "own_pinks": opt.fmt_sparks(p.get("own_pinks") or {}, opt.PINK_NAMES),
        "blues": opt.fmt_sparks(p.get("blues") or {}, opt.BLUE_NAMES),
        "pinks": opt.fmt_sparks(p.get("pinks") or {}, opt.PINK_NAMES),
        "own_sparks_estimated": bool(p.get("own_sparks_estimated", False)),
    }


def _clean_row(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "score": r.get("score", 0.0),
        "trainee": r.get("trainee", ""),
        "trainee_cid": r.get("trainee_cid"),
        "detail": r.get("detail", ""),
        "p1": _clean_parent(r["p1"]),
        "p2": _clean_parent(r["p2"]),
        "p1_own": r.get("p1_own", ""),
        "p2_own": r.get("p2_own", ""),
        "blues": r.get("blues", ""),
        "pinks": r.get("pinks", ""),
        "stam_stars": r.get("stam_stars", 0),
        "whites": r.get("whites", 0),
        "shared_g1": r.get("shared_g1", 0),
        "matched_whites": list(r.get("matched_whites") or []),
        "dilution_warnings": list(r.get("dilution_warnings") or []),
    }


def _has_umamoe_env(data_dir: Path) -> bool:
    if os.environ.get("UMAMOE_API_KEY"):
        return True
    for env_p in (data_dir / ".env", Path(".env")):
        if env_p.exists():
            try:
                txt = env_p.read_text(encoding="utf-8", errors="ignore")
                if "UMAMOE_API_KEY=" in txt:
                    return True
            except OSError:
                pass
    return False


def _load_context(
    data_dir: str | Path,
    master_mdb: str = "",
    goal: str = "cm",
    use_current_level: bool = False,
):
    ddir = Path(data_dir)
    mdb_path = Path(master_mdb) if master_mdb else opt.GameCatalog.auto_find_master_mdb(ddir)
    catalog = opt.GameCatalog(mdb_path)

    cards = json.loads((ddir / "card_data.json").read_text(encoding="utf-8"))
    owned_cids = [int(c["card_id"]) for c in cards]
    vets, raw_vets = opt.load_own_veterans(ddir / "trained_chara_data.json", catalog)
    catalog.infer_missing_trainees(owned_cids, raw_vets)
    owned_supports = opt.load_owned_supports(
        ddir / "support_card_data.json",
        catalog,
        use_current_level=use_current_level,
        include_r_cards=(goal == "debuff"),
    )
    return ddir, catalog, cards, owned_cids, vets, owned_supports


def _resolve_catalog_uma(catalog: opt.GameCatalog, query: str, flag_name: str) -> int | None:
    q = (query or "").strip().lower()
    if not q:
        return None
    if q.isdigit():
        q_int = int(q)
        if q_int in catalog.uma_db:
            return q_int
        for cid in catalog.uma_db:
            if cid // 100 == q_int:
                return cid
    exact = [cid for cid, meta in catalog.uma_db.items() if meta[0].lower() == q]
    if exact:
        return exact[0]
    sub = [cid for cid, meta in catalog.uma_db.items() if q in meta[0].lower()]
    if sub:
        return sorted(sub)[0]
    raise ValueError(f"No Uma in catalog matched {flag_name} '{query}'.")


def _build_cli_command(params: dict[str, Any]) -> str:
    parts = ["python", "uma_legacy_optimizer.py"]
    ddir = params.get("data_dir") or "."
    parts += ["--data-dir", str(ddir)]
    if params.get("master_mdb"):
        parts += ["--master-mdb", str(params["master_mdb"])]

    goal = params.get("goal", "parent")
    tt_roster = bool(params.get("tt_roster", False))
    parts += ["--goal", "tt" if tt_roster else goal]

    if tt_roster:
        parts.append("--tt-roster")
        if params.get("tt_roster_max_sparks", 7) != 7:
            parts += ["--tt-roster-max-sparks", str(params["tt_roster_max_sparks"])]
        if params.get("tt_roster_with_decks"):
            parts.append("--tt-roster-with-decks")
    else:
        if goal in ("cm", "parent", "debuff") and params.get("cm_preset"):
            parts += ["--cm-preset", str(params["cm_preset"])]
        if goal in ("cm", "parent") and params.get("cm_style"):
            parts += ["--cm-style", str(params["cm_style"])]
        if goal == "parent":
            if params.get("target_ace"):
                parts += ["--target-ace", str(params["target_ace"])]
            if params.get("co_parent"):
                parts += ["--co-parent", str(params["co_parent"])]
            if params.get("parent_blue", "auto") != "auto":
                parts += ["--parent-blue", str(params["parent_blue"])]
            if params.get("parent_pink", "auto") != "auto":
                parts += ["--parent-pink", str(params["parent_pink"])]
        elif goal == "debuff":
            parts += ["--debuff-role", str(params.get("debuff_role", "end-drop"))]
            parts += ["--debuff-focus", str(params.get("debuff_focus", "speed"))]
        elif goal == "fan":
            parts += ["--fan-priority", str(params.get("fan_priority", "balance"))]
            parts += ["--min-fan-bonus", str(params.get("min_fan_bonus", 120))]
            parts += ["--min-speed-cards", str(params.get("min_speed_cards", 1))]
        elif goal == "tt":
            parts += ["--tt-slot", str(params.get("tt_slot", "all"))]
            if params.get("tt_style", "auto") != "auto":
                parts += ["--tt-style", str(params["tt_style"])]
            if params.get("tt_564"):
                parts.append("--tt-564")

        trainee = (params.get("trainee") or "all").strip()
        if trainee and trainee.lower() != "all":
            parts += ["--trainee", trainee]
        if params.get("deck_only"):
            parts.append("--deck-only")
            if params.get("assumed_stam_stars", 9) != 9:
                parts += ["--assumed-stam-stars", str(params["assumed_stam_stars"])]
        else:
            parts += ["--source", str(params.get("source", "own"))]
            parts += ["--top", str(params.get("top", 8))]

    if params.get("support_borrow", "auto") == "none":
        parts += ["--support-borrow", "none"]
    if params.get("use_current_level"):
        parts.append("--use-current-level")
    if params.get("source") in ("borrow", "both") and int(params.get("max_followers", 999)) != 999:
        parts += ["--max-followers", str(params["max_followers"])]

    return " ".join(shlex.quote(p) for p in parts)


def inspect_account(data_dir: str | Path, master_mdb: str = "") -> dict[str, Any]:
    ddir, catalog, cards, owned_cids, vets, owned_supports = _load_context(
        data_dir, master_mdb=master_mdb, goal="cm"
    )
    card_meta = {int(c["card_id"]): c for c in cards}
    owned_umas = []
    for cid in owned_cids:
        meta = catalog.uma_db.get(cid)
        if not meta:
            continue
        name, apts, growth, style = meta
        cobj = card_meta.get(cid, {})
        owned_umas.append({
            "card_id": cid,
            "chara_id": cid // 100,
            "name": name,
            "rarity": int(cobj.get("rarity", 3)),
            "talent_level": int(cobj.get("talent_level", 3)),
            "default_style": style,
            "apts": [opt.APT_GRADE[a] for a in apts],
        })
    owned_umas.sort(key=lambda x: x["name"].lower())

    # Full catalog Umas for --target-ace and --co-parent pickers
    catalog_umas = []
    for cid, meta in catalog.uma_db.items():
        catalog_umas.append({"card_id": cid, "chara_id": cid // 100, "name": meta[0]})
    catalog_umas.sort(key=lambda x: x["name"].lower())

    return {
        "version": getattr(opt, "__version__", "unknown"),
        "from_mdb": bool(catalog.from_mdb),
        "mdb_path": str(catalog.mdb_path) if catalog.mdb_path else None,
        "has_umamoe_env": _has_umamoe_env(ddir),
        "counts": {
            "owned_umas": len(cards),
            "veterans": len(vets),
            "supports": len(owned_supports),
        },
        "cm_presets": {k: v["label"] for k, v in opt.CM_PRESETS.items()},
        "owned_umas": owned_umas,
        "catalog_umas": catalog_umas,
    }


def run_optimizer(params: dict[str, Any]) -> dict[str, Any]:
    t0 = time.perf_counter()
    data_dir = params.get("data_dir", ".")
    master_mdb = params.get("master_mdb", "") or ""
    goal = params.get("goal", "parent")
    tt_roster = bool(params.get("tt_roster", False))
    if tt_roster:
        goal = "tt"

    source = params.get("source", "own")
    allow_sup_borrow = params.get("support_borrow", "auto") == "auto"
    use_current_level = bool(params.get("use_current_level", False))
    deck_only = bool(params.get("deck_only", False))
    assumed_stam_stars = int(params.get("assumed_stam_stars", 9))
    top_n = max(1, min(30, int(params.get("top", 8))))
    max_followers = int(params.get("max_followers", 999))

    cm_preset = params.get("cm_preset", "cm23")
    cm_style = params.get("cm_style", "end")
    debuff_role = params.get("debuff_role", "end-drop")
    debuff_focus = params.get("debuff_focus", "speed")
    fan_priority = params.get("fan_priority", "balance")
    min_fan_bonus = int(params.get("min_fan_bonus", 120))
    min_speed_cards = int(params.get("min_speed_cards", 1))
    tt_slot = params.get("tt_slot", "all")
    tt_style = params.get("tt_style", "auto")
    tt_564 = bool(params.get("tt_564", False))
    tt_roster_max_sparks = int(params.get("tt_roster_max_sparks", 7))
    tt_roster_with_decks = bool(params.get("tt_roster_with_decks", True))

    target_ace = params.get("target_ace", "") or ""
    co_parent = params.get("co_parent", "") or ""
    parent_blue = params.get("parent_blue", "auto")
    parent_pink = params.get("parent_pink", "auto")
    trainee_q = (params.get("trainee", "all") or "all").strip()

    ddir, catalog, cards, owned_cids, vets, owned_supports = _load_context(
        data_dir, master_mdb=master_mdb, goal=goal, use_current_level=use_current_level
    )

    meta_out = {
        "version": getattr(opt, "__version__", "unknown"),
        "from_mdb": bool(catalog.from_mdb),
        "mdb_path": str(catalog.mdb_path) if catalog.mdb_path else None,
        "goal": "tt_roster" if tt_roster else goal,
        "source": source,
        "counts": {
            "owned_umas": len(cards),
            "veterans": len(vets),
            "supports": len(owned_supports),
        },
        "cli_command": _build_cli_command(params),
    }

    # 1. TT6 15-Uma Roster mode
    if tt_roster:
        roster = opt.build_optimal_tt_roster(
            cards=cards,
            vets=vets,
            catalog=catalog,
            max_sparks=tt_roster_max_sparks,
            owned_supports=owned_supports,
            with_decks=tt_roster_with_decks,
            allow_sup_borrow=allow_sup_borrow,
        )
        categories = []
        for sk, (slot_lbl, _, _, _, _) in opt.TT_SLOTS.items():
            members = []
            for u in roster.get("slots", {}).get(sk, []):
                req_str = (
                    ", ".join(f"{v}★{opt.PINK_NAMES[k]}" for k, v in u["req_map"].items())
                    if u.get("req_map")
                    else "Innate A"
                )
                members.append({
                    "cid": u["cid"],
                    "name": u["name"],
                    "rarity": u["rarity"],
                    "style": u["style"],
                    "is_ace": bool(u.get("is_ace", False)),
                    "score": round(float(u["score"]), 1),
                    "apts_str": u.get("apts_str", ""),
                    "req_str": req_str,
                    "spark_source": u.get("spark_source", ""),
                    "deck": _clean_deck(u.get("deck")),
                })
            categories.append({
                "slot_key": sk,
                "label": slot_lbl,
                "distinct_styles": len({m["style"] for m in members}),
                "members": members,
            })
        meta_out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        return {
            "kind": "tt_roster",
            "meta": meta_out,
            "roster": {
                "complete": bool(roster.get("complete", False)),
                "unique_charas": roster.get("unique_charas", 0),
                "total_score": roster.get("total_score", 0.0),
                "max_sparks": roster.get("max_sparks", tt_roster_max_sparks),
                "categories": categories,
            },
        }

    # Filter trainee
    if trainee_q.lower() != "all":
        q = trainee_q.lower()
        owned_cids = [cid for cid in owned_cids if q in catalog.uma_db[cid][0].lower() or q == str(cid)]
        if not owned_cids:
            raise ValueError(f"No owned Uma matched trainee '{trainee_q}'.")

    # 2. Deck-only mode
    if deck_only:
        targets = owned_cids[:6]
        slots = [tt_slot] if (goal == "tt" and tt_slot != "all") else (list(opt.TT_SLOTS.keys()) if goal == "tt" else ["mile"])
        decks_out = []
        for cid in targets:
            for sk in slots:
                deck = opt.recommend_support_deck(
                    owned_supports=owned_supports,
                    catalog=catalog,
                    trainee_cid=cid,
                    goal=goal,
                    fan_priority=fan_priority,
                    min_fan_bonus=min_fan_bonus,
                    min_speed_cards=min_speed_cards,
                    tt_slot=sk,
                    tt_style=tt_style,
                    cm_preset=cm_preset,
                    cm_style=cm_style,
                    debuff_role=debuff_role,
                    debuff_focus=debuff_focus,
                    legacy_stam_stars=assumed_stam_stars,
                    allow_borrow=allow_sup_borrow,
                )
                if goal == "fan":
                    lbl = f"{catalog.uma_db[cid][0]} — MANT Fan Run"
                elif goal == "cm":
                    lbl = f"{catalog.uma_db[cid][0]} — {opt.CM_PRESETS[cm_preset]['label']} ({cm_style.title()})"
                elif goal == "debuff":
                    lbl = f"{catalog.uma_db[cid][0]} — GM Debuffer ({debuff_role} / {debuff_focus})"
                elif goal == "parent":
                    lbl = f"{catalog.uma_db[cid][0]} — Parent White-Farmer ({cm_preset.upper()} {cm_style.title()})"
                else:
                    eff_st = catalog.uma_db[cid][3] if tt_style == "auto" else tt_style
                    lbl = f"{catalog.uma_db[cid][0]} — GM TT6 {opt.TT_SLOTS[sk][0]} ({eff_st.title()})"
                decks_out.append({"header": lbl, "trainee": catalog.uma_db[cid][0], "deck": _clean_deck(deck)})
        meta_out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        return {"kind": "decks", "meta": meta_out, "decks": decks_out}

    # Helper to build a section (rows + recommended deck for top row)
    def make_section(
        sec_id: str,
        title: str,
        rows: list[dict[str, Any]],
        sec_top: int,
        sec_slot: str = "med",
        sec_fan_min: int = 0,
        sec_spd_min: int = 0,
    ) -> dict[str, Any]:
        trimmed = rows[:sec_top]
        deck_obj = None
        deck_header = ""
        if trimmed:
            top_row = trimmed[0]
            deck_obj = opt.recommend_support_deck(
                owned_supports=owned_supports,
                catalog=catalog,
                trainee_cid=top_row["trainee_cid"],
                goal=goal,
                fan_priority=fan_priority,
                min_fan_bonus=sec_fan_min,
                min_speed_cards=sec_spd_min,
                tt_slot=sec_slot,
                tt_style=tt_style,
                cm_preset=cm_preset,
                cm_style=cm_style,
                debuff_role=debuff_role,
                debuff_focus=debuff_focus,
                legacy_stam_stars=top_row["stam_stars"],
                allow_borrow=allow_sup_borrow,
            )
            deck_header = f"{top_row['trainee']} ({top_row['stam_stars']}★ Stam from legacies)"
        return {
            "id": sec_id,
            "title": title,
            "rows": [_clean_row(r) for r in trimmed],
            "deck_header": deck_header,
            "deck": _clean_deck(deck_obj),
        }

    sections: list[dict[str, Any]] = []

    if goal == "parent":
        target_ace_cid = _resolve_catalog_uma(catalog, target_ace, "--target-ace")
        co_parent_cid = _resolve_catalog_uma(catalog, co_parent, "--co-parent")
        preset = opt.CM_PRESETS[cm_preset]
        bw = preset["blue_weights"]
        ww = opt.get_cm_white_weights(cm_preset, cm_style)
        tgt_b = opt.PARENT_BLUE_MAP[parent_blue] if parent_blue != "auto" else max(bw.items(), key=lambda kv: kv[1])[0]
        tgt_p = opt.PARENT_PINK_MAP[parent_pink] if parent_pink != "auto" else preset["dist_pink"]
        ace_ch = (target_ace_cid // 100) if target_ace_cid else 0
        co_ch = (co_parent_cid // 100) if co_parent_cid else 0

        def own_parent_key(v: dict) -> float:
            if (ace_ch and v["chara_id"] == ace_ch) or (co_ch and v["chara_id"] == co_ch):
                return -9999.0
            ob = v.get("own_blues") or {}
            op = v.get("own_pinks") or {}
            b_sc = ob.get(tgt_b, 0) * 11.0 + sum(st * bw.get(k, 1.0) * 1.5 for k, st in ob.items() if k != tgt_b)
            if sum(ob.values()) <= 1:
                b_sc -= 10.0
            p_sc = op.get(tgt_p, 0) * 8.5 + op.get(preset["surface_pink"], 0) * 4.0
            w_sc = sum(min(v.get("white_groups", {}).get(g, 0), 8) * w * 0.7 for g, w in ww.items())
            aff_b = (catalog.base_affinity(ace_ch, v["chara_id"]) * 0.4) if ace_ch else 0.0
            return b_sc + p_sc + w_sc + aff_b + v["whites_total"] * 0.35 + v["wins"] * 0.18

        eligible_vets = [v for v in vets if v["chara_id"] not in ({ace_ch, co_ch} - {0})]
        own_pool = opt.stratified_pool(eligible_vets, own_parent_key, per_chara=10)
        ace_hdr = f" → {catalog.uma_db[target_ace_cid][0]}" if target_ace_cid else ""
        co_hdr = f" (excl. {catalog.uma_db[co_parent_cid][0]})" if co_parent_cid else ""

        if source in ("own", "both"):
            best_own = []
            for cid in owned_cids:
                combos = [
                    r for i in range(len(own_pool)) for j in range(i + 1, len(own_pool))
                    if (r := opt.score_parent_combo(
                        catalog, cid, cm_preset, cm_style, own_pool[i], own_pool[j],
                        target_ace_cid=target_ace_cid, co_parent_cid=co_parent_cid,
                        parent_blue=parent_blue, parent_pink=parent_pink,
                    ))
                ]
                combos.sort(key=lambda x: -x["score"])
                best_own.extend(combos[: (top_n if len(owned_cids) == 1 else 1)])
            best_own.sort(key=lambda x: -x["score"])
            sections.append(make_section(
                "parent-own",
                f"Parent Farming [{cm_preset.upper()}{ace_hdr}{co_hdr}] — Own Legacies Only",
                best_own, top_n,
            ))

        if source in ("borrow", "both"):
            borrow_targets = owned_cids if len(owned_cids) <= 3 else owned_cids[:3]
            best_borrow = []
            for cid in borrow_targets:
                borrows = opt.fetch_umamoe_borrows(
                    catalog, cid, goal="parent", tt_slot="med",
                    cm_preset=cm_preset, cm_style=cm_style,
                    target_ace_cid=target_ace_cid, co_parent_cid=co_parent_cid,
                    parent_blue=parent_blue, parent_pink=parent_pink,
                    data_dir=ddir, max_followers=max_followers,
                )
                combos = [
                    r for p1 in own_pool for b in borrows
                    if (r := opt.score_parent_combo(
                        catalog, cid, cm_preset, cm_style, p1, b,
                        target_ace_cid=target_ace_cid, co_parent_cid=co_parent_cid,
                        parent_blue=parent_blue, parent_pink=parent_pink,
                    ))
                ]
                combos.sort(key=lambda x: -x["score"])
                best_borrow.extend(combos[: (top_n if len(borrow_targets) == 1 else 3)])
            best_borrow.sort(key=lambda x: -x["score"])
            sections.append(make_section(
                "parent-borrow",
                f"Parent Farming [{cm_preset.upper()}{ace_hdr}{co_hdr}] — 1 Own + 1 Live uma.moe Borrow",
                best_borrow, top_n,
            ))

    elif goal == "cm":
        preset = opt.CM_PRESETS[cm_preset]
        bw, dp = preset["blue_weights"], preset["dist_pink"]
        ww = opt.get_cm_white_weights(cm_preset, cm_style)
        umap = preset["parent_uniques"].get(cm_style, {})

        def own_cm_key(v: dict) -> float:
            b_sc = sum(v["blues"].get(k, 0) * w for k, w in bw.items())
            w_sc = sum(min(v.get("white_groups", {}).get(g, 0), 6) * w * 0.6 for g, w in ww.items())
            return b_sc + v["pinks"].get(dp, 0) * 5.0 + umap.get(v["card_id"], 0) + w_sc + v["whites_total"] * 0.35 + v["wins"] * 0.25

        own_pool = opt.stratified_pool(vets, own_cm_key, per_chara=8)

        if source in ("own", "both"):
            best_own = []
            for cid in owned_cids:
                combos = [r for i in range(len(own_pool)) for j in range(i + 1, len(own_pool)) if (r := opt.score_cm_combo(catalog, cid, cm_preset, cm_style, own_pool[i], own_pool[j]))]
                combos.sort(key=lambda x: -x["score"])
                best_own.extend(combos[: (top_n if len(owned_cids) == 1 else 1)])
            best_own.sort(key=lambda x: -x["score"])
            sections.append(make_section("cm-own", f"{preset['label']} [{cm_style.upper()}] — Own Legacies Only", best_own, top_n))

        if source in ("borrow", "both"):
            s_idx, d_idx, st_idx = preset["surface_idx"], preset["dist_idx"], opt.STYLE_APT_IDX[cm_style]
            eligible = [cid for cid in owned_cids if catalog.uma_db[cid][1][s_idx] >= 5 and catalog.uma_db[cid][1][d_idx] >= 5 and catalog.uma_db[cid][1][st_idx] >= 5]
            borrow_targets = eligible if len(owned_cids) <= 3 else eligible[:3]
            best_borrow = []
            for cid in borrow_targets:
                borrows = opt.fetch_umamoe_borrows(catalog, cid, goal="cm", tt_slot="med", cm_preset=cm_preset, cm_style=cm_style, data_dir=ddir, max_followers=max_followers)
                combos = [r for p1 in own_pool for b in borrows if (r := opt.score_cm_combo(catalog, cid, cm_preset, cm_style, p1, b))]
                combos.sort(key=lambda x: -x["score"])
                best_borrow.extend(combos[: (top_n if len(borrow_targets) == 1 else 3)])
            best_borrow.sort(key=lambda x: -x["score"])
            sections.append(make_section("cm-borrow", f"{preset['label']} [{cm_style.upper()}] — 1 Own + 1 Live uma.moe Borrow", best_borrow, top_n))

    elif goal == "debuff":
        ww = opt.get_debuff_white_weights(debuff_focus, debuff_role)

        def own_debuff_key(v: dict) -> float:
            b_sc = v["blues"].get(5, 0) * 5.2 + v["blues"].get(2, 0) * 3.8
            w_sc = sum(ww[g] * (1.2 + min(v.get("white_groups", {}).get(g, 0), 6) * 0.55) for g in ww if v.get("white_groups", {}).get(g, 0) > 0)
            pen = (v["pinks"].get(21, 0) * 10.0 if debuff_role == "front-drop" else (v["pinks"].get(24, 0) * 7.0 if debuff_role == "end-drop" else 0.0))
            return b_sc + w_sc + opt.DEBUFF_PARENT_UNIQUES.get(v["card_id"], 0.0) - pen + v["whites_total"] * 0.15

        own_pool = opt.stratified_pool(vets, own_debuff_key, per_chara=8)

        if source in ("own", "both"):
            best_own = []
            for cid in owned_cids:
                combos = [r for i in range(len(own_pool)) for j in range(i + 1, len(own_pool)) if (r := opt.score_debuff_combo(catalog, cid, debuff_role, debuff_focus, cm_preset, own_pool[i], own_pool[j]))]
                combos.sort(key=lambda x: -x["score"])
                best_own.extend(combos[: (top_n if len(owned_cids) == 1 else 1)])
            best_own.sort(key=lambda x: -x["score"])
            sections.append(make_section("debuff-own", f"GM Debuffer [{debuff_role.upper()} / {debuff_focus.upper()}] — Own Legacies Only", best_own, top_n))

        if source in ("borrow", "both"):
            if len(owned_cids) <= 3:
                borrow_targets = owned_cids
            else:
                nat_debuff = [c for c in (103201, 101101, 106001, 101701, 104502) if c in owned_cids]
                borrow_targets = nat_debuff[:3] if nat_debuff else owned_cids[:2]
            best_borrow = []
            for cid in borrow_targets:
                borrows = opt.fetch_umamoe_borrows(catalog, cid, goal="debuff", tt_slot="med", cm_preset=cm_preset, debuff_role=debuff_role, debuff_focus=debuff_focus, data_dir=ddir, max_followers=max_followers)
                combos = [r for p1 in own_pool for b in borrows if (r := opt.score_debuff_combo(catalog, cid, debuff_role, debuff_focus, cm_preset, p1, b))]
                combos.sort(key=lambda x: -x["score"])
                best_borrow.extend(combos[: (top_n if len(borrow_targets) == 1 else 3)])
            best_borrow.sort(key=lambda x: -x["score"])
            sections.append(make_section("debuff-borrow", f"GM Debuffer [{debuff_role.upper()} / {debuff_focus.upper()}] — 1 Own + 1 Live uma.moe Borrow", best_borrow, top_n))

    elif goal == "fan":
        own_pool = opt.stratified_pool(
            vets,
            lambda v: v["pinks"].get(12, 0) * 12 + v["pinks"].get(34, 0) * 4 + v["blues"].get(2, 0) * 3.5 + v["whites_total"] * 0.8 + v["wins"] * 0.5,
            per_chara=6,
        )
        if source in ("own", "both"):
            best_own = []
            for cid in owned_cids:
                combos = [r for i in range(len(own_pool)) for j in range(i + 1, len(own_pool)) if (r := opt.score_fan_combo(catalog, cid, own_pool[i], own_pool[j]))]
                combos.sort(key=lambda x: -x["score"])
                best_own.extend(combos[: (top_n if len(owned_cids) == 1 else 1)])
            best_own.sort(key=lambda x: -x["score"])
            sections.append(make_section("fan-own", "MANT Fan Farming — Own Legacies Only", best_own, top_n, sec_slot="mile", sec_fan_min=min_fan_bonus, sec_spd_min=min_speed_cards))

        if source in ("borrow", "both"):
            borrow_targets = owned_cids if len(owned_cids) <= 3 else sorted(owned_cids, key=lambda cid: (catalog.uma_db[cid][1][0] >= 7, catalog.uma_db[cid][1][1] * 2 + catalog.uma_db[cid][1][3] + catalog.uma_db[cid][1][4] + catalog.uma_db[cid][1][5]), reverse=True)[:4]
            best_borrow = []
            for cid in borrow_targets:
                borrows = opt.fetch_umamoe_borrows(catalog, cid, goal="fan", tt_slot="mile", data_dir=ddir, max_followers=max_followers)
                combos = [r for p1 in own_pool for b in borrows if (r := opt.score_fan_combo(catalog, cid, p1, b))]
                combos.sort(key=lambda x: -x["score"])
                best_borrow.extend(combos[: (top_n if len(borrow_targets) == 1 else 3)])
            best_borrow.sort(key=lambda x: -x["score"])
            sections.append(make_section("fan-borrow", "MANT Fan Farming — 1 Own + 1 Live uma.moe Borrow", best_borrow, top_n, sec_slot="mile", sec_fan_min=min_fan_bonus, sec_spd_min=min_speed_cards))

    else:  # tt single
        slots = list(opt.TT_SLOTS.keys()) if tt_slot == "all" else [tt_slot]
        style_tag = f" / {tt_style.upper()}" if tt_style != "auto" else ""
        five64_tag = " / +564" if tt_564 else ""
        for sk in slots:
            slot_lbl, surf_pink, surf_idx, dist_pink, dist_idx = opt.TT_SLOTS[sk]

            def own_tt_key(v: dict) -> float:
                spd, sta, pwr = v["blues"].get(1, 0), v["blues"].get(2, 0), v["blues"].get(3, 0)
                if sk == "sprint":
                    b_val = spd * 5.0 + pwr * 4.0
                elif sk == "long":
                    b_val = spd * 5.0 + sta * 4.5
                elif sk == "med":
                    b_val = spd * 5.0 + sta * 3.0 + pwr * 2.5
                else:
                    b_val = spd * 5.2 + pwr * 3.0 + sta * 1.5
                p_val = v["pinks"].get(dist_pink, 0) * 4.0 + v["pinks"].get(surf_pink, 0) * 3.0
                return b_val + p_val + v["whites_total"] * 1.2 + v["wins"] * 0.3

            own_pool = opt.stratified_pool(vets, own_tt_key, per_chara=6)
            lim = min(top_n, 4 if tt_slot == "all" else top_n)

            if source in ("own", "both"):
                best_own = []
                for cid in owned_cids:
                    combos = [r for i in range(len(own_pool)) for j in range(i + 1, len(own_pool)) if (r := opt.score_tt_combo(catalog, cid, sk, own_pool[i], own_pool[j], tt_style=tt_style, tt_564=tt_564))]
                    combos.sort(key=lambda x: -x["score"])
                    best_own.extend(combos[: (top_n if len(owned_cids) == 1 else 1)])
                best_own.sort(key=lambda x: -x["score"])
                sections.append(make_section(f"tt-{sk}-own", f"GM TT6 [{slot_lbl}{style_tag}{five64_tag}] — Own Legacies Only", best_own, lim, sec_slot=sk))

            if source in ("borrow", "both"):
                eligible = [cid for cid in owned_cids if catalog.uma_db[cid][1][surf_idx] >= 5 and catalog.uma_db[cid][1][dist_idx] >= 5]
                if tt_style != "auto":
                    st_i = opt.STYLE_APT_IDX[tt_style]
                    eligible = [cid for cid in eligible if catalog.uma_db[cid][1][st_i] >= 5]
                eligible.sort(key=lambda cid: (catalog.uma_db[cid][1][surf_idx] + catalog.uma_db[cid][1][dist_idx], catalog.uma_db[cid][2][0], catalog.uma_db[cid][2][4]), reverse=True)
                borrow_targets = eligible if len(owned_cids) <= 2 else eligible[:2]
                best_borrow = []
                for cid in borrow_targets:
                    borrows = opt.fetch_umamoe_borrows(catalog, cid, goal="tt", tt_slot=sk, tt_564=tt_564, data_dir=ddir, max_followers=max_followers)
                    combos = [r for p1 in own_pool for b in borrows if (r := opt.score_tt_combo(catalog, cid, sk, p1, b, tt_style=tt_style, tt_564=tt_564))]
                    combos.sort(key=lambda x: -x["score"])
                    best_borrow.extend(combos[: (top_n if len(borrow_targets) == 1 else 2)])
                best_borrow.sort(key=lambda x: -x["score"])
                sections.append(make_section(f"tt-{sk}-borrow", f"GM TT6 [{slot_lbl}{style_tag}{five64_tag}] — 1 Own + 1 Live Borrow", best_borrow, lim, sec_slot=sk))

    meta_out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
    return {"kind": "sections", "meta": meta_out, "sections": sections}
