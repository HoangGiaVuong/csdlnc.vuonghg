/**
 * MovieDetailView — presentational layout for movie detail (HLD §7.7).
 * Renders: title/year header → genre chips → top genome tags → aggregate rating → RatingControl.
 * All state and CRUD callbacks are owned by MovieDetailPage (container).
 */

import { cn } from '../../lib/utils';
import GenomeTagList, { type GenomeTag } from './GenomeTagList';
import RatingControl from './RatingControl';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface MovieDetail {
  movieId: number;
  title: string;
  year: number | null;
  genres: string[];
  avgRating: number | null;
  ratingCount: number;
  topGenomeTags: GenomeTag[];
  userRating: number | null;
}

interface MovieDetailViewProps {
  movie: MovieDetail;
  userRating: number | null;
  isSaving: boolean;
  onRate: (rating: number) => void;
  onRemove: () => void;
}

// ─── Component ────────────────────────────────────────────────────────────────

const MovieDetailView = ({
  movie,
  userRating,
  isSaving,
  onRate,
  onRemove,
}: MovieDetailViewProps) => {
  const displayYear = movie.year !== null ? String(movie.year) : null;
  const displayAvgRating = movie.avgRating !== null ? movie.avgRating.toFixed(1) : '—';

  return (
    <article className="flex flex-col gap-6">
      {/* Title / Year header */}
      <header>
        <h1 className="text-2xl font-semibold text-slate-100 leading-tight">
          {movie.title}
          {displayYear && (
            <span className="ml-2 text-xl font-normal text-slate-400">({displayYear})</span>
          )}
        </h1>
      </header>

      {/* Genre chips */}
      {movie.genres.length > 0 && (
        <section aria-label="Genres">
          <div className="flex flex-wrap gap-2">
            {movie.genres.map((genre) => (
              <span
                key={genre}
                className="inline-block rounded-full border border-indigo-500/40 bg-indigo-500/10 px-3 py-1 text-xs font-medium text-indigo-300"
              >
                {genre}
              </span>
            ))}
          </div>
        </section>
      )}

      {/* Top genome tags */}
      <GenomeTagList tags={movie.topGenomeTags} />

      {/* Aggregate rating */}
      <section
        aria-label="Aggregate rating"
        className="flex items-center gap-3 rounded-lg border border-slate-700 bg-slate-900 px-4 py-3"
      >
        <div className="flex items-center gap-1.5">
          <span className="text-amber-400 text-xl">★</span>
          <span className="text-xl font-semibold text-slate-100">{displayAvgRating}</span>
          <span className="text-sm text-slate-400">/ 5</span>
        </div>
        <span className="text-sm text-slate-500">
          {movie.ratingCount.toLocaleString()} {movie.ratingCount === 1 ? 'rating' : 'ratings'}
        </span>
      </section>

      {/* Rating control */}
      <div className={cn('rounded-lg border border-slate-700 bg-slate-900 px-4 py-4')}>
        <RatingControl
          currentRating={userRating}
          isSaving={isSaving}
          onRate={onRate}
          onRemove={onRemove}
        />
      </div>
    </article>
  );
};

export default MovieDetailView;
