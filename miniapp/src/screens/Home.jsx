// Home (screen 1): Today / Upcoming / Done tabs with counts, search, and + Add task.
import { useMemo, useState } from 'react';
import TaskList from '../components/TaskList';
import { useStore } from '../store';
import { strings } from '../strings';
import { tabOf } from '../time';
import Done from './Done';

const TABS = ['today', 'upcoming', 'done'];

function byDue(a, b) {
  if (!a.due_at) return b.due_at ? 1 : b.id - a.id;
  if (!b.due_at) return -1;
  return a.due_at.localeCompare(b.due_at);
}

export default function Home({ tab, onTab, onOpen, onAdd }) {
  const { tasks, timeZone } = useStore();
  const [query, setQuery] = useState('');

  const grouped = useMemo(() => {
    const groups = { today: [], upcoming: [], done: [] };
    for (const task of tasks) groups[tabOf(task, timeZone)].push(task);
    groups.today.sort(byDue);
    groups.upcoming.sort(byDue);
    groups.done.sort((a, b) => (b.done_at ?? '').localeCompare(a.done_at ?? ''));
    return groups;
  }, [tasks, timeZone]);

  const q = query.trim().toLowerCase();
  const results = q ? tasks.filter((t) => t.title.toLowerCase().includes(q)).sort(byDue) : null;

  return (
    <main className="screen has-bottom-bar">
      <h1>{strings.appTitle}</h1>
      <input
        className="input search"
        type="search"
        placeholder={strings.searchPlaceholder}
        aria-label={strings.searchPlaceholder}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />

      {results ? (
        <TaskList tasks={results} empty={strings.empty.search} onOpen={onOpen} />
      ) : (
        <>
          <div className="tabs" role="tablist">
            {TABS.map((name) => (
              <button
                key={name}
                role="tab"
                aria-selected={tab === name}
                className={tab === name ? 'tab is-active' : 'tab'}
                onClick={() => onTab(name)}
              >
                {strings.tabs[name]} <span className="count">{grouped[name].length}</span>
              </button>
            ))}
          </div>
          {tab === 'done' ? (
            <Done doneTasks={grouped.done} todayLeft={grouped.today.length} onOpen={onOpen} />
          ) : (
            <TaskList tasks={grouped[tab]} empty={strings.empty[tab]} onOpen={onOpen} />
          )}
        </>
      )}

      <div className="bottom-bar">
        <button className="btn btn-primary btn-block" onClick={onAdd}>
          {strings.addTask}
        </button>
      </div>
    </main>
  );
}
