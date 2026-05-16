/**
 * GenreFilter — controlled select for genre filtering (HLD §7.7 CataloguePage).
 * Presentational: receives genres list, current selection, and onChange from parent.
 */

import { cn } from '../../lib/utils';

interface GenreFilterProps {
  genres: string[];
  selected: string;
  onChange: (genre: string) => void;
  disabled?: boolean;
}

const GenreFilter = ({ genres, selected, onChange, disabled = false }: GenreFilterProps) => {
  return (
    <div className="min-w-[160px]">
      <label htmlFor="catalogue-genre" className="sr-only">
        Filter by genre
      </label>
      <select
        id="catalogue-genre"
        value={selected}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        className={cn(
          'w-full rounded-md border bg-slate-800 px-3 py-2 text-sm text-slate-100',
          'border-slate-700 hover:border-slate-600',
          'focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
          'disabled:cursor-not-allowed disabled:opacity-50',
          'cursor-pointer',
        )}
        aria-label="Filter by genre"
      >
        <option value="">All genres</option>
        {genres.map((genre) => (
          <option key={genre} value={genre}>
            {genre}
          </option>
        ))}
      </select>
    </div>
  );
};

export default GenreFilter;
