-- What the "print finished" notification (`printdone.py`) last saw of each printer, by the serial number of the Bambu printer (`printers.haspelsync_serial`).
-- `job` is what the printer was busy with the last time it was seen busy, and empty while it is not: a printer that goes from busy to finished claims that
-- value in one statement, so two web workers that both see the end of a print announce it once, and a printer that was already finished when the app first
-- looked (or when somebody switched the notification on) is never announced. It is bookkeeping, not data of the business: it is not in the backup, and it
-- belongs to no person, so it has no `user_id`.
CREATE TABLE print_done_state (
    serial    TEXT PRIMARY KEY,
    job       TEXT NOT NULL DEFAULT '',
    seen_at   TIMESTAMP TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now'))
);
