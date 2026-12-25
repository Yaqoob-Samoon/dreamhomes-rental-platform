-- Apply in one transaction after 006. Never enqueue old notifications.
CREATE TABLE IF NOT EXISTS notification_deliveries (
    notification_id INTEGER NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
    channel VARCHAR NOT NULL,
    recipient_id INTEGER NOT NULL,
    subject VARCHAR,
    status VARCHAR NOT NULL DEFAULT 'PENDING',
    attempts INTEGER NOT NULL DEFAULT 0,
    available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (notification_id, channel),
    CONSTRAINT ck_delivery_channel CHECK (
        (channel = 'WEBSOCKET' AND subject IS NULL) OR
        (channel = 'EMAIL' AND subject IS NOT NULL AND subject IN ('Application Approved', 'Application Rejected'))
    ),
    CONSTRAINT ck_delivery_status CHECK (status IN ('PENDING','LEASED','SENT','FAILED','SKIPPED')),
    CONSTRAINT ck_delivery_attempts CHECK (attempts >= 0)
);

CREATE INDEX IF NOT EXISTS ix_delivery_due ON notification_deliveries
    (available_at, notification_id, channel) WHERE status IN ('PENDING','LEASED');
