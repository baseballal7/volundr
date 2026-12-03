"""Völundr — collections: mounts, pets, toys and item appearances per character, scored against the
Forever catalogues (Data-for-Azeroth style completion).

Owned side: profile `collections/{mounts,pets,toys,transmogs}`. Universe side: static `mount/index`,
`pet/index`, `toy/index`, `item-appearance/slot/{SLOT}`. Names/flags come from each entry's own
document, fetched once in the background (appearances are ~12k docs, so that crawl is resumable
and the score is computed from ids alone until it finishes).
"""
import json, time

KINDS = ("mount", "pet", "toy", "appearance")

# which armour / weapon subclasses a class can actually wear or wield, for the "usable" score
ARMOR = {
    "Mage": {"Cloth"}, "Warlock": {"Cloth"}, "Priest": {"Cloth"},
    "Rogue": {"Cloth", "Leather"}, "Druid": {"Cloth", "Leather"},
    "Hunter": {"Cloth", "Leather", "Mail"}, "Shaman": {"Cloth", "Leather", "Mail"},
    "Warrior": {"Cloth", "Leather", "Mail", "Plate"}, "Paladin": {"Cloth", "Leather", "Mail", "Plate"},
}
WEAPONS = {
    "Mage": {"Staff", "Dagger", "Sword", "Wand"},
    "Warlock": {"Staff", "Dagger", "Sword", "Wand"},
    "Priest": {"Staff", "Dagger", "Mace", "Wand"},
    "Rogue": {"Dagger", "Sword", "Mace", "Fist Weapon", "Bow", "Crossbow", "Gun", "Thrown"},
    "Druid": {"Staff", "Dagger", "Mace", "Two-Handed Maces", "Fist Weapon", "Polearm"},
    "Hunter": {"Bow", "Crossbow", "Gun", "Staff", "Polearm", "Axe", "Two-Handed Axes", "Sword", "Two-Handed Swords", "Dagger", "Fist Weapon", "Thrown"},
    "Shaman": {"Axe", "Two-Handed Axes", "Mace", "Two-Handed Maces", "Staff", "Dagger", "Fist Weapon", "Shield"},
    "Warrior": {"Axe", "Two-Handed Axes", "Mace", "Two-Handed Maces", "Sword", "Two-Handed Swords", "Staff", "Polearm", "Dagger", "Fist Weapon", "Bow", "Crossbow", "Gun", "Thrown", "Shield"},
    "Paladin": {"Mace", "Two-Handed Maces", "Sword", "Two-Handed Swords", "Axe", "Two-Handed Axes", "Polearm", "Shield"},
}
ARMOR_SLOTS = {"HEAD", "SHOULDER", "CHEST", "ROBE", "WAIST", "LEGS", "FEET", "WRIST", "HAND"}
ANY_SLOTS = {"CLOAK", "BODY", "TABARD", "HOLDABLE"}      # cloaks/shirts/tabards/off-hands: everyone
SLOT_LABEL = {"HEAD": "Head", "SHOULDER": "Shoulder", "BODY": "Shirt", "CHEST": "Chest", "ROBE": "Robe", "WAIST": "Waist",
              "LEGS": "Legs", "FEET": "Feet", "WRIST": "Wrist", "HAND": "Hands", "CLOAK": "Back", "TABARD": "Tabard",
              "WEAPON": "One-Hand", "TWOHWEAPON": "Two-Hand", "WEAPONMAINHAND": "Main Hand", "WEAPONOFFHAND": "Off Hand",
              "HOLDABLE": "Held in Off-hand", "SHIELD": "Shield", "RANGED": "Ranged", "RANGEDRIGHT": "Ranged (right)",
              "THROWN": "Thrown", "AMMO": "Ammo", "BAG": "Bag", "QUIVER": "Quiver"}


def usable(cls: str, slot: str, subclass: str) -> bool:
    """Can this class wear/wield an appearance of this slot + subclass? Unknown classes/slots -> True."""
    if not cls or cls not in ARMOR:
        return True
    W = WEAPONS[cls]
    # slot-level gates first, so an entry with no subclass on record can't sneak through
    if slot == "SHIELD":
        return "Shield" in W
    if slot in ("RANGED", "AMMO", "QUIVER"):
        return bool({"Bow", "Gun", "Crossbow"} & W)
    if slot == "THROWN":
        return "Thrown" in W
    if slot in ANY_SLOTS or subclass in ("Cosmetic", "Miscellaneous", ""):
        return True
    if slot in ARMOR_SLOTS:
        return subclass in ARMOR[cls]
    if slot == "BAG":
        return True
    return subclass in W or subclass in ("Fishing Pole",)


# ---- owned ----------------------------------------------------------------
def owned_rows(bz, slug: str) -> list:
    """[(slug, kind, id, name, extra_json)] from the four collections sub-documents."""
    rows = []
    d = bz.get(bz.char_path(slug, "collections/mounts"), bz.NS_PROFILE)
    for m in d.get("mounts", []) or []:
        mt = m.get("mount") or {}
        rows.append((slug, "mount", mt.get("id"), mt.get("name"), json.dumps({"useable": m.get("is_useable")})))
    d = bz.get(bz.char_path(slug, "collections/pets"), bz.NS_PROFILE)
    seen = set()
    for p in d.get("pets", []) or []:
        sp = p.get("species") or {}
        if sp.get("id") in seen:
            continue
        seen.add(sp.get("id"))
        rows.append((slug, "pet", sp.get("id"), sp.get("name"), json.dumps({"level": p.get("level"), "quality": (p.get("quality") or {}).get("name")})))
    d = bz.get(bz.char_path(slug, "collections/toys"), bz.NS_PROFILE)
    for t in d.get("toys", []) or []:
        ty = t.get("toy") or {}
        rows.append((slug, "toy", ty.get("id"), ty.get("name"), "{}"))
    d = bz.get(bz.char_path(slug, "collections/transmogs"), bz.NS_PROFILE)
    for s in d.get("slots", []) or []:
        st = (s.get("slot") or {}).get("type")
        for a in s.get("appearances", []) or []:
            rows.append((slug, "appearance", a.get("id"), None, json.dumps({"slot": st})))
    return [r for r in rows if r[2] is not None]


# ---- universe ---------------------------------------------------------------
def catalog_ids(bz, ns: str, kind: str, slots: list | None = None) -> list:
    """[(kind, id, name, slot)] — names for mounts/pets/toys come from the index, appearances have none yet."""
    if kind == "mount":
        return [("mount", m["id"], m.get("name"), None) for m in bz.get("/data/wow/mount/index", ns).get("mounts", [])]
    if kind == "pet":
        return [("pet", p["id"], p.get("name"), None) for p in bz.get("/data/wow/pet/index", ns).get("pets", [])]
    if kind == "toy":
        return [("toy", t["id"], t.get("name"), None) for t in bz.get("/data/wow/toy/index", ns).get("toys", [])]
    out = []
    for slot in slots or []:
        try:
            d = bz.get(f"/data/wow/item-appearance/slot/{slot}", ns)
        except Exception:  # noqa: BLE001 — a slot with no catalogue (AMMO etc.)
            continue
        out += [("appearance", a["id"], None, slot) for a in d.get("appearances", []) or []]
    return out


def detail(bz, ns: str, kind: str, cid: int) -> dict:
    """Normalised per-entry detail: name, subclass, faction, source, items, flags."""
    if kind == "mount":
        d = bz.get(f"/data/wow/mount/{cid}", ns)
        fac = (d.get("faction") or (d.get("requirements") or {}).get("faction") or {}).get("type")
        return {"name": d.get("name"), "faction": (fac or "").lower(), "description": d.get("description"),
                "source_type": (d.get("source") or {}).get("type"), "source": (d.get("source") or {}).get("name"), "flags": {}}
    if kind == "pet":
        d = bz.get(f"/data/wow/pet/{cid}", ns)
        fac = "alliance" if d.get("is_alliance_only") else "horde" if d.get("is_horde_only") else ""
        return {"name": d.get("name"), "faction": fac, "description": d.get("description"), "icon": d.get("icon"),
                "source_type": (d.get("source") or {}).get("type"), "source": (d.get("source") or {}).get("name"),
                "subclass": (d.get("battle_pet_type") or {}).get("name"),
                "flags": {"tradable": d.get("is_tradable"), "capturable": d.get("is_capturable")}}
    if kind == "toy":
        d = bz.get(f"/data/wow/toy/{cid}", ns)
        return {"name": (d.get("item") or {}).get("name"), "items": [(d.get("item") or {}).get("id")],
                "source_type": (d.get("source") or {}).get("type"), "source": (d.get("source") or {}).get("name"),
                "flags": {"exclude_if_uncollected": d.get("should_exclude_if_uncollected")}}
    d = bz.get(f"/data/wow/item-appearance/{cid}", ns)
    items = d.get("items", []) or []
    return {"name": items[0].get("name") if items else None, "slot": (d.get("slot") or {}).get("type"),
            "subclass": (d.get("item_subclass") or {}).get("name"), "cls": (d.get("item_class") or {}).get("name"),
            "items": [i.get("id") for i in items], "item_names": [i.get("name") for i in items], "flags": {}}
