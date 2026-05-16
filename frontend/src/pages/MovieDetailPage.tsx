/**
 * MovieDetailPage — movie detail + rating CRUD (HLD §7.7, §7.4).
 *
 * Container: owns movie, userRating, isSaving state.
 * Fetches GET /api/v1/movies/:movieId on mount.
 * Rating CRUD:
 *   rate   → POST /api/v1/ratings/          body: { movie_id, rating }
 *   change → PUT  /api/v1/ratings/:movieId/ body: { rating }
 *   remove → DELETE /api/v1/ratings/:movieId/ (204 no body)
 *   409 CONFLICT on POST → upgrade to PUT automatically.
 *   Each action shows a toast and updates local state optimistically.
 *
 * States:
 *   loading → detail skeleton
 *   error   → banner + retry
 *   404     → "Movie not found" + back-to-catalogue
 *   success → MovieDetailView
 *
 * Backend contracts consumed (all under VITE_API_BASE_URL):
 *   GET /movies/:movieId/
 *     Success: { data: MovieDetail }    (MovieDetailSerializer)
 *   POST /ratings/
 *     Body: { movie_id: int, rating: float }
 *     201:  { data: { movieId: int, rating: float } }
 *     409 CONFLICT → retry with PUT
 *   PUT /ratings/:movieId/
 *     Body: { rating: float }
 *     200:  { data: { movieId: int, rating: float } }
 *   DELETE /ratings/:movieId/
 *     204: no body
 */

import axios from 'axios';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ApiRequestError, apiClient } from '../api/client';
import { useToast } from '../components';
import { MovieDetailView } from '../components/detail';
import type { MovieDetail } from '../components/detail';
import { cn } from '../lib/utils';

// ─── Types ────────────────────────────────────────────────────────────────────

interface MovieDetailEnvelope {
  data: MovieDetail;
}

// ─── Skeleton ─────────────────────────────────────────────────────────────────

const DetailSkeleton = () => (
  <div className="animate-pulse flex flex-col gap-6" aria-busy="true" aria-label="Loading movie">
    <div className="h-8 w-2/3 rounded bg-slate-800" />
    <div className="flex gap-2">
      <div className="h-6 w-16 rounded-full bg-slate-800" />
      <div className="h-6 w-20 rounded-full bg-slate-800" />
    </div>
    <div className="flex flex-wrap gap-2">
      {Array.from({ length: 5 }).map((_, i) => (
        <div key={i} className="h-6 w-24 rounded-full bg-slate-800" />
      ))}
    </div>
    <div className="h-12 w-48 rounded-lg bg-slate-800" />
    <div className="h-16 w-full rounded-lg bg-slate-800" />
  </div>
);

// ─── BackLink ─────────────────────────────────────────────────────────────────

const BackLink = () => (
  <Link
    to="/movies"
    className={cn(
      'inline-flex items-center gap-1 text-sm text-slate-400',
      'hover:text-slate-100 transition-colors',
      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded',
    )}
  >
    ← Back to Catalogue
  </Link>
);

// ─── Confirm dialog ───────────────────────────────────────────────────────────

interface ConfirmDialogProps {
  isOpen: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

const ConfirmDialog = ({ isOpen, onConfirm, onCancel }: ConfirmDialogProps) => {
  if (!isOpen) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 px-4"
    >
      <div className="w-full max-w-sm rounded-lg border border-slate-700 bg-slate-900 p-6 shadow-xl">
        <h2
          id="confirm-dialog-title"
          className="text-lg font-semibold text-slate-100 mb-2"
        >
          Remove rating?
        </h2>
        <p className="text-sm text-slate-400 mb-6">
          This will permanently remove your rating for this movie.
        </p>
        <div className="flex justify-end gap-3">
          <button
            onClick={onCancel}
            className={cn(
              'rounded-md border border-slate-600 px-4 py-2 text-sm font-medium text-slate-300',
              'hover:border-slate-500 hover:bg-slate-800 hover:text-slate-100 transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
            )}
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            className={cn(
              'rounded-md bg-rose-600 px-4 py-2 text-sm font-medium text-white',
              'hover:bg-rose-500 active:bg-rose-700 transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
            )}
          >
            Remove
          </button>
        </div>
      </div>
    </div>
  );
};

// ─── MovieDetailPage ──────────────────────────────────────────────────────────

const MovieDetailPage = () => {
  const { movieId } = useParams<'movieId'>();
  const navigate = useNavigate();
  const { showToast } = useToast();

  const [movie, setMovie] = useState<MovieDetail | null>(null);
  const [userRating, setUserRating] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isNotFound, setIsNotFound] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);

  const abortRef = useRef<AbortController | null>(null);

  // ─── Fetch movie detail ────────────────────────────────────────────────────

  const fetchMovie = useCallback(async (): Promise<void> => {
    if (!movieId) return;

    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;

    setIsLoading(true);
    setError(null);
    setIsNotFound(false);

    try {
      const res = await apiClient.get<MovieDetailEnvelope>(`/movies/${movieId}/`, {
        signal: controller.signal,
      });

      const movieData = res.data.data;
      setMovie(movieData);
      setUserRating(movieData.userRating);
    } catch (err) {
      if (axios.isCancel(err)) return;

      if (err instanceof ApiRequestError) {
        if (err.status === 404) {
          setIsNotFound(true);
        } else {
          setError(err.message);
        }
      } else {
        setError('Failed to load movie. Please try again.');
      }
    } finally {
      if (!controller.signal.aborted) {
        setIsLoading(false);
      }
    }
  }, [movieId]);

  useEffect(() => {
    fetchMovie();
    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, [fetchMovie]);

  // ─── Rate handler ─────────────────────────────────────────────────────────

  const handleRate = useCallback(
    async (rating: number): Promise<void> => {
      if (!movieId || isSaving) return;

      const numericMovieId = Number(movieId);
      setIsSaving(true);

      try {
        if (userRating === null) {
          // No existing rating → POST; upgrade to PUT on 409
          try {
            await apiClient.post('/ratings/', { movie_id: numericMovieId, rating });
          } catch (postErr) {
            if (
              postErr instanceof ApiRequestError &&
              postErr.code === 'CONFLICT'
            ) {
              await apiClient.put(`/ratings/${numericMovieId}/`, { rating });
            } else {
              throw postErr;
            }
          }
        } else {
          // Existing rating → PUT
          await apiClient.put(`/ratings/${numericMovieId}/`, { rating });
        }

        const wasNew = userRating === null;
        setUserRating(rating);
        setMovie((prev) => {
          if (!prev) return prev;
          if (wasNew) {
            const newCount = prev.ratingCount + 1;
            const newAvg =
              prev.avgRating !== null
                ? (prev.avgRating * prev.ratingCount + rating) / newCount
                : rating;
            return { ...prev, ratingCount: newCount, avgRating: newAvg, userRating: rating };
          }
          const oldRating = prev.userRating ?? 0;
          const newAvg =
            prev.avgRating !== null && prev.ratingCount > 0
              ? (prev.avgRating * prev.ratingCount - oldRating + rating) / prev.ratingCount
              : rating;
          return { ...prev, avgRating: newAvg, userRating: rating };
        });

        showToast(
          `${wasNew ? 'Rating saved' : 'Rating updated'}: ${rating} / 5`,
          'success',
        );
      } catch (err) {
        if (err instanceof ApiRequestError) {
          showToast(err.message, 'error');
        } else {
          showToast('Failed to save rating. Please try again.', 'error');
        }
      } finally {
        setIsSaving(false);
      }
    },
    [movieId, userRating, isSaving, showToast],
  );

  // ─── Remove handlers ──────────────────────────────────────────────────────

  const handleRemoveRequest = useCallback((): void => {
    setShowConfirm(true);
  }, []);

  const handleRemoveConfirm = useCallback(async (): Promise<void> => {
    if (!movieId || isSaving) return;

    const numericMovieId = Number(movieId);
    setShowConfirm(false);
    setIsSaving(true);

    try {
      await apiClient.delete(`/ratings/${numericMovieId}/`);

      const removedRating = userRating;
      setUserRating(null);
      setMovie((prev) => {
        if (!prev) return prev;
        const newCount = Math.max(0, prev.ratingCount - 1);
        const newAvg =
          newCount === 0 || prev.avgRating === null || removedRating === null
            ? null
            : (prev.avgRating * prev.ratingCount - removedRating) / newCount;
        return { ...prev, ratingCount: newCount, avgRating: newAvg !== null ? Math.max(0, newAvg) : null, userRating: null };
      });

      showToast('Rating removed.', 'success');
    } catch (err) {
      if (err instanceof ApiRequestError) {
        if (err.status === 404) {
          setUserRating(null);
          showToast('Rating removed.', 'success');
        } else {
          showToast('Failed to remove rating. Please try again.', 'error');
        }
      } else {
        showToast('Failed to remove rating. Please try again.', 'error');
      }
    } finally {
      setIsSaving(false);
    }
  }, [movieId, userRating, isSaving, showToast]);

  const handleRemoveCancel = useCallback((): void => {
    setShowConfirm(false);
  }, []);

  // ─── Render ───────────────────────────────────────────────────────────────

  if (isLoading) {
    return (
      <div className="max-w-3xl">
        <BackLink />
        <div className="mt-6">
          <DetailSkeleton />
        </div>
      </div>
    );
  }

  if (isNotFound) {
    return (
      <div className="max-w-3xl">
        <BackLink />
        <div className="mt-6 rounded-lg border border-slate-700 bg-slate-900 px-6 py-12 text-center">
          <p className="text-lg font-semibold text-slate-100 mb-2">Movie not found</p>
          <p className="text-sm text-slate-400 mb-6">
            The movie you are looking for does not exist.
          </p>
          <button
            onClick={() => navigate('/movies')}
            className={cn(
              'rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white',
              'hover:bg-indigo-500 transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
            )}
          >
            Back to Catalogue
          </button>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="max-w-3xl">
        <BackLink />
        <div
          role="alert"
          className="mt-6 rounded-lg border border-rose-500/40 bg-rose-500/10 px-6 py-8 text-center"
        >
          <p className="text-sm text-rose-400 mb-4">{error}</p>
          <button
            onClick={fetchMovie}
            className={cn(
              'rounded-md bg-rose-600 px-4 py-2 text-sm font-medium text-white',
              'hover:bg-rose-500 transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
            )}
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (!movie) return null;

  return (
    <>
      <div className="max-w-3xl">
        <BackLink />
        <div className="mt-6">
          <MovieDetailView
            movie={movie}
            userRating={userRating}
            isSaving={isSaving}
            onRate={handleRate}
            onRemove={handleRemoveRequest}
          />
        </div>
      </div>

      <ConfirmDialog
        isOpen={showConfirm}
        onConfirm={handleRemoveConfirm}
        onCancel={handleRemoveCancel}
      />
    </>
  );
};

export default MovieDetailPage;
