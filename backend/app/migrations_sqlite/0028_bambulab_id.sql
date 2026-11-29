-- The Bambu Lab ID of a roll: the shop's own number for the colour of a filament ("10204" is Hot Pink), the one on a Bambu Lab invoice and in the
-- library as `filament_id`. It is what tells two spellings of one colour apart from two colours ("Geel" and "Yellow" share it), and it is what the
-- `bambulab_id` extra field of Spoolman holds, on the filament and on the spool (`spoolman.py`). Empty for a roll that has none, and for every
-- brand but Bambu Lab: it is not a barcode, a SKU or the number of a roll in the Bambu cloud (`bambu_id`, a different thing).
ALTER TABLE filament_spools ADD COLUMN bambulab_id TEXT NOT NULL DEFAULT '';
