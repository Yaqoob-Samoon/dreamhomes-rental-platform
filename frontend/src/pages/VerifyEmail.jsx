import { Link } from 'react-router-dom';
import { ShieldCheck } from 'lucide-react';

export default function VerifyEmail() {
  return (
    <div className="flex min-h-[60vh] items-center justify-center px-4 text-center">
      <section className="dh-panel w-full max-w-md space-y-5 p-8">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-50 text-brand-700">
          <ShieldCheck className="h-7 w-7" aria-hidden="true" />
        </div>
        <h1 className="text-2xl font-semibold text-ink-900">Verify your email with a code</h1>
        <p className="text-sm leading-relaxed text-ink-600">
          DreamHomes uses six-digit email verification codes. This old verification link is no longer supported.
          Sign in to continue verification and request a new code if needed.
        </p>
        <Link to="/login" className="dh-primary w-full">Continue to sign in</Link>
      </section>
    </div>
  );
}
