-- Single read-only statement for Phase 1 and the 2D.1 cutover.
-- Returns IDs only. Multiple historical approvals are candidates, not proof of overlap.
WITH counts AS (
    SELECT property_id,
           count(*) FILTER (WHERE status = 'APPROVED') AS approved,
           count(*) FILTER (WHERE status = 'PENDING') AS pending
    FROM rental_applications GROUP BY property_id
), refs(source, id, property_id, actor, other_id) AS (
    SELECT 'application', id, property_id, tenant_id, landlord_id FROM rental_applications
    UNION ALL SELECT 'review', id, property_id, tenant_id, NULL FROM reviews
    UNION ALL SELECT 'inquiry', id, property_id, tenant_id, landlord_id FROM inquiries
    UNION ALL SELECT 'favorite', id, property_id, user_id, NULL FROM favorites
    UNION ALL SELECT 'image', id, property_id, NULL, NULL FROM property_images
    UNION ALL SELECT 'message', id, property_id, sender_id, receiver_id FROM messages
), findings(issue, source, record_ids) AS (
    SELECT 'DUPLICATE_PENDING', 'application', array_agg(id ORDER BY id)
    FROM rental_applications WHERE status = 'PENDING'
    GROUP BY property_id, tenant_id HAVING count(*) > 1
    UNION ALL
    SELECT 'MULTIPLE_APPROVALS', 'application', array_agg(id ORDER BY id)
    FROM rental_applications WHERE status = 'APPROVED'
    GROUP BY property_id HAVING count(*) > 1
    UNION ALL
    SELECT 'DUPLICATE_REVIEW', 'review', array_agg(id ORDER BY id)
    FROM reviews GROUP BY property_id, tenant_id HAVING count(*) > 1
    UNION ALL
    SELECT 'STATUS_CONFLICT', 'property', ARRAY[p.id]
    FROM properties p LEFT JOIN counts c ON c.property_id = p.id
    WHERE p.status IS NULL OR (p.status <> 'RENTED' AND c.approved > 0)
       OR (p.status = 'RENTED' AND (coalesce(c.approved, 0) <> 1 OR c.pending > 0))
    UNION ALL
    SELECT 'INVALID_APPLICATION', 'application', ARRAY[id] FROM rental_applications
    WHERE num_nulls(occupants, move_in_date, status, created_at, updated_at) > 0
       OR occupants NOT BETWEEN 1 AND 15 OR NOT isfinite(move_in_date)
    UNION ALL
    SELECT 'INVALID_REVIEW', 'review', ARRAY[id] FROM reviews
    WHERE num_nulls(rating, created_at, comment) > 0 OR rating NOT BETWEEN 1 AND 5
    UNION ALL
    SELECT 'INVALID_OWNER', 'property', ARRAY[p.id]
    FROM properties p LEFT JOIN users u ON u.id = p.landlord_id
    WHERE u.role IS DISTINCT FROM 'LANDLORD'
    UNION ALL
    SELECT 'INVALID_REFERENCE', r.source, ARRAY[r.id]
    FROM refs r
    LEFT JOIN properties p ON p.id = r.property_id
    LEFT JOIN users u ON u.id = r.actor
    LEFT JOIN users v ON v.id = r.other_id
    WHERE (p.id IS NULL AND (r.source <> 'message' OR r.property_id IS NOT NULL))
       OR (r.source <> 'image' AND u.id IS NULL)
       OR (r.source IN ('application','inquiry','message') AND v.id IS NULL)
       OR (r.source IN ('application','inquiry') AND r.other_id IS DISTINCT FROM p.landlord_id)
       OR (r.source IN ('application','review','inquiry') AND u.role IS DISTINCT FROM 'TENANT')
    UNION ALL
    SELECT 'INVALID_REFERENCE', 'notification', ARRAY[n.id]
    FROM notifications n LEFT JOIN users u ON u.id = n.user_id WHERE u.id IS NULL
)
SELECT * FROM findings ORDER BY issue, source, record_ids;
