import { useRef, useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { useAdmin } from '../AdminAuthProvider';
import { adminApi, AdminApiError, NetworkError } from '../api';
import { adminStrings } from '../strings';
import { useAdminHead } from '../useAdminHead';

function validateNext(value: string | null): string {
  if (!value || !/^\/admin(?:\/|\?|$)/.test(value) || value.includes('//')) {
    return '/admin';
  }
  return value;
}

export default function AdminLoginPage() {
  useAdminHead(adminStrings.login.title);
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { status, sessionNotice, completeLogin, clearSessionNotice } = useAdmin();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [emailError, setEmailError] = useState('');
  const [passwordError, setPasswordError] = useState('');
  const [serverError, setServerError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const nextPath = validateNext(searchParams.get('next'));

  if (status === 'authenticated') {
    return <Navigate to={nextPath} replace />;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    clearSessionNotice();
    const trimmedEmail = email.trim();
    let nextEmailError = '';
    let nextPasswordError = '';

    if (!trimmedEmail) {
      nextEmailError = adminStrings.login.emailRequired;
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      nextEmailError = adminStrings.login.emailInvalid;
    }
    if (!password) {
      nextPasswordError = adminStrings.login.passwordRequired;
    }

    setEmailError(nextEmailError);
    setPasswordError(nextPasswordError);
    setServerError('');

    if (nextEmailError) {
      emailRef.current?.focus();
      return;
    }
    if (nextPasswordError) {
      passwordRef.current?.focus();
      return;
    }

    setSubmitting(true);
    try {
      await adminApi.login(trimmedEmail, password);
      try {
        const profile = await adminApi.verifyMe();
        completeLogin(profile);
      } catch (error) {
        if (import.meta.env.DEV && error instanceof AdminApiError) {
          console.error('[admin] post-login /me failed', {
            status: error.status,
            code: error.code,
            message: error.message,
          });
        }
        throw error;
      }
      navigate(nextPath, { replace: true });
    } catch (error) {
      if (error instanceof NetworkError) {
        setServerError(adminStrings.login.networkError);
      } else if (error instanceof AdminApiError) {
        if (error.code === 'invalid_credentials') {
          setServerError(adminStrings.login.invalidCredentials);
        } else if (error.code === 'admin_not_configured') {
          setServerError(adminStrings.login.notConfigured);
        } else {
          setServerError(error.message);
        }
      } else {
        setServerError(adminStrings.login.networkError);
      }
      setPassword('');
    } finally {
      setSubmitting(false);
    }
  };

  const steps = adminStrings.login.steps;

  return (
    <div className="min-h-screen bg-[#F4F7FC] text-sm">
      <div className="mx-auto flex min-h-screen w-full max-w-[1320px] flex-col-reverse gap-10 px-6 py-10 min-[900px]:grid min-[900px]:grid-cols-[1fr_0.78fr] min-[900px]:items-start min-[900px]:gap-16 min-[900px]:px-12 min-[900px]:py-16">
        <section aria-labelledby="admin-login-headline" className="pt-2">
          <div className="flex items-center gap-3">
            <span className="flex h-11 w-11 items-center justify-center rounded-full bg-[#0B2A5B] text-lg font-bold text-white">
              C
            </span>
            <span className="text-2xl font-bold text-[#0B2A5B]">{adminStrings.brand}</span>
          </div>

          <h1 id="admin-login-headline" className="mt-12 text-4xl font-bold leading-tight text-[#0B2A5B] min-[900px]:text-5xl">
            <span className="block">Trusted answers start</span>
            <span className="block">with trusted sources.</span>
          </h1>

          <h2 className="mt-10 text-xl font-bold text-[#0B2A5B]">{adminStrings.login.subtitle}</h2>
          <p className="main-copy mt-3 max-w-xl text-slate-500">{adminStrings.login.introduction}</p>

          <div className="mt-8 max-w-xl rounded-lg border border-[#D3E0F5] bg-[#E8F0FC] p-4">
            <ol className="space-y-3">
              {steps.map((step, index) => (
                <li key={step} className="flex gap-4 text-sm font-semibold text-[#0B2A5B]">
                  <span aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
                  <span>{step}</span>
                </li>
              ))}
            </ol>
          </div>

          <p className="mt-6 text-xs text-slate-500">{adminStrings.login.footnote}</p>
        </section>

        <section className="rounded-xl border border-[#DCE3EE] bg-white p-7 shadow-sm">
          {sessionNotice && (
            <p role="status" className="mb-5 rounded-md border border-[#C9D8F0] bg-[#EAF1FB] p-3 text-sm font-semibold text-[#0B2A5B]">
              {adminStrings.login.sessionExpired}
            </p>
          )}

          <h2 className="text-2xl font-bold text-[#0B2A5B]">{adminStrings.login.welcome}</h2>
          <p className="mt-2 text-sm text-slate-500">{adminStrings.login.welcomeHelp}</p>

          <form className="mt-7" noValidate onSubmit={(event) => void handleSubmit(event)}>
            <div>
              <label htmlFor="admin-email" className="text-sm font-bold text-[#0B2A5B]">
                {adminStrings.login.emailLabel}
              </label>
              <input
                ref={emailRef}
                id="admin-email"
                type="email"
                autoComplete="username"
                placeholder={adminStrings.login.emailPlaceholder}
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value);
                  setEmailError('');
                }}
                aria-invalid={Boolean(emailError)}
                aria-describedby={emailError ? 'admin-email-error' : undefined}
                className={`control-outline mt-2 w-full px-3 ${emailError ? 'border-2 border-[#B42318]' : ''}`}
              />
              {emailError && (
                <p id="admin-email-error" className="mt-2 text-sm font-semibold text-[#B42318]">
                  {emailError}
                </p>
              )}
            </div>

            <div className="mt-5">
              <label htmlFor="admin-password" className="text-sm font-bold text-[#0B2A5B]">
                {adminStrings.login.passwordLabel}
              </label>
              <div className="mt-2 flex flex-col gap-2 sm:flex-row">
                <input
                  ref={passwordRef}
                  id="admin-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={password}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    setPasswordError('');
                  }}
                  aria-invalid={Boolean(passwordError)}
                  aria-describedby={passwordError ? 'admin-password-error' : undefined}
                  className={`control-outline w-full px-3 ${passwordError ? 'border-2 border-[#B42318]' : ''}`}
                />
                <button
                  type="button"
                  className="control-outline shrink-0 px-4 text-sm font-semibold"
                  aria-pressed={showPassword}
                  aria-controls="admin-password"
                  onClick={() => setShowPassword((visible) => !visible)}
                >
                  {showPassword ? adminStrings.login.hidePassword : adminStrings.login.showPassword}
                </button>
              </div>
              {passwordError && (
                <p id="admin-password-error" className="mt-2 text-sm font-semibold text-[#B42318]">
                  {passwordError}
                </p>
              )}
            </div>

            {serverError && (
              <div role="alert" className="mt-5 rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-3 text-sm font-semibold text-[#B42318]">
                {serverError}
              </div>
            )}

            <div className="mt-6 space-y-3">
              <button
                type="submit"
                className="primary-button w-full font-bold"
                disabled={submitting}
                aria-busy={submitting}
              >
                {submitting ? adminStrings.login.signingIn : adminStrings.login.signIn}
              </button>
              <Link to="/" className="control-outline flex min-h-[44px] items-center justify-center rounded-lg px-4 text-sm font-semibold">
                {adminStrings.login.backToPublic}
              </Link>
            </div>
          </form>

          <p className="mt-6 text-xs leading-relaxed text-slate-500">{adminStrings.login.authorization}</p>
        </section>
      </div>
    </div>
  );
}
