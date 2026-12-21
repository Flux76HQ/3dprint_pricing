"""The colour code (`#rrggbb`) of a kind of filament in stock whose rolls hold none, found where it is written down.

A roll's own `colour_hex` always wins and is never replaced (`stock.groups` keeps it). A kind whose rolls have none (a roll typed in by hand, a Bambu Lab
roll from the shop) is looked up, and nothing of the answer is stored (it follows the library and SpoolmanDB, like `filament_ids`):

* tier 1, the library's entries with a colour code that are the same filament (brand and material, type and colour read together in either language:
  `colour_names.words`);
* tier 2, SpoolmanDB's rows of that brand and material whose name is the same colour in either language. SpoolmanDB names carry the line ("Matte Black"),
  so a roll's type and colour are read together, as `filament_library.id_for` does.

The first tier that has an answer is the answer, and **when it holds two different colour codes the kind has none**: a shared name is not a colour, and a
wrong code is worse than none. The English name SpoolmanDB gives the colour is returned with it, for a screen that shows both.
"""
import re

from .colour_names import words

HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


def _low(value) -> str:
    return str(value or "").strip().lower()


def _code(value) -> str:
    match = HEX.match(str(value or "").strip())
    return f"#{match.group(1).lower()}" if match else ""


def lookup(kind: dict, library: list, rows: list) -> "tuple[str, str, str]":
    """(colour code, English name, where it came from: `library` or `spoolmandb`) for a kind, ("", "", "") when nothing sure is known.
    `library` is the library's entries, `rows` SpoolmanDB's (the `rows` of `spoolmandb.current()`)."""
    brand, material, wanted = _low(kind.get("brand")), _low(kind.get("material")), words(kind.get("product_type"), kind.get("colour"))
    if not wanted:
        return "", "", ""
    found = {_code(r["colour_hex"]) for r in library
             if _low(r["brand"]) == brand and _low(r["material"]) == material and _code(r["colour_hex"]) and words(r["product_type"], r["colour"]) == wanted}
    if len(found) == 1:
        return found.pop(), "", "library"
    if found:
        return "", "", ""
    named = [r for r in rows if _low(r["brand"]) == brand and _low(r["material"]) == material and _code(r["hex"]) and words(r["name"]) == wanted]
    codes = {_code(r["hex"]) for r in named}
    if len(codes) == 1:
        return codes.pop(), named[0]["name"], "spoolmandb"
    return "", "", ""


def add_to_stock(conn, groups: list[dict]) -> None:
    """Gives every kind `colour_code` (its rolls' own colour, else the one found; "" when there is none), `colour_code_from` (`roll`, `library`, `spoolmandb` or "")
    and `colour_name_en` (SpoolmanDB's name for a found colour). `colour_hex` stays what the rolls hold. The library and SpoolmanDB are only read when a kind lacks a code."""
    for g in groups:
        own = _code(g["colour_hex"])
        g["colour_code"], g["colour_code_from"], g["colour_name_en"] = (own, "roll", "") if own else ("", "", "")
    missing = [g for g in groups if not g["colour_code"]]
    if not missing:
        return
    from . import filament_library, spoolmandb              # imported here: those modules import api, which imports this one
    library = filament_library._rows(conn)
    try:
        rows = spoolmandb.refresh(conn)["rows"]
    except (OSError, ValueError):
        rows = []
    for g in missing:
        code, name, origin = lookup(g, library, rows)
        if code:
            g["colour_code"], g["colour_name_en"], g["colour_code_from"] = code, name, origin
