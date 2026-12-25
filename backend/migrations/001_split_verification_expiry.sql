-- Run against the application schema with all old workers stopped.
-- One atomic statement. The new column marks a completed upgrade.
DO $migration$
BEGIN
    LOCK TABLE users IN ACCESS EXCLUSIVE MODE;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'users'::regclass
          AND attname = 'verification_expires' AND NOT attisdropped
    ) THEN
        ALTER TABLE users ADD COLUMN verification_expires timestamp without time zone;
        -- The legacy shared timestamp may belong to either workflow.
        UPDATE users SET verification_token = NULL,
                         reset_password_token = NULL,
                         reset_password_expires = NULL
        WHERE verification_token IS NOT NULL OR reset_password_token IS NOT NULL
           OR reset_password_expires IS NOT NULL;
    END IF;
END
$migration$;
