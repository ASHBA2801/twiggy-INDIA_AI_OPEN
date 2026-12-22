-- Support ticket tracking, nullable order link for general service requests, and chronological event timeline

ALTER TABLE order_support_tickets ALTER COLUMN order_id DROP NOT NULL;
ALTER TABLE order_support_tickets ALTER COLUMN restaurant_id DROP NOT NULL;

ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS subject TEXT NOT NULL DEFAULT '';
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS resolution_note TEXT NOT NULL DEFAULT '';
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS resolved_at TEXT;

CREATE TABLE IF NOT EXISTS support_ticket_events (
    id TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL REFERENCES order_support_tickets(id) ON DELETE CASCADE,
    actor_type TEXT NOT NULL CHECK (actor_type IN ('CUSTOMER', 'RESTAURANT', 'SYSTEM')),
    actor_label TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('CREATED', 'STATUS_CHANGED', 'MESSAGE', 'RESOLVED')),
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_order_support_tickets_user_id ON order_support_tickets(user_id);
CREATE INDEX IF NOT EXISTS idx_order_support_tickets_order_id ON order_support_tickets(order_id);
CREATE INDEX IF NOT EXISTS idx_support_ticket_events_ticket_id ON support_ticket_events(ticket_id);
