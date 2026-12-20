-- Stock of the things that are used up by an order: packaging, parts and accessories. `stock` is how many (in the item's unit) are on the shelf now; it is
-- never typed in as a total: it changes by an amount (`stock_delta` of a save, "add to stock"), and by the orders that use the item (`stock_bookings`).
ALTER TABLE packaging_items ADD COLUMN stock NUM3 NOT NULL DEFAULT 0;
ALTER TABLE part_items ADD COLUMN stock NUM3 NOT NULL DEFAULT 0;
ALTER TABLE accessory_items ADD COLUMN stock NUM3 NOT NULL DEFAULT 0;

-- A loose line of an order (packaging or an accessory picked from its price list, and the accessory lines a model brings) says which item it is, so the
-- order can take it off the stock. Empty for every line that exists, and for a line that is no item: nothing is guessed from the description.
ALTER TABLE order_lines ADD COLUMN stock_kind TEXT NOT NULL DEFAULT '' CHECK (stock_kind IN ('', 'packaging', 'part', 'accessory'));
ALTER TABLE order_lines ADD COLUMN stock_item_id TEXT NOT NULL DEFAULT '';

-- What an order has taken off the stock, per item: the one record that lets a changed, cancelled or deleted order give back exactly what it took
-- (`stock_items.reconcile`). Written only there. The item is named, not referenced: an item that is deleted takes its stock with it.
CREATE TABLE stock_bookings (
    order_id  UUID TEXT NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    kind      TEXT NOT NULL CHECK (kind IN ('packaging', 'part', 'accessory')),
    item_id   TEXT NOT NULL,
    quantity  NUM3 NOT NULL,
    PRIMARY KEY (order_id, kind, item_id)
);
