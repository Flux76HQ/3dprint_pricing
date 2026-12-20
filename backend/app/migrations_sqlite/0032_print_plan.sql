-- The print planning (Verkoop -> Printplanning): the date and time a person hangs on one thing that has to be printed. That is one build plate of one
-- model of an order that is in progress; a model whose print time cannot be read (no sliced file) has one entry of its own (`plate` 0), and an order
-- without a model line too (`project_id` and `file_id` empty). The plates themselves are never stored: they are read from the calculations' print files
-- every time (`printplan.py`), so a re-sliced file shows its new time and only the chosen start is kept here.
--
-- `project_id` and `file_id` are names, not links: the plan entry stays (and is let go by `printplan`) when a calculation or a file goes.
-- `planned_start` is the wall-clock time as typed ("2026-12-21T09:30", no time zone: the person plans in their own day).
CREATE TABLE print_plan (
    order_id      UUID TEXT NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    project_id    TEXT NOT NULL DEFAULT '',
    file_id       TEXT NOT NULL DEFAULT '',
    plate         INTEGER NOT NULL DEFAULT 0,
    planned_start TEXT NOT NULL,
    PRIMARY KEY (order_id, project_id, file_id, plate)
);
