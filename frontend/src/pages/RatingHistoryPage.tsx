/**
 * RatingHistoryPage — user's paginated rating history with inline edit and remove
 * (HLD §7.7, §7.4, Stage 9).
 *
 * Container: owns rows, meta, savingMovieId, confirmTarget state.
 * Fetches GET /api/v1/ratings/?page&limit on mount and on page change.
 * AbortController + axios.isCancel pattern (matches CataloguePage / MovieDetailPage).
 *
 * CRUD:
 *   Inline edit → PUT /api/v1/ratings/{movieId}/ body: { rating }
 *   Remove      → confirm dialog then DELETE /api/v1/ratings/{movieId}/
 *     After delete: if the current page is now empty and page > 1, go to page - 1.
 *   Each success → toast + re-fetch current page.
 *
 * States:
 *   loading → list skeleton (inside RatingHistoryList)
 *   error   → banner + retry (inside RatingHistoryList)
 *   empty   → "You haven't rated anything yet" + CTA to /movies (inside RatingHistoryList)
 *   success → list + pagination footer
 *
 * Backend contract (real, from backend/api/views/ratings.py + serializers.py):
 *   GET  /api/v1/ratings/?page&limit
 *     200: { data: RatingHistoryItem[], meta: { page, limit, total, totalPages } }
 *   PUT  /api/v1/ratings/{movieId}/
 *     body: { rating: float }
 *     200: { data: { movieId: int, rating: float } }
 *   DELETE /api/v1/ratings/{movieId}/
 *     204: no body
 */

import axios from 'axios';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiRequestError, apiClient } from '../api/client';
import { Pagination } from '../components/catalogue';
import { RatingHistoryList } from '../components/history';
import type { RatingHistoryItem } from '../components/history';
import { useToast } from '../components';
import { cn } from '../lib/utils';

// ─── Types ────────────────────────────────────────────────────────────────────

interface PaginationMeta {
  page: number;
  limit: number;
  total: number;
  totalPages: number;
}

interface RatingHistoryEnvelope {
  data: RatingHistoryItem[];
  meta: PaginationMeta;
}

const PAGE_LIMIT = 20;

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
      aria-labelledby="confirm-remove-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 px-4"
    >
      <div className="w-full max-w-sm rounded-lg border border-slate-700 bg-slate-900 p-6 shadow-xl">
        <h2
          id="confirm-remove-title"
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

// ─── RatingHistoryPage ────────────────────────────────────────────────────────

const RatingHistoryPage = () => {
  const { showToast } = useToast();

  // Pagination + data state
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<RatingHistoryItem[]>([]);
  const [meta, setMeta] = useState<PaginationMeta | null>(null);

  // Async state
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Per-row mutation state
  const [savingMovieId, setSavingMovieId] = useState<number | null>(null);
  const [confirmTarget, setConfirmTarget] = useState<number | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  // ─── Fetch helpers ──────────────────────────────────────────────────────────

  const fetchPage = useCallback(async (targetPage: number): Promise<void> => {
    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;

    setIsLoading(true);
    setError(null);

    try {
      const res = await apiClient.get<RatingHistoryEnvelope>('/ratings/', {
        params: { page: targetPage, limit: PAGE_LIMIT },
        signal: controller.signal,
      });

      setRows(res.data.data);
      setMeta(res.data.meta);
    } catch (err) {
      if (axios.isCancel(err)) return;

      if (err instanceof ApiRequestError) {
        setError(err.message);
      } else {
        setError('Failed to load ratings. Please try again.');
      }
    } finally {
      if (!controller.signal.aborted) {
        setIsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    fetchPage(page);

    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, [page, fetchPage]);

  // ─── Handlers ──────────────────────────────────────────────────────────────

  const handleRetry = useCallback((): void => {
    fetchPage(page);
  }, [page, fetchPage]);

  const handlePageChange = useCallback((newPage: number): void => {
    setPage(newPage);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);

  const handleEdit = useCallback(
    async (movieId: number, newRating: number): Promise<void> => {
      if (savingMovieId !== null) return;

      setSavingMovieId(movieId);

      try {
        await apiClient.put(`/ratings/${movieId}/`, { rating: newRating });

        showToast(`Rating updated: ${newRating} / 5`, 'success');

        // Optimistically update row so the value is immediately visible before re-fetch
        setRows((prev) =>
          prev.map((r) => (r.movieId === movieId ? { ...r, rating: newRating } : r)),
        );

        // Re-fetch to sync server truth
        await fetchPage(page);
      } catch (err) {
        if (err instanceof ApiRequestError) {
          showToast(err.message, 'error');
        } else {
          showToast('Failed to update rating. Please try again.', 'error');
        }
      } finally {
        setSavingMovieId(null);
      }
    },
    [savingMovieId, page, fetchPage, showToast],
  );

  const handleRemoveRequest = useCallback((movieId: number): void => {
    setConfirmTarget(movieId);
  }, []);

  const handleRemoveCancel = useCallback((): void => {
    setConfirmTarget(null);
  }, []);

  const handleRemoveConfirm = useCallback(async (): Promise<void> => {
    if (confirmTarget === null || savingMovieId !== null) return;

    const movieId = confirmTarget;
    setConfirmTarget(null);
    setSavingMovieId(movieId);

    try {
      await apiClient.delete(`/ratings/${movieId}/`);

      showToast('Rating removed.', 'success');

      // If this deletion empties the current page and we're past page 1, go back
      const remainingOnPage = rows.filter((r) => r.movieId !== movieId).length;
      const targetPage = remainingOnPage === 0 && page > 1 ? page - 1 : page;

      if (targetPage !== page) {
        setPage(targetPage);
      } else {
        await fetchPage(page);
      }
    } catch (err) {
      if (err instanceof ApiRequestError) {
        if (err.status === 404) {
          // Already gone — treat as success
          showToast('Rating removed.', 'success');
          await fetchPage(page);
        } else {
          showToast(err.message, 'error');
        }
      } else {
        showToast('Failed to remove rating. Please try again.', 'error');
      }
    } finally {
      setSavingMovieId(null);
    }
  }, [confirmTarget, savingMovieId, rows, page, fetchPage, showToast]);

  // ─── Render ────────────────────────────────────────────────────────────────

  return (
    <>
      <div className="flex flex-col gap-6">
        {/* Page header */}
        <header>
          <h1 className="text-2xl font-semibold text-slate-100">My Ratings</h1>
          <p className="mt-1 text-sm text-slate-400">
            Review and manage your rated movies.
          </p>
        </header>

        {/* List (handles loading / error / empty / success states internally) */}
        <RatingHistoryList
          items={rows}
          isLoading={isLoading}
          error={error}
          savingMovieId={savingMovieId}
          onRetry={handleRetry}
          onEdit={handleEdit}
          onRemove={handleRemoveRequest}
        />

        {/* Pagination footer — only shown when data is ready and there are multiple pages */}
        {!isLoading && !error && meta && (
          <Pagination
            page={meta.page}
            totalPages={meta.totalPages}
            total={meta.total}
            limit={meta.limit}
            onPageChange={handlePageChange}
            disabled={isLoading}
          />
        )}
      </div>

      <ConfirmDialog
        isOpen={confirmTarget !== null}
        onConfirm={handleRemoveConfirm}
        onCancel={handleRemoveCancel}
      />
    </>
  );
};

export default RatingHistoryPage;
