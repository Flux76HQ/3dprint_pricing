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
the English of the shortest. Only the name changes: nothing is deleted from Spoolman, the rolls stay where they are, and what is not the same is never touched.

**What is changed.**
* Spoolman's filaments get the name (`spoolman.merge_names` sends it; this module only says which).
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
