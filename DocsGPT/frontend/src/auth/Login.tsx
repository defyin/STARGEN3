import { FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router-dom';

import Spinner from '../components/Spinner';
import useAuth from '../hooks/useTokenAuth';

export default function Login() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { authType, isAuthLoading, login, token, user } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (authType && authType !== 'user_login') {
      navigate('/');
    }
  }, [authType, navigate]);

  useEffect(() => {
    if (authType === 'user_login' && token && user) {
      navigate('/', { replace: true });
    }
  }, [authType, navigate, token, user]);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);
    const result = await login(username.trim(), password);
    if (!result.success) {
      setError(
        result.message ?? t('auth.loginError', 'Invalid username or password'),
      );
    }
    setIsSubmitting(false);
  };

  if (
    !authType ||
    (authType === 'user_login' && isAuthLoading && !isSubmitting)
  ) {
    return (
      <div className="flex h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  }

  if (authType !== 'user_login') {
    return null;
  }

  return (
    <div className="dark:bg-raisin-black flex min-h-screen items-center justify-center bg-gray-50 px-4">
      <div className="dark:bg-eerie-black w-full max-w-md rounded-3xl bg-white p-8 shadow-xl">
        <h1 className="text-jet text-center text-2xl font-semibold dark:text-white">
          {t('auth.loginTitle', 'STARGEN Login')}
        </h1>
        <p className="mt-2 text-center text-sm text-gray-500 dark:text-gray-300">
          {t(
            'auth.loginSubtitle',
            'Sign in with the account provided by your administrator.',
          )}
        </p>

        <form className="mt-8 space-y-4" onSubmit={handleSubmit}>
          <div>
            <label
              htmlFor="username"
              className="block text-sm font-medium text-gray-700 dark:text-gray-200"
            >
              {t('auth.username', 'Username')}
            </label>
            <input
              id="username"
              name="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              required
              className="dark:bg-space-cadet mt-1 w-full rounded-2xl border border-gray-300 px-4 py-2 text-sm shadow-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              autoComplete="username"
            />
          </div>
          <div>
            <label
              htmlFor="password"
              className="block text-sm font-medium text-gray-700 dark:text-gray-200"
            >
              {t('auth.password', 'Password')}
            </label>
            <input
              id="password"
              name="password"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              className="dark:bg-space-cadet mt-1 w-full rounded-2xl border border-gray-300 px-4 py-2 text-sm shadow-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              autoComplete="current-password"
            />
          </div>
          {error ? (
            <div className="bg-rosso-corsa/10 text-rosso-corsa dark:bg-rosso-corsa/20 rounded-2xl px-4 py-2 text-sm">
              {error}
            </div>
          ) : null}
          <button
            type="submit"
            disabled={isSubmitting}
            className="bg-purple-30 w-full rounded-2xl px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#6F3FD1] disabled:cursor-not-allowed disabled:opacity-70"
          >
            {isSubmitting
              ? t('auth.loggingIn', 'Signing in...')
              : t('auth.loginButton', 'Sign in')}
          </button>
        </form>

        <div className="mt-6 text-center text-xs text-gray-500 dark:text-gray-300">
          <span>
            {t('auth.defaultAdminHint', 'Default admin: admin / admin')}
          </span>
          <br />
          <Link to="/" className="text-purple-400 hover:underline">
            {t('auth.backToHome', 'Back to application')}
          </Link>
        </div>
      </div>
    </div>
  );
}
