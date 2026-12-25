-- Run with writers stopped, including once more immediately before 2D.2 cutover.
-- An approval without a rental is evidence for review, never proof of occupancy.
LOCK TABLE properties, rental_applications, rentals, legacy_rental_cases IN SHARE ROW EXCLUSIVE MODE;

INSERT INTO legacy_rental_cases (property_id, application_id, issue)
SELECT p.id, a.id, 'LEGACY_APPROVAL'
FROM rental_applications a
LEFT JOIN properties p ON p.id = a.property_id
WHERE a.status = 'APPROVED'
  AND NOT EXISTS (SELECT FROM rentals r WHERE r.application_id = a.id)
  AND NOT EXISTS (SELECT FROM legacy_rental_cases c WHERE c.application_id = a.id);

INSERT INTO legacy_rental_cases (property_id, issue)
SELECT p.id, 'UNMATCHED_RENTED'
FROM properties p
WHERE p.status = 'RENTED'
  AND NOT EXISTS (SELECT FROM rental_applications a
                  WHERE a.property_id = p.id AND a.status = 'APPROVED')
  AND NOT EXISTS (SELECT FROM legacy_rental_cases c
                  WHERE c.property_id = p.id AND c.application_id IS NULL);
