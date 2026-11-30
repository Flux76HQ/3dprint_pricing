"""The supplier's Filament-ID of a filament (the number Bambu Lab gives a colour, 10103) and the English name of a colour in a sliced file.

Two questions, both answered from what the installation already holds, and nothing is stored (the answer follows the library and the shelf):

* `add_to_stock`: a kind of filament in stock gets the `filament_id` of the library entry it is. A roll holds no Filament-ID itself (a roll is only ever made
  *from* an entry by copying, `filament_library`), so it is found: by the barcode when the kind has one, else by the name (brand, material, line and colour read
  in either language, `colour_names.words`). A kind that fits no entry, or entries that disagree, gets none: never a guess.
* `identify`: a filament of a sliced file. Bambu Studio and OrcaSlicer write only the material, the colour code and the slicer's own profile code (`tray_info_idx`,
  "GFA00" for Bambu PLA Basic) of a filament into `slice_info.config`, never a colour name (checked against Bambu Studio's `bbs_3mf.cpp`), so the name comes from
  the colour code: the roll on the shelf with exactly that colour and material, else the library entry, else (for a Bambu Lab profile only) SpoolmanDB. The first
  of those that has an answer is the answer; **when it has two different filaments the colour is not identified**, because one colour code is shared by several
  lines (a black PLA Basic and a black PLA Matte), and a wrong name is worse than none.
"""
import re

from . import spoolmandb
from .colour_names import to_english, words
from .printfile import colour_code

BAMBU_BRAND = "Bambu Lab"
BAMBU_PROFILE = re.compile(r"^GF[A-Z]\d{2}$")      # a profile that Bambu Lab ships ("GFA00"); the generic ones end in 99 ("GFL99") and say nothing about a brand
SLICER_ID = re.compile(r"^[A-Za-z0-9_.-]{1,20}$")


def _low(value) -> str:
    return str(value or "").strip().lower()


def brand_of(slicer_id) -> "str | None":
    """The brand a slicer's profile code stands for, None when it says none (a custom or a generic profile, or no code)."""
    code = str(slicer_id or "").strip().upper()
    return BAMBU_BRAND if BAMBU_PROFILE.fullmatch(code) and not code.endswith("99") else None


def name_key(values: dict) -> tuple:
    """What makes two filaments one: brand and material in any case, line and colour read together in either language."""
    return (_low(values["brand"]), _low(values["material"]), words(values["product_type"], values["colour"]))


class Library:
    """The Filament-IDs of the library, by barcode and by name; an answer only where the library is sure (one ID, not several)."""

    COLUMNS = "brand, product_type, material, colour, colour_hex, filament_id, barcode"

    def __init__(self, conn):
        self.rows = conn.execute(f"SELECT {self.COLUMNS} FROM filament_library ORDER BY created_at, id").fetchall()
        self.by_barcode: dict[str, set] = {}
        self.by_name: dict[tuple, set] = {}
        for row in self.rows:
            number = str(row["filament_id"] or "").strip()
            if not number:
                continue
            if _low(row["barcode"]):
                self.by_barcode.setdefault(_low(row["barcode"]), set()).add(number)
            self.by_name.setdefault(name_key(row), set()).add(number)

    def id_of(self, values: dict, barcode="") -> str:
        found = self.by_barcode.get(_low(barcode)) if _low(barcode) else None
        found = found or self.by_name.get(name_key(values), set())
        return next(iter(found)) if len(found) == 1 else ""


def add_to_stock(conn, groups: list[dict]) -> None:
    """Gives every kind in stock its `filament_id` ('' when the library does not say)."""
    library = Library(conn)
    for group in groups:
        group["filament_id"] = library.id_of(group, group["barcode"])


def _candidates(conn, library: Library, material: str, colour: str, brand: "str | None") -> list[tuple]:
    """(tier, filament) for every filament that has this colour code and material, tier 0 the roll on the shelf, 1 the library, 2 SpoolmanDB. The brand narrows
    them when the slicer's profile names one (and SpoolmanDB, which has hundreds of brands, is only asked then)."""
    wanted = _low(brand)
    found = []
    for row in conn.execute("SELECT brand, product_type, material, colour, barcode FROM filament_spools WHERE NOT archived AND lower(colour_hex) = %s", (colour,)).fetchall():
        if _low(row["material"]) == material and (not wanted or _low(row["brand"]) == wanted):
            found.append((0, {**row, "filament_id": library.id_of(row, row["barcode"])}))
    for row in library.rows:
        if _low(row["colour_hex"]) == colour and _low(row["material"]) == material and (not wanted or _low(row["brand"]) == wanted):
            found.append((1, {**row, "filament_id": str(row["filament_id"] or "").strip() or library.id_of(row, row["barcode"])}))
    if wanted:
        try:
            rows = spoolmandb.current()["rows"]
        except (OSError, ValueError):
            rows = []
        for row in rows:
            if row["hex"] == colour[1:] and _low(row["material"]) == material and _low(row["brand"]) == wanted:
                named = {"brand": row["brand"], "material": row["material"], "product_type": "", "colour": row["name"]}
                found.append((2, {**named, "filament_id": library.id_of(named)}))
    return found


def _identity(conn, library: Library, material: str, colour: str, brand: "str | None") -> "dict | None":
    found = _candidates(conn, library, material, colour, brand)
    for tier in (0, 1, 2):
        here = [f for t, f in found if t == tier]
        if not here:
            continue
        if len({name_key(f) for f in here}) > 1:                        # one colour code, several filaments: not identified
            return None
        pick = next((f for f in here if f["filament_id"]), here[0])
        name = to_english(pick["colour"]).strip()
        if not name and not pick["filament_id"]:
            return None
        return {"colour": name, "filament_id": pick["filament_id"], "brand": pick["brand"] or "", "product_type": pick["product_type"] or ""}
    return None


def identify(conn, filaments: list[dict]) -> list:
    """For each filament of a sliced plate (`type`, `color` as `#rrggbb`, and `slicer_id` when the file has one): `{colour, filament_id, brand, product_type}`
    or None. Without a material or a colour code there is nothing to look up."""
    library, answers, out = Library(conn), {}, []
    for f in filaments:
        material, colour, brand = _low(f.get("type")), colour_code(f.get("color")), brand_of(f.get("slicer_id"))
        if not material or not colour:
            out.append(None)
            continue
        if (material, colour, brand) not in answers:
            answers[(material, colour, brand)] = _identity(conn, library, material, colour, brand)
        out.append(answers[(material, colour, brand)])
    return out
