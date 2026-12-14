// Screen switching. Telegram's native back button goes back one screen.
import { useEffect, useState } from 'react';
import ErrorBanner from './components/ErrorBanner';
import Home from './screens/Home';
import TaskDetail from './screens/TaskDetail';
import TaskForm from './screens/TaskForm';
import { useStore } from './store';
import { strings } from './strings';
import { bindBackButton } from './telegram';

const HOME = { name: 'home' };

/** startapp=import_12 -> open Add Task pre-filled from that import (FR-12 Edit). */
function firstScreen(startParam) {
  const match = /^import_(\d+)$/.exec(startParam ?? '');
  return match ? { name: 'form', taskId: null, importId: Number(match[1]) } : HOME;
}

export default function App({ mocked, startParam }) {
  const { status, load } = useStore();
  // home | detail {taskId} | form {taskId|null, importId?}
  const [screen, setScreen] = useState(() => firstScreen(startParam));
  const [tab, setTab] = useState('today');

  useEffect(() => {
    load();
  }, [load]);

  const goHome = () => setScreen(HOME);
  const openTask = (taskId) => setScreen({ name: 'detail', taskId });
  const onBack =
    screen.name === 'home'
      ? null
      : screen.name === 'form' && screen.taskId
        ? () => openTask(screen.taskId)
        : goHome;

  useEffect(() => bindBackButton(onBack), [onBack]);
  useEffect(() => {
    window.scrollTo(0, 0); // returns a Promise in new browsers: must not be the effect's return value
  }, [screen]);

  if (status === 'loading') return <p className="center-message">{strings.loading}</p>;
  if (status === 'failed') {
    return (
      <div className="center-message">
        <ErrorBanner />
        <button className="btn btn-secondary" onClick={load}>
          {strings.retry}
        </button>
      </div>
    );
  }

  return (
    <div className="app">
      {mocked && onBack && (
        // Outside Telegram (dev browser) there is no native back button.
        <button className="dev-back" onClick={onBack}>
          ‹ {strings.back}
        </button>
      )}
      <ErrorBanner />
      {screen.name === 'home' && (
        <Home tab={tab} onTab={setTab} onOpen={openTask} onAdd={() => setScreen({ name: 'form', taskId: null })} />
      )}
      {screen.name === 'detail' && (
        <TaskDetail
          taskId={screen.taskId}
          onEdit={() => setScreen({ name: 'form', taskId: screen.taskId })}
          onClose={goHome}
        />
      )}
      {screen.name === 'form' && (
        <TaskForm
          taskId={screen.taskId}
          importId={screen.importId ?? null}
          onSaved={(id) => (id ? openTask(id) : goHome())}
        />
      )}
    </div>
  );
}
