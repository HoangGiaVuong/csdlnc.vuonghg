/**
 * GenomeTagList — top genome tags for a movie (HLD §7.4, §7.7).
 * Presentational: receives topGenomeTags array from parent.
 * Each tag displays its name and relevance score.
 */

interface GenomeTag {
  tagId: number;
  tag: string;
  relevance: number;
}

interface GenomeTagListProps {
  tags: GenomeTag[];
}

const GenomeTagList = ({ tags }: GenomeTagListProps) => {
  if (tags.length === 0) return null;

  return (
    <section aria-label="Top genome tags">
      <h3 className="text-xs font-medium text-slate-500 uppercase tracking-wider mb-2">
        Top Genome Tags
      </h3>
      <div className="flex flex-wrap gap-2">
        {tags.map((tag) => (
          <div
            key={tag.tagId}
            className="flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-800 px-3 py-1"
            title={`Relevance: ${(tag.relevance * 100).toFixed(0)}%`}
          >
            <span className="text-xs text-slate-300">{tag.tag}</span>
            <span className="text-xs text-slate-500">{(tag.relevance * 100).toFixed(0)}%</span>
          </div>
        ))}
      </div>
    </section>
  );
};

export type { GenomeTag };
export default GenomeTagList;
