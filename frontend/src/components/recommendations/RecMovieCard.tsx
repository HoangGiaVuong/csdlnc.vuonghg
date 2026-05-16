/**
 * RecMovieCard — single recommended movie card (HLD §7.4, §7.7).
 *
 * Presentational: receives movieId, title, year, and explanation.
 * Links to /movies/:movieId (same as MovieCard).
 * Renders XaiExplanation below the movie info block.
 */

import { Link } from 'react-router-dom';
import XaiExplanation from './XaiExplanation';
import type { XaiExplanationData } from './XaiExplanation';

// ─── Props ────────────────────────────────────────────────────────────────────

interface RecMovieCardProps {
  movieId: number;
  title: string;
  year: number | null;
  explanation: XaiExplanationData;
}

// ─── Component ────────────────────────────────────────────────────────────────

const RecMovieCard = ({ movieId, title, year, explanation }: RecMovieCardProps) => {
  const displayYear = year !== null ? String(year) : 'N/A';

  return (
    <article className="flex flex-col rounded-lg border border-slate-700 bg-slate-900 p-4 shadow-md">
      <Link
        to={`/movies/${movieId}`}
        className="group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950 rounded"
        aria-label={`View details for ${title}`}
      >
        <h2 className="text-sm font-semibold text-slate-100 group-hover:text-indigo-300 line-clamp-2 leading-snug transition-colors">
          {title}
        </h2>
        <p className="text-xs text-slate-400 mt-0.5">{displayYear}</p>
      </Link>

      <XaiExplanation explanation={explanation} />
    </article>
  );
};

export default RecMovieCard;
