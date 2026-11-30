"""Filaments that are the same filament get the same name: "Geel" and "Yellow", "Basic Grijs" and "Gray".

The library and the rolls carry the names of the Dutch web shop, SpoolmanDB and Spoolman the English ones, so after a few invoices and a sync one filament
exists under two names. `colour_names` already *recognises* them when something is added; this brings what is already there together, on request and never
by itself (`POST /api/spoolman/merge-names`, with a dry run that lists every change first).

**What is one filament.** Of one brand and material, two filaments are the same when their type and colour are the same words in either language
(`colour_names.words`: "Basic" says nothing, "Geel" is "Yellow"), or when they have the same Bambu Lab ID (the shop's number for a colour: one number is one
colour, whatever it is called). That is carried along: A is B by name and B is C by number, so all three are one. The other way round is a rule too: two filaments
that have different numbers are different filaments even when they are called the same, and are never brought together.

**Which name stays.** The English one, as SpoolmanDB and Spoolman write it and as the app stores a new colour (`colour_names.to_english`): of the names that are
English already the one most of the group has, the shortest on a tie ("Gray" before "Basic Gray", as SpoolmanDB names it); with no English name in the group,
the English of the shortest. What is not the same is never touched.

**What is changed.**
* Spoolman's filaments get the name (`spoolman.merge_names` sends it; this module only says which), and two filaments there that are one filament **become one**:
  the spools of the one move to the other, and the empty one is deleted. That is the only thing here that cannot be undone, so it is stricter than a rename
  (`compatible`): filaments that have the same name but are not the same product (another diameter, another weight of filament or of an empty spool, another
  SpoolmanDB filament, both with a tag) are given the name and left apart. The one that stays is the one with a tag, else the one that comes from SpoolmanDB, else the
  one with most spools, else the oldest; it takes what it lacked from the other (`FILL`, and the extra fields), never replacing anything it has.
* The rolls of the app get it too, but not a roll that Spoolman owns: its name is Spoolman's and follows with the next sync. A Bambu Lab roll that has no ID yet
  gets the one the library knows for that filament.
* The library's entries get the colour. Two entries that are one filament once they have it are **one entry**: the older stays, takes what the other had that it
  lacked (`filament_library.FILLABLE`, and the reference price), and the other goes. A merge that would make the survivor a copy of a third entry is left
  undone (`skipped`) rather than break the rule of `filament_library.keys`, which a backup is checked against.

Nothing here talks to Spoolman or reads a request: the functions take rows and return what should change, and `apply_*` write it, so that the plan a person
confirms is exactly what is done.
"""
from collections import Counter

from . import filament_library
from .colour_names import to_english, words

COLOUR_MAX = 40                         # the longest colour of a roll or library entry (`api.RESOURCES`)
NAME_MAX = 64                           # the longest name of a Spoolman filament


def canonical(names) -> str:
    """The name the filaments of a group all get: of the names that are English already (`to_english` leaves them as they are) the one that most of them have, the
    shortest on a tie; with no English name, the English of the most common one. "" when there is no name at all."""
    names = [str(n).strip() for n in names if n and str(n).strip()]
    pool = [n for n in names if to_english(n) == n] or [to_english(n) for n in names]
    count = Counter(pool)
    return min(count, key=lambda n: (-count[n], len(n), n)) if count else ""


def groups(items: list, *, scope, kind, ident) -> list:
    """The lists of two or more items that are one filament. `scope(item)` is what has to be the same before anything can be (brand and material), `kind(item)` the
    words of its type and colour, `ident(item)` its Bambu Lab ID or "". Equal scope with equal words, or equal scope with an equal ID, makes two items one
    filament, and being one is passed on (a union of the items that share either). **Two different IDs are two different filaments**, whatever they are called:
    a union that would put two numbers in one group is not made."""
    parent = list(range(len(items)))
    numbers = [{ident(item)} - {""} for item in items]          # the IDs of each group, kept at its root

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(a: int, b: int) -> None:
        a, b = find(a), find(b)
        if a != b and len(numbers[a] | numbers[b]) <= 1:
            parent[a] = b
            numbers[b] |= numbers[a]

    seen: dict = {}
    for i, item in enumerate(items):
        found = (("name", scope(item), kind(item)) if kind(item) else None, ("id", scope(item), ident(item)) if ident(item) else None)
        for key in filter(None, found):
            if key in seen:
                join(i, seen[key])
            else:
                seen[key] = i
    by_root: dict = {}
    for i, item in enumerate(items):
        by_root.setdefault(find(i), []).append(item)
    return [g for g in by_root.values() if len(g) > 1]


def renames(items: list, *, scope, kind, ident, label, limit: int) -> list:
    """[(item, new name)] for the items whose name (`label(item)`) is not the one their group gets, at most `limit` characters long."""
    changes = []
    for group in groups(items, scope=scope, kind=kind, ident=ident):
        target = canonical(label(i) for i in group)[:limit]
        changes += [(i, target) for i in group if target and label(i).strip() != target]
    return changes


# --- Spoolman's filaments, which are not ours to look at except through its API ------------------------------------------------

FILL = ("article_number", "color_hex", "settings_extruder_temp", "settings_bed_temp", "price", "weight", "spool_weight", "external_id", "comment")
SAME_TO = {"diameter": 0.005, "weight": 0.5, "spool_weight": 0.5}      # how far two numbers may be apart and still be the same one (mm, g, g)


def _empty(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def compatible(a: dict, b: dict) -> bool:
    """Whether two filaments of Spoolman that are one filament by name or number can also become **one filament** without a spool ending up on another product.
    A number that both have must be the same one (diameter, the weight of the filament, the weight of an empty spool); one that only one has is no objection, it is
    what the survivor gets. Two different SpoolmanDB filaments (`external_id`) are two products, and two filaments that each have a tag cannot be one, because the
    tag of the one that goes is unlinked with it. What cannot be read as a number is no match."""
    for key, tolerance in SAME_TO.items():
        x, y = a.get(key), b.get(key)
        if _empty(x) or _empty(y):
            continue
        try:
            if abs(float(x) - float(y)) > tolerance:
                return False
        except (TypeError, ValueError):
            return False
    one, other = str(a.get("external_id") or "").strip(), str(b.get("external_id") or "").strip()
    if one and other and one != other:
        return False
    return not (a.get("tags") and b.get("tags"))


def _fills(survivor: dict, others: list) -> dict:
    """What a filament that stays takes from those that go: each `FILL` field it lacks from the first that has it, and the extra fields (as Spoolman keeps them,
    JSON text) it does not have. Nothing it has is replaced. {} when there is nothing to take."""
    fills = {key: value for key in FILL if _empty(survivor.get(key))
             for value in [next((o[key] for o in others if not _empty(o.get(key))), None)] if value is not None}
    extra = {k: v for k, v in (survivor.get("extra") if isinstance(survivor.get("extra"), dict) else {}).items() if isinstance(v, str)}
    new = dict(extra)
    for other in others:
        for key, value in (other.get("extra") if isinstance(other.get("extra"), dict) else {}).items():
            if isinstance(value, str) and key not in new:
                new[key] = value
    return {**fills, **({"extra": new} if new != extra else {})}


def spoolman_plan(filaments: list, spools_on: dict, *, scope, kind, ident, merge: bool = True) -> dict:
    """What bringing Spoolman's filaments together would do: `merges` are `(filament that stays, [filaments that go], what it takes from them, the name it gets)` and
    `renames` are `(filament, name)` for those that are given the name but stay (the only one of their cluster, or not the same product as the rest). `spools_on` is the
    number of spools on each filament, archived ones too: the one with most stays, so that the fewest move. Clusters are built from the group by `compatible` with
    every member, so A with B and A with C does not make B and C one when they are not. With `merge` False (Spoolman has more spools than are read, so what is on a
    filament cannot be known) nothing is merged and everything is only renamed."""
    merges, renamed = [], []
    for group in groups(filaments, scope=scope, kind=kind, ident=ident):
        target = canonical(str(f.get("name") or "") for f in group)[:NAME_MAX]
        if not target:
            continue
        ordered = sorted(group, key=lambda f: (0 if f.get("tags") else 1, 0 if str(f.get("external_id") or "").strip() else 1, -spools_on.get(f["id"], 0), f["id"]))
        clusters: list = []
        for f in ordered:
            for cluster in clusters if merge else []:
                if all(compatible(f, other) for other in cluster):
                    cluster.append(f)
                    break
            else:
                clusters.append([f])
        for survivor, *going in clusters:
            if going:
                merges.append((survivor, going, _fills(survivor, going), target))
            elif str(survivor.get("name") or "").strip() != target:
                renamed.append((survivor, target))
    return {"merges": merges, "renames": renamed}


# --- the library and the rolls, which are rows of this app ------------------------------------------------------------------

def _scope(row: dict) -> tuple:
    return str(row["brand"]).strip().lower(), str(row["material"]).strip().lower()


def _kind(row: dict) -> tuple:
    return words(row["product_type"], row["colour"])


def _library_ident(row: dict) -> str:
    return filament_library.shop_id(row["brand"], row["filament_id"])


def _roll_ident(row: dict) -> str:
    return filament_library.shop_id(row["brand"], row["bambulab_id"])


def library_plan(rows: list) -> dict:
    """What bringing the library's entries together would do: `ops` are `("rename", id, colour)` and `("merge", id of the entry that stays, what it gets, id of
    the entry that goes)`, in an order that can be run as it is; `skipped` counts merges that would make an entry a copy of a third one. `rows` are the entries
    oldest first (`filament_library._rows`)."""
    todo = renames(rows, scope=_scope, kind=_kind, ident=_library_ident, label=lambda r: r["colour"], limit=COLOUR_MAX)
    state = {r["id"]: {**filament_library.BLANK, **filament_library.DEFAULTS, **r} for r in rows}
    index = filament_library.Index(state.values())
    ops, skipped = [], 0
    for row, colour in todo:
        current = state.get(row["id"])
        if current is None:                                          # it was merged into another entry already
            continue
        renamed = {**current, "colour": colour}
        other = index.clash(current, renamed)                        # the entry that this one would be a copy of, now it has the colour
        if other is None:
            index.drop(current)
            index.add(renamed)
            state[current["id"]] = renamed
            ops.append(("rename", current["id"], colour))
            continue
        keep, drop = sorted((other, current), key=lambda r: (str(r["created_at"]), str(r["id"])))
        fill = {k: drop[k] for k in filament_library.FILLABLE if filament_library._blank(keep[k]) and not filament_library._blank(drop[k])}
        if keep["price"] is None and drop["price"] is not None:
            fill["price"] = drop["price"]
        survivor = {**keep, **fill, "colour": colour}
        index.drop(keep)
        index.drop(drop)
        if index.clash(keep, survivor) is not None:                  # a third entry already is what the survivor would become: leave both as they are
            index.add(keep)
            index.add(drop)
            skipped += 1
            continue
        index.add(survivor)
        state[keep["id"]] = survivor
        state.pop(drop["id"], None)
        ops.append(("merge", keep["id"], {"colour": colour, **fill}, drop["id"]))
    return {"ops": ops, "skipped": skipped}


def rolls_plan(rolls: list, library: list) -> dict:
    """What bringing the rolls together would do: `renames` are `(roll, colour)`, `ids` are `(roll, Bambu Lab ID)`. A roll that Spoolman owns (`spoolman_id`) is
    in the groups, so its name counts, but it is not changed: Spoolman's name is the one a sync brings. A Bambu Lab roll without an ID gets the library's."""
    own = lambda r: r["spoolman_id"] is None
    found = [(r, c) for r, c in renames(rolls, scope=_scope, kind=_kind, ident=_roll_ident, label=lambda r: r["colour"], limit=COLOUR_MAX) if own(r)]
    ids = []
    for roll in rolls:
        wanted = filament_library.id_for(library, roll) if own(roll) and not roll["bambulab_id"] else ""
        if wanted:
            ids.append((roll, wanted))
    return {"renames": found, "ids": ids}


def apply_library(conn, ops: list) -> None:
    """Run the operations of `library_plan` in the transaction `conn` holds."""
    for op in ops:
        if op[0] == "rename":
            filament_library._update(conn, op[1], {"colour": op[2]})
        else:
            filament_library._update(conn, op[1], op[2])
            conn.execute(f"DELETE FROM {filament_library.TABLE} WHERE id = %s", (op[3],))


def apply_rolls(conn, plan: dict) -> None:
    """Run what `rolls_plan` says in the transaction `conn` holds."""
    for roll, colour in plan["renames"]:
        conn.execute("UPDATE filament_spools SET colour = %s WHERE id = %s", (colour, roll["id"]))
    for roll, bambulab in plan["ids"]:
        conn.execute("UPDATE filament_spools SET bambulab_id = %s WHERE id = %s", (bambulab, roll["id"]))
