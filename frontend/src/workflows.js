export function allowed(record, action) {
  return Number.isSafeInteger(record?.version) && record.version > 0 &&
    Array.isArray(record.actions) && record.actions.includes(action);
}

export function command(kind, record, action, fields = {}) {
  if (!allowed(record, action)) throw new Error('Unavailable action');
  const { id, version } = record;
  if (kind === 'application') {
    if (action === 'withdraw') return { method: 'put', url: `/applications/${id}/withdraw`, data: { version } };
    if (['approve', 'reject'].includes(action)) {
      return { method: 'put', url: `/applications/${id}/status`, data: { version, status: action === 'approve' ? 'APPROVED' : 'REJECTED' } };
    }
  }
  if (kind === 'property' && ['delete', 'renew', 'submit'].includes(action)) {
    const remove = action === 'delete';
    return { method: remove ? 'delete' : 'put', url: `/properties/${id}${remove ? '' : '/' + action}`, params: { version } };
  }
  if (kind === 'rental') {
    if (action === 'review') {
      const rating = Number(fields.rating);
      if (!fields.comment?.trim() || !Number.isInteger(rating) || rating < 1 || rating > 5) throw new Error('Invalid review');
      return { method: 'post', url: `/properties/${record.property_id}/reviews`,
        data: { rental_id: id, version, rating, comment: fields.comment.trim() } };
    }
    if (['cancel', 'complete', 'confirm'].includes(action)) {
      const data = { version };
      if (action === 'cancel') {
        data.reason = fields.reason?.trim();
        if (!data.reason) throw new Error('Reason required');
      }
      return { method: 'put', url: `/rentals/${id}/${action}`, data };
    }
  }
  throw new Error('Unknown action');
}

export function decisionReason(app) {
  if (!['REJECTED', 'WITHDRAWN'].includes(app.status)) return '';
  return ({
    LANDLORD_DECISION: 'The landlord declined this application.',
    APPLICANT_WITHDRAWAL: 'The applicant withdrew this application.',
    OTHER_APPLICATION_APPROVED: 'The landlord approved another application.',
    PROPERTY_TERMS_CHANGED: 'The listing changed. Review the new terms before applying again.',
  })[app.decision_reason] || 'No reason was recorded.';
}

export function requestError(error) {
  const { status, data } = error.response || {};
  if (status === 409) return 'Conflict. Check the latest details before trying again. Your request was not repeated.';
  if (status === 403 || status === 401) return 'You do not have access to this action.';
  if (status === 404) return 'This item is no longer available.';
  if (status === 422) return 'Check the required fields and try again.';
  return typeof data?.detail === 'string' && status < 500 ? data.detail : 'Unable to confirm the result. Check the latest details.';
}

export function karachiDate(now = new Date()) {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Karachi' }).format(now);
}

export function mergeNotifications(current, incoming) {
  const byId = new Map(current.map(n => [n.id, n]));
  for (const n of incoming) {
    if (!Number.isSafeInteger(n?.id)) continue;
    byId.set(n.id, { ...n, is_read: Boolean(n.is_read || byId.get(n.id)?.is_read) });
  }
  return [...byId.values()].sort((a, b) => b.id - a.id);
}

export function notificationPath(notification, role) {
  const { type, related_id: id } = notification;
  if (role === 'ADMIN') return '/admin';
  const tab = type === 'RENTAL_STATUS' ? 'rentals'
    : ['APPLICATION_STATUS', 'NEW_APPLICATION'].includes(type) ? 'applications'
    : role === 'LANDLORD' ? 'properties' : 'applications';
  return `/dashboard?tab=${tab}` + (Number.isSafeInteger(id) ? `&property=${id}` : '');
}
