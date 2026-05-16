/**
 * XaiExplanation — renders the §4.5 XAI explanation object as a plain-language
 * sentence per recType (HLD §7.7, §4.5).
 *
 * Sentence templates (exact, from HLD §7.7):
 *   USER_BASED      → "Recommended because {neighbourCount} users with taste similar
 *                      to yours rated this {threshold}+."
 *   ITEM_BASED      → "Because you liked *{sourceMovie.title}* — strong tag overlap."
 *   GLOBAL_TOP_RATED→ "One of the globally top-rated movies (not yet personalised
 *                      — rate more to tune your picks)."
 *
 * All nullable fields are handled gracefully:
 *   - USER_BASED with null neighbourCount → omits the count clause
 *   - USER_BASED with null supportingRatingThreshold → omits the threshold clause
 *   - ITEM_BASED with null sourceMovie → falls back to generic phrasing
 *   - GLOBAL_TOP_RATED → template has no nullable dependencies; renders as-is
 *
 * Presentational: receives the explanation object as a prop; no data fetching.
 */

// ─── Types (mirror §4.5 serializer) ──────────────────────────────────────────

export type RecType = 'USER_BASED' | 'ITEM_BASED' | 'GLOBAL_TOP_RATED';

export type SimilaritySignal =
  | 'JACCARD'
  | 'COSINE'
  | 'TAG_GENOME_OVERLAP'
  | 'AGGREGATE_RATING'
  | 'SHARED_RATER';

export interface SourceMovie {
  movieId: number;
  title: string;
}

export interface XaiExplanationData {
  recType: RecType;
  neighbourCount: number | null;
  sourceMovie: SourceMovie | null;
  similaritySignal: SimilaritySignal;
  similarityScore: number | null;
  supportingRatingThreshold: number | null;
}

// ─── Props ────────────────────────────────────────────────────────────────────

interface XaiExplanationProps {
  explanation: XaiExplanationData;
}

// ─── Sentence builders ────────────────────────────────────────────────────────

const buildSentence = (explanation: XaiExplanationData): string => {
  const { recType, neighbourCount, sourceMovie, supportingRatingThreshold } = explanation;

  switch (recType) {
    case 'USER_BASED': {
      if (neighbourCount !== null && supportingRatingThreshold !== null) {
        return `Recommended because ${neighbourCount} users with taste similar to yours rated this ${supportingRatingThreshold}+.`;
      }
      if (neighbourCount !== null) {
        return `Recommended because ${neighbourCount} users with taste similar to yours liked this.`;
      }
      if (supportingRatingThreshold !== null) {
        return `Recommended because users with taste similar to yours rated this ${supportingRatingThreshold}+.`;
      }
      return 'Recommended based on users with taste similar to yours.';
    }

    case 'ITEM_BASED': {
      if (sourceMovie !== null) {
        return `Because you liked "${sourceMovie.title}" — strong tag overlap.`;
      }
      return 'Because of movies you have liked — strong tag overlap.';
    }

    case 'GLOBAL_TOP_RATED': {
      return 'One of the globally top-rated movies (not yet personalised — rate more to tune your picks).';
    }

    default: {
      return 'Recommended for you.';
    }
  }
};

// ─── Component ────────────────────────────────────────────────────────────────

const XaiExplanation = ({ explanation }: XaiExplanationProps) => {
  const sentence = buildSentence(explanation);

  return (
    <div
      className="mt-3 rounded-md border border-indigo-500/20 bg-slate-800/60 px-3 py-2"
      aria-label="Recommendation reason"
    >
      <p className="text-xs text-slate-400 leading-relaxed">
        <span className="inline-block text-indigo-400 font-medium mr-1">Why?</span>
        {sentence}
      </p>
    </div>
  );
};

export default XaiExplanation;
