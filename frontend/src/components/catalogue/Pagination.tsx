/**
 * Pagination — page navigation footer for the catalogue (HLD §7.7, §4.2).
 * Presentational: receives page/totalPages and onChange from parent.
 */

import { cn } from '../../lib/utils';

interface PaginationProps {
  page: number;
  totalPages: number;
  total: number;
  limit: number;
  onPageChange: (page: number) => void;
  disabled?: boolean;
}

const Pagination = ({
  page,
  totalPages,
  total,
  limit,
  onPageChange,
  disabled = false,
}: PaginationProps) => {
  if (totalPages <= 1) return null;

  const start = (page - 1) * limit + 1;
  const end = Math.min(page * limit, total);

  const handlePrev = (): void => {
    if (page > 1) onPageChange(page - 1);
  };

  const handleNext = (): void => {
    if (page < totalPages) onPageChange(page + 1);
  };

  const buttonBase = cn(
    'rounded-md px-3 py-1.5 text-sm font-medium transition-colors',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
  );

  return (
    <nav
      aria-label="Pagination"
      className="flex flex-col items-center gap-3 sm:flex-row sm:justify-between"
    >
      <p className="text-xs text-slate-400">
        Showing {start}–{end} of {total.toLocaleString()} movies
      </p>

      <div className="flex items-center gap-2">
        <button
          onClick={handlePrev}
          disabled={page <= 1 || disabled}
          aria-label="Previous page"
          className={cn(
            buttonBase,
            'border border-slate-600 text-slate-300',
            'hover:border-slate-500 hover:bg-slate-800 hover:text-slate-100',
            'disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:border-slate-600',
          )}
        >
          ← Prev
        </button>

        <span className="text-xs text-slate-400 px-1">
          {page} / {totalPages}
        </span>

        <button
          onClick={handleNext}
          disabled={page >= totalPages || disabled}
          aria-label="Next page"
          className={cn(
            buttonBase,
            'border border-slate-600 text-slate-300',
            'hover:border-slate-500 hover:bg-slate-800 hover:text-slate-100',
            'disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:border-slate-600',
          )}
        >
          Next →
        </button>
      </div>
    </nav>
  );
};

export default Pagination;
