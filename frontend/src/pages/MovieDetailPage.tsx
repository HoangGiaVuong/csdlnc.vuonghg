/**
 * MovieDetailPage — placeholder (Stage 8 will implement detail + rating CRUD).
 * Protected route. HLD §7.2, §7.7.
 */

import { useParams } from 'react-router-dom';

const MovieDetailPage = () => {
  const { movieId } = useParams<'movieId'>();

  return (
    <div className="rounded-lg bg-slate-900 border border-slate-700 p-6 shadow-md">
      <h1 className="text-2xl font-semibold text-slate-100 mb-2">Movie Detail</h1>
      <p className="text-sm text-slate-400 mb-1">
        Movie ID: <span className="text-slate-300">{movieId}</span>
      </p>
      <p className="text-sm text-slate-400">
        Title, genres, genome tags, aggregate rating and rating control — coming in Stage 8.
      </p>
    </div>
  );
};

export default MovieDetailPage;
