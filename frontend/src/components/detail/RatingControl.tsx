/**
 * RatingControl — half-star rating selector (HLD §7.4, §7.7, §6.2).
 * Half-step 0.5–5.0, enforced client-side.
 * Reflects the user's current rating; calls onRate / onRemove from parent.
 * Presentational: all CRUD is delegated to the parent via callbacks.
 *
 * Layout: 5 stars, each split into left (0.5) and right (1.0) clickable halves.
 * Hovering previews the potential rating; clicking commits it.
 * Remove button shown when a rating exists; confirm dialog is owned by the parent.
 */

import { useState } from 'react';
import { cn } from '../../lib/utils';

// 10 segments: 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0
const HALF_STEPS = Array.from({ length: 10 }, (_, i) => (i + 1) * 0.5);

interface RatingControlProps {
  currentRating: number | null;
  isSaving: boolean;
  onRate: (rating: number) => void;
  onRemove: () => void;
}

const RatingControl = ({ currentRating, isSaving, onRate, onRemove }: RatingControlProps) => {
  const [hoveredRating, setHoveredRating] = useState<number | null>(null);

  const displayRating = hoveredRating ?? currentRating;

  const handleClick = (rating: number): void => {
    if (!isSaving) onRate(rating);
  };

  return (
    <section aria-label="Your rating">
      <h3 className="text-xs font-medium text-slate-500 uppercase tracking-wider mb-3">
        Your Rating
      </h3>

      <div
        className="flex items-center gap-4 flex-wrap"
        onMouseLeave={() => setHoveredRating(null)}
      >
        {/* 5 stars, each star split into two half-buttons */}
        <div
          className="flex items-center"
          role="group"
          aria-label={`Rate this movie. Current rating: ${currentRating !== null ? `${currentRating} out of 5` : 'none'}`}
        >
          {[1, 2, 3, 4, 5].map((starNum) => {
            const leftStep = HALF_STEPS[(starNum - 1) * 2]!;
            const rightStep = HALF_STEPS[(starNum - 1) * 2 + 1]!;

            const leftFilled = displayRating !== null && displayRating >= leftStep;
            const rightFilled = displayRating !== null && displayRating >= rightStep;

            return (
              <div key={starNum} className="relative inline-flex" style={{ width: 28, height: 28 }}>
                {/* Left half: 0.5 step */}
                <button
                  onClick={() => handleClick(leftStep)}
                  onMouseEnter={() => setHoveredRating(leftStep)}
                  disabled={isSaving}
                  aria-label={`${leftStep} stars`}
                  className={cn(
                    'absolute inset-y-0 left-0 w-1/2 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-indigo-500',
                    'disabled:cursor-not-allowed z-10',
                  )}
                />
                {/* Right half: full step */}
                <button
                  onClick={() => handleClick(rightStep)}
                  onMouseEnter={() => setHoveredRating(rightStep)}
                  disabled={isSaving}
                  aria-label={`${rightStep} stars`}
                  className={cn(
                    'absolute inset-y-0 right-0 w-1/2 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-indigo-500',
                    'disabled:cursor-not-allowed z-10',
                  )}
                />
                {/* Star SVG — rendered as two halves via linearGradient */}
                <StarIcon leftFilled={leftFilled} rightFilled={rightFilled} starNum={starNum} />
              </div>
            );
          })}
        </div>

        {/* Rating label */}
        <span className="text-sm text-slate-300 min-w-[4rem]">
          {displayRating !== null ? `${displayRating} / 5` : 'Not rated'}
        </span>

        {/* Remove button */}
        {currentRating !== null && (
          <button
            onClick={onRemove}
            disabled={isSaving}
            className={cn(
              'rounded-md border border-rose-500/40 px-3 py-1 text-xs font-medium text-rose-400',
              'hover:border-rose-500/70 hover:bg-rose-500/10 transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
              'disabled:cursor-not-allowed disabled:opacity-50',
            )}
          >
            Remove rating
          </button>
        )}

        {isSaving && (
          <span className="text-xs text-slate-500 animate-pulse">Saving…</span>
        )}
      </div>
    </section>
  );
};

// ─── StarIcon — renders a single star with left/right halves independently ────

interface StarIconProps {
  leftFilled: boolean;
  rightFilled: boolean;
  starNum: number;
}

const StarIcon = ({ leftFilled, rightFilled, starNum }: StarIconProps) => {
  const gradId = `star-grad-${starNum}`;

  return (
    <svg
      width="28"
      height="28"
      viewBox="0 0 24 24"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      className="pointer-events-none"
    >
      <defs>
        <linearGradient id={gradId} x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="50%" stopColor={leftFilled ? '#fbbf24' : '#334155'} />
          <stop offset="50%" stopColor={rightFilled ? '#fbbf24' : '#334155'} />
        </linearGradient>
      </defs>
      <path
        d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"
        fill={`url(#${gradId})`}
        stroke={leftFilled || rightFilled ? '#fbbf24' : '#475569'}
        strokeWidth="0.5"
        strokeLinejoin="round"
      />
    </svg>
  );
};

export default RatingControl;
