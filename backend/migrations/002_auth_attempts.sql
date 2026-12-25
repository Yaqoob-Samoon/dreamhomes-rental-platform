-- Apply with psql --single-transaction -v ON_ERROR_STOP=1 before rollout.
CREATE TABLE IF NOT EXISTS auth_attempts (
    id bigserial PRIMARY KEY,
    bucket varchar(64) NOT NULL,
    occurred_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_auth_attempts_bucket_time ON auth_attempts (bucket, occurred_at);
CREATE INDEX IF NOT EXISTS ix_auth_attempts_expires_at ON auth_attempts (expires_at);
