// Done (screen 5): today's progress and finished tasks.
import TaskList from '../components/TaskList';
import { useStore } from '../store';
import { strings } from '../strings';
import { isSameLocalDay } from '../time';

export default function Done({ doneTasks, todayLeft, onOpen }) {
  const { timeZone } = useStore();
  const doneToday = doneTasks.filter((t) => isSameLocalDay(timeZone, t.done_at)).length;
  const total = doneToday + todayLeft;
  const percent = total === 0 ? 0 : Math.round((doneToday / total) * 100);

  return (
    <>
      <section className="card progress-card" aria-label={strings.todayProgress}>
        <h2>{strings.todayProgress}</h2>
        <p>{strings.doneOfTotal(doneToday, total)}</p>
        <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
          <div className="progress-fill" style={{ width: `${percent}%` }} />
        </div>
      </section>
      <TaskList tasks={doneTasks} empty={strings.empty.done} onOpen={onOpen} />
    </>
  );
}
