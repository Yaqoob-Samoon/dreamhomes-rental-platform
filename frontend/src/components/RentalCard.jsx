import { useState } from 'react';
import { allowed } from '../workflows';

const primary = 'rounded-xl bg-[#1B1B18] text-white hover:bg-[#3F6652] px-5 py-3 text-sm font-semibold disabled:opacity-50';
const input = 'block mt-2 w-full border border-[#C3BDAC] bg-white rounded-xl p-3';

function Progress({ label, tenant, landlord }) {
  return (
    <div className="rounded-xl bg-[#FAF8F4] p-4 text-sm">
      <h4 className="font-semibold mb-1">{label}</h4>
      <p>Tenant · {tenant ? 'Acknowledged' : 'Waiting'}</p>
      <p>Landlord · {landlord ? 'Acknowledged' : 'Waiting'}</p>
    </div>
  );
}

export default function RentalCard({ rental, submit, busy }) {
  const [reason, setReason] = useState('');
  const [comment, setComment] = useState('');
  const can = action => allowed(rental, action);
  const run = (action, fields) => submit('rental', rental, action, fields);
  const reserved = rental.status === 'RESERVED';
  return (
    <article className="border border-[#E7E2D9] rounded-2xl bg-white p-5 sm:p-6 shadow-sm space-y-4 break-words">
      <div className="flex flex-wrap justify-between gap-2 items-center">
        <h3 className="font-bold text-lg">Property #{rental.property_id} · Rental #{rental.id}</h3>
        <span className="bg-[#FAF8F4] text-[#3F6652] text-xs font-bold rounded-full px-3 py-1">{rental.status}</span>
      </div>
      <p className="text-sm text-[#575447]">PKR {Number(rental.agreed_rent).toLocaleString()} / month · Move-in {rental.move_in_date} · Application #{rental.application_id}</p>
      {rental.status === 'CANCELLED' ? <p>Cancellation reason · {rental.cancellation_reason}</p> : (
        <div className="grid gap-3 sm:grid-cols-2">
          <Progress label="Move-in" tenant={rental.tenant_confirmed_at} landlord={rental.landlord_confirmed_at} />
          {!reserved && <Progress label="Completion" tenant={rental.tenant_completed_at} landlord={rental.landlord_completed_at} />}
        </div>
      )}
      {reserved && <p className="text-sm">Both participants must confirm on or after the move-in date in Pakistan.</p>}
      {can('confirm') && <button disabled={busy} className={primary} onClick={() => run('confirm')}>Confirm move-in</button>}
      {can('complete') && <button disabled={busy} className={primary} onClick={() => run('complete')}>Acknowledge completion</button>}
      {can('cancel') && (
        <details className="text-sm">
          <summary className="text-red-700 font-semibold cursor-pointer">Cancel reservation</summary>
          <form className="mt-3 space-y-3" onSubmit={e => { e.preventDefault(); run('cancel', { reason }); }}>
            <label className="block">Cancellation reason (shared with the other participant)
              <textarea required maxLength={1000} className={input} value={reason} onChange={e => setReason(e.target.value)} />
            </label>
            <button disabled={busy || !reason.trim()} className={primary}>Confirm cancellation</button>
          </form>
        </details>
      )}
      {rental.reviewed && <p className="text-sm text-[#3F6652]">Verified review submitted</p>}
      {can('review') && (
        <details className="text-sm">
          <summary className="cursor-pointer text-[#3F6652] font-semibold">Write a verified review</summary>
          <form className="space-y-3 mt-3" onSubmit={e => {
            e.preventDefault();
            run('review', { comment, rating: e.currentTarget.elements.rating.value });
          }}>
            <label className="block">Rating
              <select name="rating" className={input}>{[5, 4, 3, 2, 1].map(n => <option key={n} value={n}>{n} / 5</option>)}</select>
            </label>
            <label className="block">Public review
              <textarea value={comment} required className={input} onChange={e => setComment(e.target.value)} />
            </label>
            <p>Your name and review will be visible when the listing is public. You can submit once per rental.</p>
            <button disabled={busy || !comment.trim()} className={primary}>Post review</button>
          </form>
        </details>
      )}
    </article>
  );
}
