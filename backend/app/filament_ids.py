"""What a colour in a sliced file is called: its English name and its Bambu Lab ID (the shop's number for the colour, 10204 for Hot Pink).

Bambu Studio and OrcaSlicer write only the material, the colour code and the slicer's own profile code (`tray_info_idx`, "GFA00" for Bambu PLA Basic) of a
filament into `slice_info.config`, never a colour name (checked against Bambu Studio's `bbs_3mf.cpp`). So the name comes from the colour code, from what the
installation already holds, and nothing is stored (the answer follows the shelf and the library):

* tier 0, the roll on the shelf with exactly that colour code and material; its `bambulab_id` is what the roll holds, as it is, else the library's for that
  filament (`filament_library.id_for`, as the stock does for a kind whose rolls have none);
* tier 1, the library entry with that colour code and material (its `filament_id`, when that is a Bambu Lab ID: `filament_library.shop_id`);
* tier 2, only when the slicer's profile is a Bambu Lab one: SpoolmanDB's rows with that colour code and material, for the name; the ID is then the library's.

The first tier that has an answer is the answer, and **when it has two different filaments the colour is not identified**: one colour code is shared by
several lines (a black PLA Basic and a black PLA Matte), and a wrong name is worse than none. Another brand has no Bambu Lab ID, so it only gets a name.
"""
import re

from . import filament_library, spoolmandb
from .colour_names import to_english, words
from .printfile import colour_code

BAMBU_BRAND = "Bambu Lab"
BAMBU_PROFILE = re.compile(r"^GF[A-Z]\d{2}$")      # a profile that Bambu Lab ships ("GFA00"); the generic ones end in 99 ("GFL99") and say nothing about a brand


def _low(value) -> str:
    return str(value or "").strip().lower()


def brand_of(slicer_id) -> "str | None":
    """The brand a slicer's profile code stands for, None when it says none (a custom or a generic profile, or no code)."""
    code = str(slicer_id or "").strip().upper()
    return BAMBU_BRAND if BAMBU_PROFILE.fullmatch(code) and not code.endswith("99") else None


def name_key(values: dict) -> tuple:
    """What makes two filaments one: brand and material in any case, line and colour read together in either language."""
    return (_low(values["brand"]), _low(values["material"]), words(values["product_type"], values["colour"]))


def _candidates(conn, library: list, material: str, colour: str, brand: "str | None") -> list[tuple]:
    """(tier, filament) for every filament that has this colour code and material. The brand narrows them when the slicer's profile names one (and SpoolmanDB,
    which has hundreds of brands, is only asked then)."""
    wanted = _low(brand)
    found = []
    for row in conn.execute("SELECT brand, product_type, material, colour, barcode, bambulab_id FROM filament_spools WHERE NOT archived AND lower(colour_hex) = %s", (colour,)).fetchall():
        if _low(row["material"]) == material and (not wanted or _low(row["brand"]) == wanted):
            roll = dict(row)
            found.append((0, {**roll, "bambulab_id": (roll["bambulab_id"] or "").strip() or filament_library.id_for(library, roll)}))
    for row in library:
        if _low(row["colour_hex"]) == colour and _low(row["material"]) == material and (not wanted or _low(row["brand"]) == wanted):
            found.append((1, {**row, "bambulab_id": filament_library.shop_id(row["brand"], row["filament_id"])}))
    if wanted:
        try:
            rows = spoolmandb.current()["rows"]
        except (OSError, ValueError):
            rows = []
        for row in rows:
            if row["hex"] == colour[1:] and _low(row["material"]) == material and _low(row["brand"]) == wanted:
                named = {"brand": row["brand"], "material": row["material"], "product_type": "", "colour": row["name"], "barcode": ""}
                found.append((2, {**named, "bambulab_id": filament_library.id_for(library, named)}))
    return found


def _identity(conn, library: list, material: str, colour: str, brand: "str | None") -> "dict | None":
    found = _candidates(conn, library, material, colour, brand)
    for tier in (0, 1, 2):
        here = [f for t, f in found if t == tier]
        if not here:
            continue
        if len({name_key(f) for f in here}) > 1:                        # one colour code, several filaments: not identified
            return None
        pick = next((f for f in here if f["bambulab_id"]), here[0])
        name = to_english(pick["colour"]).strip()
        if not name and not pick["bambulab_id"]:
            return None
        return {"colour": name, "bambulab_id": pick["bambulab_id"], "brand": pick["brand"] or "", "product_type": pick["product_type"] or ""}
    return None


def identify(conn, filaments: list[dict]) -> list:
    """For each filament of a sliced plate (`type`, `color` as `#rrggbb`, and `slicer_id` when the file has one): `{colour, bambulab_id, brand, product_type}`
    or None. Without a material or a colour code there is nothing to look up."""
    library, answers, out = filament_library._rows(conn), {}, []
    for f in filaments:
        material, colour, brand = _low(f.get("type")), colour_code(f.get("color")), brand_of(f.get("slicer_id"))
        if not material or not colour:
            out.append(None)
            continue
        if (material, colour, brand) not in answers:
            answers[(material, colour, brand)] = _identity(conn, library, material, colour, brand)
        out.append(answers[(material, colour, brand)])
    return out
