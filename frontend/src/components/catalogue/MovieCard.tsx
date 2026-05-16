/**
 * MovieCard — single movie tile in the catalogue grid (HLD §7.4, §7.7).
 * Presentational: receives movie data, links to /movies/:movieId.
 */

import { Link } from 'react-router-dom';

interface MovieCardProps {
  movieId: number;
  title: string;
  year: number | null;
  genres: string[];
  avgRating: number | null;
  ratingCount: number;
}

const MovieCard = ({ movieId, title, year, genres, avgRating, ratingCount }: MovieCardProps) => {
  const displayYear = year !== null ? String(year) : 'N/A';
  const displayRating = avgRating !== null ? avgRating.toFixed(1) : '—';

  return (
    <Link
      to={`/movies/${movieId}`}
      className="group flex flex-col rounded-lg border border-slate-700 bg-slate-900 p-4 shadow-md transition-colors hover:border-indigo-500/60 hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950"
      aria-label={`View details for ${title}`}
    >
      <div className="flex-1">
        <h2 className="text-sm font-semibold text-slate-100 group-hover:text-indigo-300 line-clamp-2 leading-snug mb-1">
          {title}
        </h2>
        <p className="text-xs text-slate-400 mb-2">{displayYear}</p>

        {genres.length > 0 && (
          <div className="flex flex-wrap gap-1 mb-3">
            {genres.slice(0, 3).map((genre) => (
              <span
                key={genre}
                className="inline-block rounded px-1.5 py-0.5 text-xs bg-slate-800 border border-slate-700 text-slate-400"
              >
                {genre}
              </span>
            ))}
            {genres.length > 3 && (
              <span className="inline-block rounded px-1.5 py-0.5 text-xs bg-slate-800 border border-slate-700 text-slate-500">
                +{genres.length - 3}
              </span>
            )}
          </div>
        )}
      </div>

      <div className="flex items-center justify-between border-t border-slate-700/60 pt-2 mt-auto">
        <div className="flex items-center gap-1">
          <span className="text-amber-400 text-xs">★</span>
          <span className="text-sm font-medium text-slate-100">{displayRating}</span>
        </div>
        <span className="text-xs text-slate-500">
          {ratingCount.toLocaleString()} {ratingCount === 1 ? 'rating' : 'ratings'}
        </span>
      </div>
    </Link>
  );
};

export default MovieCard;
