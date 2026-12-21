-- Migration: Delivery Partner Portal, Google Maps SDK dispatch metadata, and live location logs
-- Applies idempotently to PostgreSQL.

ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS user_id TEXT UNIQUE REFERENCES users(id);
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS rating DOUBLE PRECISION NOT NULL DEFAULT 4.8;
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS rating_count INTEGER NOT NULL DEFAULT 120;
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS availability_status TEXT NOT NULL DEFAULT 'AVAILABLE';
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS current_lat DOUBLE PRECISION NOT NULL DEFAULT 12.9716;
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS current_lng DOUBLE PRECISION NOT NULL DEFAULT 77.6412;
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS location_updated_at TEXT;

ALTER TABLE orders ADD COLUMN IF NOT EXISTS dispatch_status TEXT NOT NULL DEFAULT 'ASSIGNED';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS waitlist_reason TEXT NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS assigned_at TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS partner_payout_amount INTEGER NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS estimated_delivery_mins INTEGER NOT NULL DEFAULT 28;

CREATE TABLE IF NOT EXISTS delivery_location_logs (
    id TEXT PRIMARY KEY,
    partner_id TEXT NOT NULL REFERENCES delivery_partner_directory(id) ON DELETE CASCADE,
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    heading DOUBLE PRECISION,
    recorded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_delivery_location_logs_partner_time
    ON delivery_location_logs (partner_id, recorded_at DESC);
