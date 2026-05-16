/**
 * App — root component (HLD §7.2, §7.4).
 *
 * Provider tree: AuthProvider → ToastProvider → Routes
 * Route table (exhaustive per HLD §7.2):
 *   /login           → LoginPage          (public)
 *   /register        → RegisterPage       (public)
 *   /                → redirect /movies   (protected, implicit via ProtectedRoute)
 *   /movies          → CataloguePage      (protected, inside AppLayout)
 *   /movies/:movieId → MovieDetailPage    (protected, inside AppLayout)
 *   /ratings         → RatingHistoryPage  (protected, inside AppLayout)
 *   /recommendations → RecommendationsPage(protected, inside AppLayout)
 *   *                → NotFound           (public fallback)
 */

import { Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './contexts/auth';
import { AppLayout, ProtectedRoute, ToastProvider } from './components';
import {
  CataloguePage,
  LoginPage,
  MovieDetailPage,
  NotFound,
  RatingHistoryPage,
  RecommendationsPage,
  RegisterPage,
} from './pages';

const App = () => {
  return (
    <AuthProvider>
      <ToastProvider>
        <Routes>
          {/* Public routes */}
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />

          {/* Protected routes — guarded by ProtectedRoute, rendered inside AppLayout */}
          <Route element={<ProtectedRoute />}>
            <Route element={<AppLayout />}>
              {/* Default landing: / → /movies */}
              <Route index element={<Navigate to="/movies" replace />} />
              <Route path="/movies" element={<CataloguePage />} />
              <Route path="/movies/:movieId" element={<MovieDetailPage />} />
              <Route path="/ratings" element={<RatingHistoryPage />} />
              <Route path="/recommendations" element={<RecommendationsPage />} />
            </Route>
          </Route>

          {/* 404 fallback */}
          <Route path="*" element={<NotFound />} />
        </Routes>
      </ToastProvider>
    </AuthProvider>
  );
};

export default App;
