/**
 * RatingRow — presentational row for a single user rating (HLD §7.4, §7.7).
 *
 * Shows: movie title (link to /movies/:movieId), year, current rating display,
 * Edit and Remove action buttons.
 *
 * In view mode: displays the rating stars + value, shows Edit / Remove buttons.
 * In edit mode: renders RatingControl for half-step editing, Save / Cancel buttons.
 *
 * All CRUD is delegated up via callbacks; no API calls here.
 */

import { useState } from 'react';
import { Link } from 'react-router-dom';
import { RatingControl } from '../detail';
import { cn } from '../../lib/utils';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface RatingHistoryItem {
  movieId: number;
  title: string;
  year: number | null;
  rating: number;
  timestamp: number;
}

export interface RatingRowProps {
  item: RatingHistoryItem;
  isSaving: boolean;
  onEdit: (movieId: number, newRating: number) => void;
  onRemove: (movieId: number) => void;
}

// ─── Component ────────────────────────────────────────────────────────────────

const RatingRow = ({ item, isSaving, onEdit, onRemove }: RatingRowProps) => {
  const [isEditing, setIsEditing] = useState(false);
  const [pendingRating, setPendingRating] = useState<number>(item.rating);

  const handleEditClick = (): void => {
    setPendingRating(item.rating);
    setIsEditing(true);
  };

  const handleCancelEdit = (): void => {
    setIsEditing(false);
    setPendingRating(item.rating);
  };

  const handleRateChange = (rating: number): void => {
    setPendingRating(rating);
  };

  const handleSave = (): void => {
    onEdit(item.movieId, pendingRating);
    setIsEditing(false);
  };

  const handleRemove = (): void => {
    onRemove(item.movieId);
  };

  return (
    <li className="flex flex-col gap-3 rounded-lg border border-slate-700 bg-slate-900 p-4 sm:flex-row sm:items-start sm:justify-between">
      {/* Movie info */}
      <div className="flex flex-col gap-0.5 min-w-0">
        <Link
          to={`/movies/${item.movieId}`}
          className={cn(
            'text-sm font-medium text-slate-100 hover:text-indigo-400 transition-colors truncate',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded',
          )}
        >
          {item.title}
        </Link>
        {item.year !== null && (
          <span className="text-xs text-slate-400">{item.year}</span>
        )}
      </div>

      {/* Rating + actions */}
      <div className="flex flex-col gap-3 sm:items-end shrink-0">
        {isEditing ? (
          <>
            <RatingControl
              currentRating={pendingRating}
              isSaving={isSaving}
              onRate={handleRateChange}
              onRemove={handleCancelEdit}
            />
            <div className="flex items-center gap-2">
              <button
                onClick={handleSave}
                disabled={isSaving}
                className={cn(
                  'rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white',
                  'hover:bg-indigo-500 active:bg-indigo-700 transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
                  'disabled:cursor-not-allowed disabled:opacity-50',
                )}
              >
                {isSaving ? 'Saving…' : 'Save'}
              </button>
              <button
                onClick={handleCancelEdit}
                disabled={isSaving}
                className={cn(
                  'rounded-md border border-slate-600 px-3 py-1.5 text-xs font-medium text-slate-300',
                  'hover:border-slate-500 hover:bg-slate-800 hover:text-slate-100 transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
                  'disabled:cursor-not-allowed disabled:opacity-50',
                )}
              >
                Cancel
              </button>
            </div>
          </>
        ) : (
          <div className="flex items-center gap-3">
            <span className="text-sm font-medium text-amber-400">
              ★ {item.rating.toFixed(1)} / 5
            </span>
            <button
              onClick={handleEditClick}
              className={cn(
                'rounded-md border border-slate-600 px-3 py-1.5 text-xs font-medium text-slate-300',
                'hover:border-indigo-500/60 hover:bg-indigo-500/10 hover:text-indigo-300 transition-colors',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
              )}
            >
              Edit
            </button>
            <button
              onClick={handleRemove}
              className={cn(
                'rounded-md border border-rose-500/40 px-3 py-1.5 text-xs font-medium text-rose-400',
                'hover:border-rose-500/70 hover:bg-rose-500/10 transition-colors',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
              )}
            >
              Remove
            </button>
          </div>
        )}
      </div>
    </li>
  );
};

export default RatingRow;
