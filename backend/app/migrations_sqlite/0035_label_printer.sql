-- The address of the label printer (a CUPS queue such as `http://192.168.1.50:631/printers/DYMO`), typed in Settings -> Integrations by an administrator, for the labels of
-- spools (`spool_labels.py`). `LABEL_PRINTER_URL` in .env wins when it is set. Like the address of Spoolman it describes one network, so it is not in a backup.
CREATE TABLE label_printer_settings (
    singleton  BOOLEAN PRIMARY KEY DEFAULT 1 CHECK (singleton),
    url        TEXT NOT NULL DEFAULT ''
);
