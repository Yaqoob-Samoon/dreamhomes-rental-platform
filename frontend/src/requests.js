// Only the most recent read may update a screen. Aborting is an optimization;
// the identity check also protects against transports that ignore abort.
export function createLatestRequest() {
  let active;
  return {
    start() {
      active?.abort();
      const controller = new AbortController();
      active = controller;
      return {
        signal: controller.signal,
        isCurrent: () => active === controller && !controller.signal.aborted,
      };
    },
    cancel() {
      active?.abort();
      active = undefined;
    },
  };
}

export function filterParams(filters) {
  return Object.fromEntries(
    Object.entries(filters).filter(([, value]) => value !== '' && value != null)
  );
}

export function mergeChatMessages(existing, incoming, viewerId, peerId) {
  const byId = new Map();
  const viewer = Number(viewerId);
  const peer = Number(peerId);
  if (!viewer || !peer) return [];
  for (const item of [...existing, ...incoming]) {
    if (!Number.isInteger(item?.id) || typeof item.message !== 'string') continue;
    const sender = Number(item.sender_id);
    const receiver = Number(item.receiver_id);
    if (!((sender === viewer && receiver === peer) || (sender === peer && receiver === viewer))) continue;
    const previous = byId.get(item.id);
    byId.set(item.id, { ...item, is_read: Boolean(previous?.is_read || item.is_read) });
  }
  return [...byId.values()].sort((a, b) =>
    Date.parse(a.created_at) - Date.parse(b.created_at) || a.id - b.id
  );
}
