/**
 * RecommendationsPage — user-based + item-based recommendation tabs with XAI
 * (HLD §7.7, §7.4, §4.5, Stage 10).
 *
 * Container: owns active tab, per-tab rec list, loading, and error state.
 *
 * Fetch behaviour:
 *   - On mount: fetch the default tab (user-based) immediately.
 *   - On tab switch: fetch the newly-selected tab only if it has not been loaded yet
 *     (cache per-tab so switching back to a loaded tab is instant).
 *   - Retry button re-fetches the current tab unconditionally.
 *
 * States per tab:
 *   loading → card skeleton grid
 *   error   → error banner + retry button
 *   empty   → safety message (cold-start normally returns GLOBAL_TOP_RATED so
 *              the user-based list is non-empty in practice)
 *   success → RecList of RecMovieCard → XaiExplanation
 *
 * Backend endpoints (confirmed from backend/api/urls.py):
 *   GET /api/v1/recommendations/user-based/   → { data: RecommendedMovie[] }
 *   GET /api/v1/recommendations/item-based/   → { data: RecommendedMovie[] }
 *
 * userId is NEVER sent from the client — the server derives it from the JWT (HLD §5.3).
 */

import axios from 'axios';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiRequestError, apiClient } from '../api/client';
import {
  RecList,
  RecTabs,
} from '../components/recommendations';
import type { RecTab, RecommendedMovie } from '../components/recommendations';

// ─── Types ────────────────────────────────────────────────────────────────────

interface RecEnvelope {
  data: RecommendedMovie[];
}

// Per-tab cache entry: null = not yet loaded; string = error; array = loaded data
type TabState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'success'; recs: RecommendedMovie[] };

interface TabCache {
  'user-based': TabState;
  'item-based': TabState;
}

const INITIAL_CACHE: TabCache = {
  'user-based': { status: 'idle' },
  'item-based': { status: 'idle' },
};

const ENDPOINT_MAP: Record<RecTab, string> = {
  'user-based': '/recommendations/user-based/',
  'item-based': '/recommendations/item-based/',
};

// ─── RecommendationsPage ──────────────────────────────────────────────────────

const RecommendationsPage = () => {
  const [activeTab, setActiveTab] = useState<RecTab>('user-based');
  const [cache, setCache] = useState<TabCache>(INITIAL_CACHE);

  const abortRef = useRef<AbortController | null>(null);

  // ─── Fetch a specific tab ────────────────────────────────────────────────

  const fetchTab = useCallback(async (tab: RecTab): Promise<void> => {
    // Cancel any in-flight request from a previous tab switch
    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;

    setCache((prev) => ({ ...prev, [tab]: { status: 'loading' } }));

    try {
      const res = await apiClient.get<RecEnvelope>(ENDPOINT_MAP[tab], {
        signal: controller.signal,
      });

      if (!controller.signal.aborted) {
        setCache((prev) => ({
          ...prev,
          [tab]: { status: 'success', recs: res.data.data },
        }));
      }
    } catch (err) {
      if (axios.isCancel(err)) return;

      if (!controller.signal.aborted) {
        const message =
          err instanceof ApiRequestError
            ? err.message
            : 'Failed to load recommendations. Please try again.';

        setCache((prev) => ({
          ...prev,
          [tab]: { status: 'error', message },
        }));
      }
    }
  }, []);

  // ─── On mount: load the default tab ──────────────────────────────────────

  useEffect(() => {
    fetchTab('user-based');

    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, [fetchTab]);

  // ─── On tab switch: load only if not already cached ──────────────────────

  const handleTabChange = useCallback(
    (tab: RecTab): void => {
      setActiveTab(tab);

      const tabState = cache[tab];
      if (tabState.status === 'idle') {
        fetchTab(tab);
      }
    },
    [cache, fetchTab],
  );

  // ─── Retry: force re-fetch of the active tab ──────────────────────────────

  const handleRetry = useCallback((): void => {
    fetchTab(activeTab);
  }, [activeTab, fetchTab]);

  // ─── Derive current tab's display state ───────────────────────────────────

  const currentTabState = cache[activeTab];
  const isLoading = currentTabState.status === 'loading' || currentTabState.status === 'idle';
  const error = currentTabState.status === 'error' ? currentTabState.message : null;
  const recs = currentTabState.status === 'success' ? currentTabState.recs : [];

  // ─── Render ───────────────────────────────────────────────────────────────

  return (
    <div className="flex flex-col gap-6">
      {/* Page header */}
      <header>
        <h1 className="text-2xl font-semibold text-slate-100">Recommendations</h1>
        <p className="mt-1 text-sm text-slate-400">
          Personalised picks with explanations based on your taste.
        </p>
      </header>

      {/* Tab switcher */}
      <RecTabs activeTab={activeTab} onTabChange={handleTabChange} />

      {/* Tab panel — loads skeleton, error, empty, or rec list */}
      <section
        role="tabpanel"
        id={`rec-panel-${activeTab}`}
        aria-labelledby={`rec-tab-${activeTab}`}
      >
        <RecList
          recs={recs}
          isLoading={isLoading}
          error={error}
          onRetry={handleRetry}
        />
      </section>
    </div>
  );
};

export default RecommendationsPage;
