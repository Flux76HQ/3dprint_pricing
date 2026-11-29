-- The label a carrier made for an order: the PDF PostNL sends (through Marktplaats, for instance) for a parcel, kept on the order so it can be printed on the
-- sheet of sticker paper the own labels use (`labels.py`). It belongs to the order and not to the customer: it names this parcel, its barcode and the address
-- it went to, so a copy of the order has none (`orders.duplicate_order` leaves it out) and it goes with its order (`ON DELETE CASCADE`).
--
-- `content` is not the file as it was uploaded but a one-page PDF made from its page (`labels.carrier_clean`: upright, without annotations or actions),
-- so what is kept is always something `labels.render_carrier` can place. `filename` is only what the file was called, to show it.
-- One per order: a new upload replaces the old one. Like the made invoices (`invoice_pdfs`) it lives in the database, never under UPLOAD_DIR.
CREATE TABLE order_carrier_labels (
    order_id    UUID TEXT PRIMARY KEY REFERENCES orders (id) ON DELETE CASCADE,
    filename    TEXT NOT NULL,
    content     BLOB NOT NULL,
    size_bytes  INTEGER NOT NULL,
    created_at  TIMESTAMP TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now'))
);
