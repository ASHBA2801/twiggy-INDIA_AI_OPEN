-- Add payment_transactions table for Razorpay Test Payments Portal.
CREATE TABLE IF NOT EXISTS payment_transactions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    order_id TEXT REFERENCES orders(id) ON DELETE SET NULL,
    gateway TEXT NOT NULL DEFAULT 'RAZORPAY',
    mode TEXT NOT NULL CHECK (mode IN ('RAZORPAY_TEST', 'TEST_PORTAL')),
    razorpay_order_id TEXT UNIQUE NOT NULL,
    razorpay_payment_id TEXT,
    razorpay_signature TEXT,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    currency TEXT NOT NULL DEFAULT 'INR',
    payment_method TEXT NOT NULL DEFAULT 'RAZORPAY',
    status TEXT NOT NULL CHECK (status IN ('CREATED', 'PAID', 'FAILED', 'CANCELLED')),
    address_id TEXT NOT NULL,
    item_allergen_notes_json TEXT NOT NULL DEFAULT '{}',
    failure_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    verified_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_payment_transactions_user_id ON payment_transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_payment_transactions_order_id ON payment_transactions(order_id);
