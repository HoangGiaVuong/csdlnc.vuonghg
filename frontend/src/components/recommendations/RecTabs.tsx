/**
 * RecTabs — two-tab switcher: User-based | Item-based (HLD §7.7, §7.4).
 *
 * Presentational: receives activeTab, onTabChange.
 * Dark theme; active tab highlighted with indigo accent + bottom border indicator.
 */

import { cn } from '../../lib/utils';

// ─── Types ────────────────────────────────────────────────────────────────────

export type RecTab = 'user-based' | 'item-based';

// ─── Props ────────────────────────────────────────────────────────────────────

interface RecTabsProps {
  activeTab: RecTab;
  onTabChange: (tab: RecTab) => void;
}

// ─── Tab definitions ──────────────────────────────────────────────────────────

const TABS: Array<{ id: RecTab; label: string }> = [
  { id: 'user-based', label: 'User-based' },
  { id: 'item-based', label: 'Item-based' },
];

// ─── Component ────────────────────────────────────────────────────────────────

const RecTabs = ({ activeTab, onTabChange }: RecTabsProps) => (
  <nav
    role="tablist"
    aria-label="Recommendation type"
    className="flex gap-1 border-b border-slate-700"
  >
    {TABS.map(({ id, label }) => {
      const isActive = activeTab === id;
      return (
        <button
          key={id}
          role="tab"
          aria-selected={isActive}
          aria-controls={`rec-panel-${id}`}
          id={`rec-tab-${id}`}
          onClick={() => onTabChange(id)}
          className={cn(
            'px-4 py-2.5 text-sm font-medium transition-colors',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950',
            isActive
              ? 'text-indigo-400 border-b-2 border-indigo-500 -mb-px'
              : 'text-slate-400 hover:text-slate-200 border-b-2 border-transparent -mb-px',
          )}
        >
          {label}
        </button>
      );
    })}
  </nav>
);

export default RecTabs;
