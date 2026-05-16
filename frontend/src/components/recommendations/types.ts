/**
 * Shared types for the recommendations feature.
 * Mirror RecommendedMovieSerializer + ExplanationSerializer (backend/api/serializers.py).
 */

import type { XaiExplanationData } from './XaiExplanation';

export interface RecommendedMovie {
  movieId: number;
  title: string;
  year: number | null;
  explanation: XaiExplanationData;
}
