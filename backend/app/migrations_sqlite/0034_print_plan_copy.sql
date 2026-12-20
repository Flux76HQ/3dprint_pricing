-- The print planning lists a line of 3 pieces as 3 entries of their own, so each piece gets its own start: `copy` is which piece of the line (1, 2, ...). What was
-- planned before is the first piece (`DEFAULT 1`), so no start is lost. `print_plan` has no children, so it can be rebuilt without turning the foreign keys off.
CREATE TABLE print_plan_new (
    order_id      UUID TEXT NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    project_id    TEXT NOT NULL DEFAULT '',
    file_id       TEXT NOT NULL DEFAULT '',
    plate         INTEGER NOT NULL DEFAULT 0,
    copy          INTEGER NOT NULL DEFAULT 1,
    planned_start TEXT NOT NULL,
    PRIMARY KEY (order_id, project_id, file_id, plate, copy)
);
INSERT INTO print_plan_new (order_id, project_id, file_id, plate, planned_start) SELECT order_id, project_id, file_id, plate, planned_start FROM print_plan;
DROP TABLE print_plan;
ALTER TABLE print_plan_new RENAME TO print_plan;
