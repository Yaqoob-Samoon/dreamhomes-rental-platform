-- Run each numbered script in its own transaction. Commit before 004.
DO $migration$
BEGIN
    IF (SELECT atttypid FROM pg_attribute WHERE attrelid = 'rental_applications'::regclass
        AND attname = 'status' AND NOT attisdropped) IS DISTINCT FROM 'applicationstatus'::regtype
       OR enum_range(NULL::applicationstatus)::text NOT IN
          ('{PENDING,APPROVED,REJECTED}', '{PENDING,APPROVED,REJECTED,WITHDRAWN}') THEN
        RAISE EXCEPTION 'Unexpected application status definition';
    END IF;
    IF to_regtype('rentalstatus') IS NULL THEN
        CREATE TYPE rentalstatus AS ENUM ('RESERVED', 'CONFIRMED', 'COMPLETED', 'CANCELLED');
    ELSIF enum_range(NULL::rentalstatus)::text <> '{RESERVED,CONFIRMED,COMPLETED,CANCELLED}' THEN
        RAISE EXCEPTION 'Unexpected rental status definition';
    END IF;
END
$migration$;

ALTER TYPE applicationstatus ADD VALUE IF NOT EXISTS 'WITHDRAWN';
