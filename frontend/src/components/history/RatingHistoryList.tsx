/**
 * RatingHistoryList — presentational list of RatingRow items (HLD §7.4, §7.7).
 * Receives data and callbacks from RatingHistoryPage (container).
 * Handles loading skeleton, error banner with retry, and empty state.
 */

import { Link } from 'react-router-dom';
import { cn } from '../../lib/utils';
import RatingRow from './RatingRow';
import type { RatingHistoryItem } from './RatingRow';

// ─── Skeleton ─────────────────────────────────────────────────────────────────

const ListSkeleton = () => (
  <ul className="flex flex-col gap-3" aria-busy="true" aria-label="Loading ratings">
    {Array.from({ length: 5 }).map((_, i) => (
      <li
        key={i}
        className="animate-pulse flex flex-col gap-3 rounded-lg border border-slate-700 bg-slate-900 p-4 sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="flex flex-col gap-1.5">
          <div className="h-4 w-48 rounded bg-slate-800" />
          <div className="h-3 w-12 rounded bg-slate-800" />
        </div>
        <div className="h-6 w-32 rounded bg-slate-800" />
      </li>
    ))}
  </ul>
);

// ─── Props ────────────────────────────────────────────────────────────────────

interface RatingHistoryListProps {
  items: RatingHistoryItem[];
  isLoading: boolean;
  error: string | null;
  savingMovieId: number | null;
  onRetry: () => void;
  onEdit: (movieId: number, newRating: number) => void;
  onRemove: (movieId: number) => void;
}

// ─── Component ────────────────────────────────────────────────────────────────

const RatingHistoryList = ({
  items,
  isLoading,
  error,
  savingMovieId,
  onRetry,
  onEdit,
  onRemove,
}: RatingHistoryListProps) => {
  if (isLoading) {
    return <ListSkeleton />;
  }

  if (error) {
    return (
      <div
        role="alert"
        className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-6 py-8 text-center"
      >
        <p className="text-sm text-rose-400 mb-4">{error}</p>
        <button
          onClick={onRetry}
          className={cn(
            'rounded-md bg-rose-600 px-4 py-2 text-sm font-medium text-white',
            'hover:bg-rose-500 transition-colors',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
          )}
        >
          Retry
        </button>
      </div>
    );
  }

  if (items.length === 0) {
    return (
      <div className="rounded-lg border border-slate-700 bg-slate-900 px-6 py-12 text-center">
        <p className="text-lg font-semibold text-slate-100 mb-2">
          You haven't rated anything yet
        </p>
        <p className="text-sm text-slate-400 mb-6">
          Rate movies to build your taste profile and get personalised recommendations.
        </p>
        <Link
          to="/movies"
          className={cn(
            'inline-flex items-center rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white',
            'hover:bg-indigo-500 transition-colors',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
          )}
        >
          Browse Movies
        </Link>
      </div>
    );
  }

  return (
    <ul className="flex flex-col gap-3">
      {items.map((item) => (
        <RatingRow
          key={item.movieId}
          item={item}
          isSaving={savingMovieId === item.movieId}
          onEdit={onEdit}
          onRemove={onRemove}
        />
      ))}
    </ul>
  );
};

export default RatingHistoryList;
