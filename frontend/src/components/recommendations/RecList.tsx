/**
 * RecList — renders the list of recommended movies or the loading/error/empty state
 * (HLD §7.4, §7.7).
 *
 * Presentational: receives recs, isLoading, error, onRetry.
 * Delegates each card to RecMovieCard.
 */

import { cn } from '../../lib/utils';
import RecMovieCard from './RecMovieCard';
import type { RecommendedMovie } from './types';

// ─── Skeleton ─────────────────────────────────────────────────────────────────

const RecCardSkeleton = () => (
  <div className="animate-pulse rounded-lg border border-slate-700 bg-slate-900 p-4 shadow-md flex flex-col gap-3">
    <div className="h-4 w-3/4 rounded bg-slate-700" />
    <div className="h-3 w-1/4 rounded bg-slate-800" />
    <div className="mt-3 h-10 w-full rounded bg-slate-800" />
  </div>
);

// ─── Props ────────────────────────────────────────────────────────────────────

interface RecListProps {
  recs: RecommendedMovie[];
  isLoading: boolean;
  error: string | null;
  onRetry: () => void;
}

// ─── Component ────────────────────────────────────────────────────────────────

const RecList = ({ recs, isLoading, error, onRetry }: RecListProps) => {
  if (isLoading) {
    return (
      <div
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3"
        aria-busy="true"
        aria-label="Loading recommendations"
      >
        {Array.from({ length: 6 }).map((_, i) => (
          <RecCardSkeleton key={i} />
        ))}
      </div>
    );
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
            'hover:bg-rose-500 active:bg-rose-700 transition-colors',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
          )}
        >
          Retry
        </button>
      </div>
    );
  }

  if (recs.length === 0) {
    return (
      <div className="rounded-lg border border-slate-700 bg-slate-900 px-6 py-12 text-center">
        <p className="text-sm text-slate-400">No recommendations available yet.</p>
        <p className="text-xs text-slate-500 mt-1">Rate some movies to get personalised picks.</p>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {recs.map((rec) => (
        <RecMovieCard
          key={rec.movieId}
          movieId={rec.movieId}
          title={rec.title}
          year={rec.year}
          explanation={rec.explanation}
        />
      ))}
    </div>
  );
};

export default RecList;
