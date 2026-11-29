import { useState } from 'react';
import { ShieldCheck, User, Loader2, AlertCircle } from 'lucide-react';
import { login, register, type AuthUser } from '../api/client';

interface LoginViewProps {
  onLoggedIn: (user: AuthUser) => void;
}

export function LoginView({ onLoggedIn }: LoginViewProps) {
  // Toggle between "signin" and "signup" modes
  const [mode, setMode] = useState<'signin' | 'signup'>('signin');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Shared login handler used by both the form and quick-demo buttons
  const performLogin = async (userVal: string, passVal: string) => {
    setLoading(true);
    setError(null);
    try {
      const res = await login(userVal, passVal);
      onLoggedIn(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign in failed.');
    } finally {
      setLoading(false);
    }
  };

  // Handle Sign In or Sign Up form submission
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedUser = username.trim();
    if (!trimmedUser || !password) return;

    if (mode === 'signup') {
      if (trimmedUser.length < 3 || /\s/.test(trimmedUser)) {
        setError('Username must be at least 3 characters with no spaces.');
        return;
      }
      if (password.length < 6) {
        setError('Password must be at least 6 characters.');
        return;
      }
      if (password !== confirmPassword) {
        setError('Passwords do not match.');
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const res = await register(trimmedUser, password);
        onLoggedIn(res.user);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Sign up failed.');
      } finally {
        setLoading(false);
      }
      return;
    }

    await performLogin(trimmedUser, password);
  };

  return (
    <div className="login-page">
      <div className="login-card">
        <div className="login-brand">
          <img
            src="/pharmsight-logo.png"
            alt="PharmSight Research & Analytics"
            className="login-logo-img"
          />
        </div>

        {/* Sign In / Sign Up segmented switcher */}
        <div className="auth-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'signin'}
            className={`auth-tab ${mode === 'signin' ? 'auth-tab-active' : ''}`}
            onClick={() => {
              setMode('signin');
              setError(null);
            }}
          >
            Sign In
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'signup'}
            className={`auth-tab ${mode === 'signup' ? 'auth-tab-active' : ''}`}
            onClick={() => {
              setMode('signup');
              setError(null);
            }}
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleSubmit} className="login-form">
          <label className="field-label">
            Username
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder={mode === 'signup' ? 'min 3 chars, no spaces' : 'admin or user'}
              disabled={loading}
              className="text-input"
              autoComplete="username"
            />
          </label>

          <label className="field-label">
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === 'signup' ? 'min 6 characters' : 'Enter password'}
              disabled={loading}
              className="text-input"
              autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
            />
          </label>

          {mode === 'signup' && (
            <label className="field-label">
              Confirm Password
              <input
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter password"
                disabled={loading}
                className="text-input"
                autoComplete="new-password"
              />
            </label>
          )}

          {error && (
            <div className="alert alert-error" role="alert">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            className="btn btn-primary full-width"
            disabled={loading || !username.trim() || !password}
          >
            {loading ? (
              <>
                <Loader2 size={16} className="spin" />
                {mode === 'signup' ? 'Creating account…' : 'Signing in…'}
              </>
            ) : mode === 'signup' ? (
              'Create User Account'
            ) : (
              'Sign In'
            )}
          </button>
        </form>

        <div className="demo-divider">
          <span>Quick Demo Accounts</span>
        </div>

        {/* One-click demo buttons for Super Admin and Standard User */}
        <div className="demo-grid">
          <button
            type="button"
            className="demo-btn"
            disabled={loading}
            onClick={() => performLogin('admin', 'admin123')}
          >
            <ShieldCheck size={16} />
            <div>
              <strong>Super Admin</strong>
              <span>Upload &amp; manage docs</span>
            </div>
          </button>
          <button
            type="button"
            className="demo-btn"
            disabled={loading}
            onClick={() => performLogin('user', 'user123')}
          >
            <User size={16} />
            <div>
              <strong>Standard User</strong>
            </div>
          </button>
        </div>
      </div>
    </div>
  );
}
