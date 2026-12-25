-- Stop all writers, audit and rerun 005 before the first cutover.
-- Execute in a single transaction with a trusted application search_path.
LOCK TABLE properties, legacy_rental_cases, rentals, rental_applications IN ACCESS EXCLUSIVE MODE;

DO $check$
BEGIN
    IF EXISTS (SELECT FROM rental_applications WHERE status = 'PENDING'
               GROUP BY tenant_id, property_id HAVING count(*) > 1) THEN
        RAISE EXCEPTION 'Duplicate pending applications require reconciliation';
    END IF;
    IF EXISTS (
        SELECT FROM rental_applications a
        LEFT JOIN users t ON t.id = a.tenant_id
        LEFT JOIN users l ON l.id = a.landlord_id
        LEFT JOIN properties p ON p.id = a.property_id
        WHERE t.role IS DISTINCT FROM 'TENANT' OR l.role IS DISTINCT FROM 'LANDLORD'
           OR p.landlord_id IS DISTINCT FROM a.landlord_id OR p.id IS NULL
           OR num_nulls(a.status, a.occupants, a.move_in_date, a.created_at, a.updated_at) > 0
           OR NOT isfinite(a.move_in_date) OR a.occupants NOT BETWEEN 1 AND 15
    ) THEN
        RAISE EXCEPTION 'Invalid historical application data or participants';
    END IF;
    IF EXISTS (
        SELECT FROM rental_applications a
        WHERE a.status = 'APPROVED'
          AND NOT EXISTS (SELECT FROM rentals r WHERE r.application_id = a.id)
          AND NOT EXISTS (SELECT FROM legacy_rental_cases c
                          WHERE c.application_id = a.id AND c.property_id = a.property_id)
    ) OR EXISTS (
        SELECT FROM properties p WHERE p.status = 'RENTED'
          AND NOT EXISTS (SELECT FROM rentals r WHERE r.property_id = p.id AND r.status IN ('RESERVED','CONFIRMED'))
          AND NOT EXISTS (SELECT FROM legacy_rental_cases c WHERE c.property_id = p.id AND c.resolved_at IS NULL)
    ) OR EXISTS (
        SELECT FROM legacy_rental_cases c JOIN rental_applications a ON a.id = c.application_id
        WHERE c.property_id IS DISTINCT FROM a.property_id
    ) THEN
        RAISE EXCEPTION 'Untracked or mismatched rental history. Audit and reconcile before cutover';
    END IF;
    IF EXISTS (
        SELECT FROM rentals r JOIN properties p ON p.id = r.property_id
        WHERE r.status IN ('RESERVED','CONFIRMED') AND
            (p.status IS DISTINCT FROM 'RENTED' OR EXISTS (
                SELECT FROM rental_applications a WHERE a.property_id = p.id AND a.status = 'PENDING'))
    ) THEN
        RAISE EXCEPTION 'Inconsistent active rental';
    END IF;
END
$check$;

ALTER TABLE rental_applications
    ALTER COLUMN tenant_id SET NOT NULL,
    ALTER COLUMN landlord_id SET NOT NULL,
    ALTER COLUMN property_id SET NOT NULL,
    ALTER COLUMN move_in_date SET NOT NULL,
    ALTER COLUMN occupants SET NOT NULL,
    ALTER COLUMN status SET NOT NULL,
    ALTER COLUMN created_at SET NOT NULL,
    ALTER COLUMN updated_at SET NOT NULL;

-- Rebuild under the maintenance lock so a same-name drifted definition cannot pass.
ALTER TABLE rental_applications
    DROP CONSTRAINT IF EXISTS ck_application_terms,
    ADD CONSTRAINT ck_application_terms CHECK (occupants BETWEEN 1 AND 15 AND isfinite(move_in_date));

CREATE INDEX IF NOT EXISTS ix_application_property_status ON rental_applications (property_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS uq_application_pending
    ON rental_applications (property_id, tenant_id) WHERE status = 'PENDING';

DO $verify$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_index
        WHERE indexrelid = 'uq_application_pending'::regclass
          AND indrelid = 'rental_applications'::regclass AND indisunique AND indisvalid
          AND indnkeyatts = 2 AND pg_get_indexdef(indexrelid, 1, true) = 'property_id'
          AND pg_get_indexdef(indexrelid, 2, true) = 'tenant_id'
          AND pg_get_expr(indpred, indrelid) = '(status = ''PENDING''::applicationstatus)'
    ) THEN
        RAISE EXCEPTION 'Unexpected pending application index definition';
    END IF;
END
$verify$;

CREATE OR REPLACE FUNCTION guard_application_decision() RETURNS trigger
LANGUAGE plpgsql AS $guard$
BEGIN
    IF OLD.status <> 'PENDING' OR NEW.version <> OLD.version + 1 OR
       (NEW.status <> 'PENDING' AND (NEW.decided_at IS NULL OR
                                    coalesce(btrim(NEW.decision_reason), '') = '')) THEN
        RAISE EXCEPTION 'Invalid application transition' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$guard$;

DROP TRIGGER IF EXISTS application_decision ON rental_applications;
CREATE TRIGGER application_decision BEFORE UPDATE ON rental_applications
FOR EACH ROW EXECUTE FUNCTION guard_application_decision();

CREATE OR REPLACE FUNCTION guard_rental_hold() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $guard$
BEGIN
    PERFORM FROM properties WHERE id = NEW.property_id FOR UPDATE;
    IF EXISTS (SELECT FROM legacy_rental_cases WHERE property_id = NEW.property_id AND resolved_at IS NULL)
       OR EXISTS (
           SELECT FROM rental_applications a
           WHERE a.property_id = NEW.property_id AND a.status = 'APPROVED' AND a.id <> NEW.application_id
             AND NOT EXISTS (SELECT FROM rentals r WHERE r.application_id = a.id)
             AND NOT EXISTS (SELECT FROM legacy_rental_cases c WHERE c.application_id = a.id
                             AND c.property_id = a.property_id AND c.resolved_at IS NOT NULL)
       ) THEN
        RAISE EXCEPTION 'Rental history unresolved' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$guard$;

DROP TRIGGER IF EXISTS rental_hold ON rentals;
CREATE TRIGGER rental_hold BEFORE INSERT OR UPDATE OF property_id, application_id ON rentals
FOR EACH ROW EXECUTE FUNCTION guard_rental_hold();
