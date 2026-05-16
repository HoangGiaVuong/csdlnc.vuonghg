/**
 * CataloguePage — paginated browse + title search + genre filter (HLD §7.7, §7.4).
 *
 * Container: owns all page-local state (page, q, genre, movies, meta, genres).
 * Fetches GET /api/v1/movies + GET /api/v1/genres on mount/state change.
 * Search is submit-driven (Enter or button); genre and page changes fire immediately.
 *
 * States: loading (grid skeleton) · error (banner + retry) · empty (no movies + clear-filters CTA).
 *
 * API shape consumed (MovieListItemSerializer):
 *   GET /api/v1/movies?page&limit&q&genre
 *   Success: { data: MovieListItem[], meta: { page, limit, total, totalPages } }
 *
 *   GET /api/v1/genres
 *   Success: { data: string[] }
 */

import axios from 'axios';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiRequestError, apiClient } from '../api/client';
import { GenreFilter, MovieGrid, Pagination, SearchBar } from '../components/catalogue';
import type { MovieListItem } from '../components/catalogue';
import { cn } from '../lib/utils';

// ─── Types ────────────────────────────────────────────────────────────────────

interface PaginationMeta {
  page: number;
  limit: number;
  total: number;
  totalPages: number;
}

interface MovieListEnvelope {
  data: MovieListItem[];
  meta: PaginationMeta;
}

interface GenreListEnvelope {
  data: string[];
}

const PAGE_LIMIT = 20;

// ─── Component ────────────────────────────────────────────────────────────────

const CataloguePage = () => {
  // Filter / pagination state
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState('');
  const [activeQ, setActiveQ] = useState('');
  const [activeGenre, setActiveGenre] = useState('');

  // Data state
  const [movies, setMovies] = useState<MovieListItem[]>([]);
  const [meta, setMeta] = useState<PaginationMeta | null>(null);
  const [genres, setGenres] = useState<string[]>([]);

  // Async state
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Refs for abort controllers
  const moviesAbortRef = useRef<AbortController | null>(null);

  // ─── Fetch genres (once on mount) ──────────────────────────────────────────

  useEffect(() => {
    const controller = new AbortController();

    const fetchGenres = async (): Promise<void> => {
      try {
        const res = await apiClient.get<GenreListEnvelope>('/genres/', {
          signal: controller.signal,
        });
        setGenres(res.data.data);
      } catch (err) {
        if (axios.isCancel(err)) return;
        // Non-fatal: genre filter simply won't populate
      }
    };

    fetchGenres();
    return () => controller.abort();
  }, []);

  // ─── Fetch movies ──────────────────────────────────────────────────────────

  const fetchMovies = useCallback(
    async (
      targetPage: number,
      q: string,
      genre: string,
    ): Promise<void> => {
      // Cancel previous in-flight request
      if (moviesAbortRef.current) {
        moviesAbortRef.current.abort();
      }
      const controller = new AbortController();
      moviesAbortRef.current = controller;

      setIsLoading(true);
      setError(null);

      try {
        const params: Record<string, string | number> = {
          page: targetPage,
          limit: PAGE_LIMIT,
        };
        if (q.trim()) params.q = q.trim();
        if (genre) params.genre = genre;

        const res = await apiClient.get<MovieListEnvelope>('/movies/', {
          params,
          signal: controller.signal,
        });

        setMovies(res.data.data);
        setMeta(res.data.meta);
      } catch (err) {
        if (axios.isCancel(err)) return;
        if (err instanceof ApiRequestError) {
          setError(err.message);
        } else {
          setError('Failed to load movies. Please try again.');
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      }
    },
    [],
  );

  // Re-fetch whenever page / activeQ / activeGenre change
  useEffect(() => {
    fetchMovies(page, activeQ, activeGenre);

    return () => {
      if (moviesAbortRef.current) {
        moviesAbortRef.current.abort();
      }
    };
  }, [page, activeQ, activeGenre, fetchMovies]);

  // ─── Handlers ──────────────────────────────────────────────────────────────

  const handleSearchSubmit = (): void => {
    setPage(1);
    setActiveQ(searchInput);
  };

  const handleGenreChange = (genre: string): void => {
    setPage(1);
    setActiveGenre(genre);
  };

  const handlePageChange = (newPage: number): void => {
    setPage(newPage);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleRetry = (): void => {
    fetchMovies(page, activeQ, activeGenre);
  };

  const handleClearFilters = (): void => {
    setSearchInput('');
    setActiveQ('');
    setActiveGenre('');
    setPage(1);
  };

  const hasActiveFilters = activeQ !== '' || activeGenre !== '';

  // ─── Render ────────────────────────────────────────────────────────────────

  return (
    <div className="flex flex-col gap-6">
      {/* Page header */}
      <header>
        <h1 className="text-2xl font-semibold text-slate-100">Movie Catalogue</h1>
        <p className="mt-1 text-sm text-slate-400">Browse, search and filter movies.</p>
      </header>

      {/* Filter bar */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <SearchBar
          value={searchInput}
          onChange={setSearchInput}
          onSubmit={handleSearchSubmit}
          disabled={isLoading}
        />

        <GenreFilter
          genres={genres}
          selected={activeGenre}
          onChange={handleGenreChange}
          disabled={isLoading}
        />

        <button
          onClick={handleSearchSubmit}
          disabled={isLoading}
          className={cn(
            'rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white',
            'hover:bg-indigo-500 active:bg-indigo-700 transition-colors',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
            'disabled:cursor-not-allowed disabled:opacity-50',
            'whitespace-nowrap',
          )}
        >
          Search
        </button>

        {hasActiveFilters && (
          <button
            onClick={handleClearFilters}
            disabled={isLoading}
            className={cn(
              'rounded-md border border-slate-600 px-4 py-2 text-sm font-medium text-slate-300',
              'hover:border-slate-500 hover:bg-slate-800 hover:text-slate-100 transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
              'disabled:cursor-not-allowed disabled:opacity-50',
              'whitespace-nowrap',
            )}
          >
            Clear
          </button>
        )}
      </div>

      {/* Movie grid (handles loading / error / empty / success internally) */}
      <MovieGrid
        movies={movies}
        isLoading={isLoading}
        error={error}
        onRetry={handleRetry}
        onClearFilters={handleClearFilters}
        hasActiveFilters={hasActiveFilters}
      />

      {/* Pagination footer */}
      {!isLoading && !error && meta && (
        <Pagination
          page={meta.page}
          totalPages={meta.totalPages}
          total={meta.total}
          limit={meta.limit}
          onPageChange={handlePageChange}
          disabled={isLoading}
        />
      )}
    </div>
  );
};

export default CataloguePage;
