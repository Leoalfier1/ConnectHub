import { lazy, Suspense, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AdminAuthProvider } from './admin/AdminAuthProvider';
import AdminGuard from './admin/AdminGuard';
import AdminLayout from './admin/AdminLayout';
import Layout from './components/Layout';
import { PreferencesProvider, usePreferences } from './context/PreferencesContext';
import { I18nProvider } from './i18n/I18nProvider';
import AnswerPage from './pages/AnswerPage';
import CheckingPage from './pages/CheckingPage';
import ConversationPage from './pages/ConversationPage';
import HomePage from './pages/HomePage';
import NotFoundPage from './pages/NotFoundPage';
import OfflinePage from './pages/OfflinePage';
import UnsupportedPage from './pages/UnsupportedPage';

const AdminDashboardPage = lazy(() => import('./admin/pages/DashboardPage'));
const AdminDocumentsPage = lazy(() => import('./admin/pages/DocumentsPage'));
const AdminLoginPage = lazy(() => import('./admin/pages/AdminLoginPage'));
const AdminNotFoundPage = lazy(() => import('./admin/pages/AdminNotFoundPage'));
const KnowledgeBasePage = lazy(() => import('./admin/pages/KnowledgeBasePage'));
const ReviewDetailPage = lazy(() => import('./admin/pages/ReviewDetailPage'));
const ReviewQueuePage = lazy(() => import('./admin/pages/ReviewQueuePage'));
const UploadWizardPage = lazy(() => import('./admin/pages/UploadWizardPage'));

const DevChatPreview = import.meta.env.DEV
  ? lazy(() => import('./pages/DevChatPreviewPage'))
  : null;
const DevCheckingPreview = import.meta.env.DEV
  ? lazy(() => import('./pages/DevCheckingPreview'))
  : null;
const DevDialogPreview = import.meta.env.DEV
  ? lazy(() => import('./pages/DevDialogPreview'))
  : null;
const DevIndexingPreview = import.meta.env.DEV
  ? lazy(() => import('./pages/DevIndexingPreview'))
  : null;

function I18nProviders({ children }: { children: ReactNode }) {
  const { language } = usePreferences();
  return <I18nProvider language={language}>{children}</I18nProvider>;
}

function AdminSuspense({ children }: { children: ReactNode }) {
  return <Suspense fallback={null}>{children}</Suspense>;
}

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AdminAuthProvider>
        <PreferencesProvider>
          <I18nProviders>
            <Routes>
              <Route element={<Layout />}>
                <Route path="/" element={<HomePage />} />
                <Route path="/checking/:jobId" element={<CheckingPage />} />
                <Route path="/answer" element={<Navigate to="/" replace />} />
                <Route path="/answer/:jobId" element={<AnswerPage />} />
                <Route path="/chat/:threadId" element={<ConversationPage />} />
                <Route path="/offline" element={<OfflinePage />} />
                <Route path="/unsupported" element={<UnsupportedPage />} />
                {DevChatPreview && (
                  <Route
                    path="/dev/chat-preview"
                    element={
                      <Suspense fallback={null}>
                        <DevChatPreview />
                      </Suspense>
                    }
                  />
                )}
                {DevCheckingPreview && (
                  <Route
                    path="/dev/checking-preview"
                    element={
                      <Suspense fallback={null}>
                        <DevCheckingPreview />
                      </Suspense>
                    }
                  />
                )}
                {DevDialogPreview && (
                  <Route
                    path="/dev/dialog-preview"
                    element={
                      <Suspense fallback={null}>
                        <DevDialogPreview />
                      </Suspense>
                    }
                  />
                )}
                {DevIndexingPreview && (
                  <Route
                    path="/dev/indexing-preview"
                    element={
                      <Suspense fallback={null}>
                        <DevIndexingPreview />
                      </Suspense>
                    }
                  />
                )}
                <Route path="*" element={<NotFoundPage />} />
              </Route>

              <Route
                path="/admin/login"
                element={
                  <AdminSuspense>
                    <AdminLoginPage />
                  </AdminSuspense>
                }
              />
              <Route element={<AdminGuard><AdminLayout /></AdminGuard>}>
                <Route
                  path="/admin"
                  element={
                    <AdminSuspense>
                      <AdminDashboardPage />
                    </AdminSuspense>
                  }
                />
                <Route
                  path="/admin/documents"
                  element={
                    <AdminSuspense>
                      <AdminDocumentsPage />
                    </AdminSuspense>
                  }
                />
                <Route
                  path="/admin/upload"
                  element={
                    <AdminSuspense>
                      <UploadWizardPage />
                    </AdminSuspense>
                  }
                />
                <Route
                  path="/admin/upload/:draftId"
                  element={
                    <AdminSuspense>
                      <UploadWizardPage />
                    </AdminSuspense>
                  }
                />
                <Route
                  path="/admin/upload/:draftId/:step"
                  element={
                    <AdminSuspense>
                      <UploadWizardPage />
                    </AdminSuspense>
                  }
                />
                <Route
                  path="/admin/review"
                  element={
                    <AdminSuspense>
                      <ReviewQueuePage />
                    </AdminSuspense>
                  }
                />
                <Route
                  path="/admin/review/:documentId"
                  element={
                    <AdminSuspense>
                      <ReviewDetailPage />
                    </AdminSuspense>
                  }
                />
                <Route
                  path="/admin/knowledge-base"
                  element={
                    <AdminSuspense>
                      <KnowledgeBasePage />
                    </AdminSuspense>
                  }
                />
                <Route
                  path="/admin/*"
                  element={
                    <AdminSuspense>
                      <AdminNotFoundPage />
                    </AdminSuspense>
                  }
                />
              </Route>
            </Routes>
          </I18nProviders>
        </PreferencesProvider>
      </AdminAuthProvider>
    </BrowserRouter>
  );
}
