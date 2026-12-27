import { clearSession } from '../auth/session';
import useAuthAction from '../auth/useAuthAction';
import { useState } from 'react';
import { useSearchParams, useNavigate, Link } from 'react-router-dom';
import api from '../api';
import { Lock, Loader2, AlertCircle } from 'lucide-react';

const ResetPassword = () => {
  const [searchParams] = useSearchParams();
  const token = searchParams.get('token');
  const [password, setPassword] = useState('');
  const action = useAuthAction();
  const [error, setError] = useState('');
  const [invalid, setInvalid] = useState(!token);
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (invalid) return;
    const previousSession = localStorage.getItem('token');
    if (!action.begin()) return;
    setError('');
    try {
      await api.post('/auth/reset-password', { token, new_password: password });
      clearSession(previousSession);
      navigate('/login', { replace: true, state: { passwordReset: true } });
    } catch (err) {
      if (action.limited(err)) return;
      if (err.response?.status === 400) setInvalid(true);
      else setError('Unable to reset your password. Please try again.');
    } finally {
      action.finish();
    }
  };

  return (
    <div className="min-h-[85vh] flex items-center justify-center px-4 py-12 font-sans text-ink-900 bg-white">
      <div className="w-full max-w-md bg-white rounded-3xl shadow-[0_10px_40px_rgb(0,0,0,0.06)] border border-[#dce2d9] p-8 sm:p-10">
        <div className="text-center mb-8">
          <h2 className="text-3xl font-bold text-[#1c2c22]">Create New Password</h2>
          <p className="text-[#4d5d52] mt-1.5 text-sm">Enter your new secure password below.</p>
        </div>
        
        {error && (
          <div className="bg-red-50 text-red-600 p-3.5 rounded-xl text-sm mb-6 border border-red-100 flex items-start gap-2 font-medium">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" /> <span>{error}</span>
          </div>
        )}

        {invalid ? (
          <p role="alert" className="text-sm text-red-600 text-center">
            This reset link is invalid or expired.{' '}
            <Link to="/forgot-password" className="underline">Request a new link</Link>
          </p>
        ) : <form onSubmit={handleSubmit} className="space-y-4">
          <div className="relative">
            <Lock className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-ink-400" />
            <input aria-label="New password" autoComplete="new-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={6} className="w-full pl-11 pr-4 py-3.5 bg-[#f7f8f5] border border-[#dce2d9] rounded-xl text-ink-900 placeholder-ink-400 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#1c2c22]" placeholder="New Password" />
          </div>
          <button type="submit" disabled={action.disabled} className="w-full bg-[#1c2c22] text-white font-medium py-3.5 px-4 rounded-xl hover:bg-[#2c6545] transition-all duration-200 shadow-sm flex items-center justify-center gap-2 text-sm disabled:opacity-60">
            {action.remaining ? `Try again in ${action.remaining}s` : action.loading ? <Loader2 className="w-5 h-5 animate-spin" /> : 'Save Password'}
          </button>
        </form>}
        <div className="text-center mt-6">
          <Link to="/login" className="text-sm font-semibold text-[#4d5d52] hover:text-[#1c2c22]">Cancel</Link>
        </div>
      </div>
    </div>
  );
};

export default ResetPassword;