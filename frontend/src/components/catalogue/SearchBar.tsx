/**
 * SearchBar — controlled text input for title search (HLD §7.7 CataloguePage).
 * Presentational: receives value + onChange from the parent page.
 */

import { cn } from '../../lib/utils';

interface SearchBarProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  disabled?: boolean;
}

const SearchBar = ({ value, onChange, onSubmit, disabled = false }: SearchBarProps) => {
  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>): void => {
    if (e.key === 'Enter') {
      onSubmit();
    }
  };

  return (
    <div className="relative flex-1 min-w-0">
      <label htmlFor="catalogue-search" className="sr-only">
        Search movies by title
      </label>
      <input
        id="catalogue-search"
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={handleKeyDown}
        disabled={disabled}
        placeholder="Search movies…"
        className={cn(
          'w-full rounded-md border bg-slate-800 px-3 py-2 text-sm text-slate-100',
          'placeholder:text-slate-500 border-slate-700',
          'hover:border-slate-600',
          'focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
          'disabled:cursor-not-allowed disabled:opacity-50',
        )}
        aria-label="Search movies by title"
      />
    </div>
  );
};

export default SearchBar;
