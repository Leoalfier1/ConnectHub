import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAdmin } from './AdminAuthProvider';
import { adminApi } from './api';
import { adminStrings } from './strings';

const NAV_ITEMS = [
  { to: '/admin', label: adminStrings.dashboard, end: true },
  { to: '/admin/documents', label: adminStrings.documents, end: false },
  { to: '/admin/upload', label: adminStrings.uploadSource, end: false },
  { to: '/admin/review', label: adminStrings.reviewQueue, end: false },
  { to: '/admin/knowledge-base', label: adminStrings.knowledgeBase, end: false },
];

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
const DESKTOP_QUERY = '(min-width: 960px)';
const MOBILE_QUERY = '(max-width: 959px)';

export default function AdminLayout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const { user, clearSession } = useAdmin();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);

  const handleLogout = async () => {
    try {
      await adminApi.logout();
    } catch {
      clearSession();
      navigate('/admin/login');
      return;
    }
    clearSession();
    navigate('/admin/login');
  };

  useEffect(() => {
    setMenuOpen(false);
  }, [pathname, search]);

  useEffect(() => {
    const desktop = window.matchMedia(DESKTOP_QUERY);
    const onChange = (event: MediaQueryListEvent) => {
      if (event.matches) {
        setMenuOpen(false);
      }
    };
    desktop.addEventListener('change', onChange);
    return () => desktop.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    if (!menuOpen) {
      return;
    }
    const previousOverflow = document.body.style.overflow;
    const menuButton = menuButtonRef.current;
    document.body.style.overflow = 'hidden';
    const focusableItems = () =>
      Array.from(sidebarRef.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    const frame = window.requestAnimationFrame(() => focusableItems()[0]?.focus());

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setMenuOpen(false);
        return;
      }
      if (event.key !== 'Tab') {
        return;
      }
      const items = focusableItems();
      if (items.length === 0) {
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;
      if (event.shiftKey && (active === first || !sidebarRef.current?.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && active === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', onKeyDown);
    return () => {
      window.cancelAnimationFrame(frame);
      document.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = previousOverflow;
      if (window.matchMedia(MOBILE_QUERY).matches) {
        menuButton?.focus();
      }
    };
  }, [menuOpen]);

  return (
    <div className="admin-shell" data-menu-open={menuOpen}>
      <a href="#admin-main" className="skip-link">
        {adminStrings.skipToMain}
      </a>

      {menuOpen && (
        <div
          className="admin-backdrop"
          aria-hidden="true"
          onClick={() => setMenuOpen(false)}
        />
      )}

      <aside ref={sidebarRef} id="admin-sidebar" className="admin-sidebar">
        <nav id="admin-nav" aria-label={adminStrings.adminNavigation} className="admin-nav">
          <div className="admin-brand">
            <span className="admin-brand-mark">C</span>
            <span className="text-lg font-bold">{adminStrings.brand}</span>
          </div>

          <div className="admin-nav-heading">
            <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-white">
              {adminStrings.administrator}
            </p>
            <p className="text-xs text-white opacity-80">{adminStrings.pilot}</p>
          </div>

          <ul className="admin-nav-list">
            {NAV_ITEMS.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  onClick={() => setMenuOpen(false)}
                  className={({ isActive }) =>
                    `admin-nav-link${isActive ? ' admin-nav-link--active' : ''}`
                  }
                >
                  {({ isActive }) => (
                    <span aria-current={isActive ? 'page' : undefined}>{item.label}</span>
                  )}
                </NavLink>
              </li>
            ))}
          </ul>

          <div className="admin-nav-footer">
            <div className="admin-evidence">
              <p className="text-sm font-bold text-white">{adminStrings.evidenceTitle}</p>
              <p className="mt-2 text-xs leading-relaxed text-white opacity-80">
                {adminStrings.evidenceBody}
              </p>
            </div>
            <Link
              to="/"
              target="_blank"
              rel="noopener noreferrer"
              className="admin-public-link"
            >
              {adminStrings.viewPublicInterface}
            </Link>
          </div>
        </nav>
      </aside>

      <div className="admin-main-column">
        <header className="admin-topbar">
          <div className="admin-topbar-side">
            <button
              ref={menuButtonRef}
              type="button"
              className="admin-menu-button control-outline"
              aria-expanded={menuOpen}
              aria-controls="admin-nav"
              onClick={() => setMenuOpen((open) => !open)}
            >
              {adminStrings.menu}
            </button>
            <p className="admin-topbar-title">{adminStrings.contentAdministration}</p>
          </div>
          <div className="admin-topbar-side">
            <span className="hidden text-sm sm:inline">
              {user?.full_name} · {adminStrings.administrator}
            </span>
            <button
              type="button"
              className="control-outline px-4 text-sm font-semibold"
              onClick={() => void handleLogout()}
            >
              {adminStrings.logOut}
            </button>
          </div>
        </header>

        <main id="admin-main" tabIndex={-1} className="admin-main">
          <div className="admin-page">
            <div className="mb-6 flex flex-col gap-2 sm:hidden">
              <span className="text-xs text-slate-500">{user?.full_name}</span>
            </div>
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
