/**
 * MovieGrid — responsive grid of MovieCards (HLD §7.4, §7.7).
 * Presentational: receives movies array + loading/error/empty states.
 */

import { cn } from '../../lib/utils';
import MovieCard from './MovieCard';

// ─── Movie shape (matches MovieListItemSerializer output) ─────────────────────

export interface MovieListItem {
  movieId: number;
  title: string;
  year: number | null;
  genres: string[];
  avgRating: number | null;
  ratingCount: number;
}

// ─── Skeleton ─────────────────────────────────────────────────────────────────

const MovieCardSkeleton = () => (
  <div className="animate-pulse rounded-lg border border-slate-700 bg-slate-900 p-4 shadow-md flex flex-col gap-3">
    <div className="h-4 w-3/4 rounded bg-slate-700" />
    <div className="h-3 w-1/4 rounded bg-slate-800" />
    <div className="flex gap-1">
      <div className="h-4 w-12 rounded bg-slate-800" />
      <div className="h-4 w-14 rounded bg-slate-800" />
    </div>
    <div className="h-px w-full bg-slate-700/60 mt-auto" />
    <div className="flex justify-between">
      <div className="h-3 w-8 rounded bg-slate-800" />
      <div className="h-3 w-16 rounded bg-slate-800" />
    </div>
  </div>
);

// ─── Props ────────────────────────────────────────────────────────────────────

interface MovieGridProps {
  movies: MovieListItem[];
  isLoading: boolean;
  error: string | null;
  onRetry: () => void;
  onClearFilters: () => void;
  hasActiveFilters: boolean;
}

// ─── Component ────────────────────────────────────────────────────────────────

const MovieGrid = ({
  movies,
  isLoading,
  error,
  onRetry,
  onClearFilters,
  hasActiveFilters,
}: MovieGridProps) => {
  if (isLoading) {
    return (
      <div
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4"
        aria-busy="true"
        aria-label="Loading movies"
      >
        {Array.from({ length: 8 }).map((_, i) => (
          <MovieCardSkeleton key={i} />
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

  if (movies.length === 0) {
    return (
      <div className="rounded-lg border border-slate-700 bg-slate-900 px-6 py-12 text-center">
        <p className="text-sm text-slate-400 mb-4">No movies match your current filters.</p>
        {hasActiveFilters && (
          <button
            onClick={onClearFilters}
            className={cn(
              'rounded-md border border-slate-600 px-4 py-2 text-sm font-medium text-slate-300',
              'hover:border-slate-500 hover:bg-slate-800 hover:text-slate-100 transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
            )}
          >
            Clear filters
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
      {movies.map((movie) => (
        <MovieCard key={movie.movieId} {...movie} />
      ))}
    </div>
  );
};

export default MovieGrid;
