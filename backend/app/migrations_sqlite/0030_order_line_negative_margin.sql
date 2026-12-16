-- foreign_keys: off
-- A line of an order can have a negative margin: a discount. A model's price goes up, a customer still gets the old one, and the owner enters
-- that as a margin below zero (down to -100 %, which is free) on the line, so the cost stays the cost and the sales overview shows what is really
-- left. The margin was a CHECK (margin_pct >= 0) on the column and SQLite cannot change a CHECK, so `order_lines` is built again the way SQLite
-- documents (https://www.sqlite.org/lang_altertable.html, "Making Other Kinds Of Table Schema Changes"), as 0022 and 0026 did for `orders`: the new
-- table, the rows copied as they are, the old table dropped, the new one renamed, the indexes made again. Nothing points at `order_lines`.
--
-- The line above is read by the runner (`db.run_migrations`): it switches foreign keys off for this migration and checks before the commit that
-- no foreign key is broken. Every column is named on both sides of the copy: a column that is not named is not copied.

CREATE TABLE order_lines_new (
    id              UUID TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(4)) || '-' || hex(randomblob(2)) || '-4' || substr(hex(randomblob(2)), 2) || '-' || substr('89ab', 1 + (abs(random()) % 4), 1) || substr(hex(randomblob(2)), 2) || '-' || hex(randomblob(6)))),
    order_id        UUID TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    position        INTEGER NOT NULL,
    project_id      UUID TEXT REFERENCES projects(id) ON DELETE SET NULL,
    project_number  INTEGER,
    description     TEXT NOT NULL,
    quantity        INTEGER NOT NULL CHECK (quantity >= 1),
    unit_price      NUM2 NOT NULL CHECK (unit_price >= 0),
    vat_pct         NUM2 NOT NULL DEFAULT 0 CHECK (vat_pct >= 0 AND vat_pct <= 100),
    cost_price      NUM2 CHECK (cost_price >= 0),
    margin_pct      NUM2 CHECK (margin_pct >= -100),
    optional        BOOLEAN NOT NULL DEFAULT 0,
    packaging       BOOLEAN NOT NULL DEFAULT 0,
    base_price      NUM2 CHECK (base_price >= 0),
    price_rounding  TEXT CHECK (price_rounding IN ('none', '0.05', '0.10', '0.50', '1.00', '5.00', 'x.95', 'x.99'))
);

INSERT INTO order_lines_new (id, order_id, position, project_id, project_number, description, quantity, unit_price, vat_pct, cost_price, margin_pct,
                             optional, packaging, base_price, price_rounding)
SELECT id, order_id, position, project_id, project_number, description, quantity, unit_price, vat_pct, cost_price, margin_pct,
       optional, packaging, base_price, price_rounding
FROM order_lines;

DROP TABLE order_lines;
ALTER TABLE order_lines_new RENAME TO order_lines;

CREATE INDEX order_lines_order_idx ON order_lines (order_id, position);
CREATE INDEX order_lines_project_idx ON order_lines (project_id);
