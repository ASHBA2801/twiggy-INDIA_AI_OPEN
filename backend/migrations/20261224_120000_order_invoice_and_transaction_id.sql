-- Add invoice metadata and payment transaction reference columns to orders.

ALTER TABLE orders ADD COLUMN IF NOT EXISTS transaction_id TEXT NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS invoice_number TEXT NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS invoice_generated_at TEXT;

UPDATE orders
SET transaction_id = CONCAT(
    'TXN-',
    CASE UPPER(COALESCE(payment_method, 'UPI'))
        WHEN 'UPI' THEN 'UPI'
        WHEN 'CARD' THEN 'CRD'
        WHEN 'COD' THEN 'COD'
        ELSE 'PAY'
    END,
    '-',
    UPPER(REGEXP_REPLACE(REPLACE(id, 'TWG-', ''), '[^A-Za-z0-9]', '', 'g'))
)
WHERE COALESCE(transaction_id, '') = '';

UPDATE orders
SET invoice_number = CONCAT(
    'INV-',
    REPLACE(SUBSTRING(COALESCE(placed_at, '2026-01-01') FROM 1 FOR 10), '-', ''),
    '-',
    UPPER(REGEXP_REPLACE(REPLACE(id, 'TWG-', ''), '[^A-Za-z0-9]', '', 'g'))
)
WHERE COALESCE(invoice_number, '') = '';

UPDATE orders
SET invoice_generated_at = COALESCE(delivered_at, placed_at)
WHERE invoice_generated_at IS NULL;
