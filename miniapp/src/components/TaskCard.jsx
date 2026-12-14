// One task in a list: title, subject, due, steps progress.
import { useStore } from '../store';
import { strings } from '../strings';
import { formatWhen, isOverdue } from '../time';

export default function TaskCard({ task, onOpen }) {
  const { timeZone } = useStore();
  const overdue = isOverdue(task);
  const when =
    task.status === 'done' && task.done_at
      ? strings.doneAt(formatWhen(timeZone, task.done_at))
      : task.due_at
        ? formatWhen(timeZone, task.due_at)
        : strings.noDueDate;

  return (
    <button className="card task-card" onClick={() => onOpen(task.id)}>
      <span className={task.status === 'done' ? 'task-title is-done' : 'task-title'}>{task.title}</span>
      <span className="task-meta">{task.subject?.name ?? strings.noSubject}</span>
      <span className="task-meta">
        {overdue && <strong className="overdue">{strings.overdue} · </strong>}
        {when}
      </span>
      {task.steps_total > 0 && (
        <span className="task-meta">{strings.stepsProgress(task.steps_done, task.steps_total)}</span>
      )}
    </button>
  );
}
