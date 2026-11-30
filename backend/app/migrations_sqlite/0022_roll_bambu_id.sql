-- A roll keeps the Bambu Lab filament ID of its colour (`10101` for Basic Black; the library has it as `filament_id`). The invoice import fills it in,
-- and with Spoolman it goes to and from the field `bambulab_id` that Spoolman itself has (`spoolman.py`): when Spoolman gives no value the one kept
-- here stays, like `notify_low`. Empty for every roll that was typed in without it.
ALTER TABLE filament_spools ADD COLUMN filament_id TEXT NOT NULL DEFAULT '';
