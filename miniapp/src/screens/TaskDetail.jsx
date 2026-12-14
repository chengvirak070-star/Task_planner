// Task Detail (screen 4): info box, steps checklist, note, edit (pencil), Mark as done, delete.
import { useState } from 'react';
import ConfirmDialog from '../components/ConfirmDialog';
import { isSaved, useStore } from '../store';
import { strings } from '../strings';
import { formatWhen, isOverdue } from '../time';

function PencilIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M3 17.25V21h3.75L17.8 9.94l-3.75-3.75L3 17.25zm17.7-10.2a1 1 0 0 0 0-1.42l-2.33-2.33a1 1 0 0 0-1.42 0l-1.83 1.83 3.75 3.75 1.83-1.83z"
      />
    </svg>
  );
}

export default function TaskDetail({ taskId, onEdit, onClose }) {
  const { tasks, timeZone, updateTask, deleteTask, toggleStep } = useStore();
  const [confirming, setConfirming] = useState(false);
  const task = tasks.find((t) => t.id === taskId);

  if (!task) {
    return (
      <main className="screen">
        <p className="empty">{strings.taskNotFound}</p>
      </main>
    );
  }

  const saved = isSaved(task); // a just-added task is still on its way to the server
  const isDone = task.status === 'done';

  const markDone = () => {
    updateTask(task.id, { status: 'done' });
    onClose(); // FR-05: it moves to the Done tab
  };
  const remove = () => {
    setConfirming(false);
    deleteTask(task.id);
    onClose();
  };

  return (
    <main className="screen has-bottom-bar">
      <div className="title-row">
        <h1 className={isDone ? 'is-done' : undefined}>{task.title}</h1>
        <button className="icon-button" aria-label={strings.editTask} onClick={onEdit} disabled={!saved}>
          <PencilIcon />
        </button>
      </div>

      <section className="card info-box" aria-label={strings.details}>
        <InfoRow label={strings.subject} value={task.subject?.name ?? strings.noSubject} />
        <InfoRow
          label={strings.due}
          value={
            task.due_at ? (
              <>
                {isOverdue(task) && <strong className="overdue">{strings.overdue} · </strong>}
                {formatWhen(timeZone, task.due_at)}
              </>
            ) : (
              strings.noDueDate
            )
          }
        />
        <InfoRow label={strings.priority} value={strings.priorities[task.priority]} />
        <InfoRow
          label={strings.reminder}
          value={task.remind_before_min == null ? strings.reminderOff : strings.reminderLabel(task.remind_before_min)}
        />
      </section>

      {task.steps_total > 0 && (
        <section className="card">
          <div className="section-head">
            <h2>{strings.steps}</h2>
            <span className="hint">{strings.stepsProgress(task.steps_done, task.steps_total)}</span>
          </div>
          <ul className="checklist">
            {task.steps.map((step) => (
              <li key={step.id}>
                <label className="check-row">
                  <input
                    type="checkbox"
                    checked={step.done}
                    disabled={!saved || step.id < 0}
                    onChange={(e) => toggleStep(task.id, step.id, e.target.checked)}
                  />
                  <span className={step.done ? 'is-done' : undefined}>{step.text}</span>
                </label>
              </li>
            ))}
          </ul>
        </section>
      )}

      {task.note && (
        <section className="card">
          <h2>{strings.note}</h2>
          <p className="note-text">{task.note}</p>
        </section>
      )}

      <button className="btn btn-text-danger btn-block" onClick={() => setConfirming(true)} disabled={!saved}>
        {strings.deleteTask}
      </button>

      <div className="bottom-bar">
        {isDone ? (
          <button className="btn btn-secondary btn-block" onClick={() => updateTask(task.id, { status: 'todo' })}>
            {strings.markNotDone}
          </button>
        ) : (
          <button className="btn btn-primary btn-block" onClick={markDone} disabled={!saved}>
            {strings.markDone}
          </button>
        )}
      </div>

      {confirming && (
        <ConfirmDialog
          title={strings.confirmDeleteTitle}
          body={strings.confirmDeleteBody(task.title)}
          confirmLabel={strings.delete}
          onConfirm={remove}
          onCancel={() => setConfirming(false)}
        />
      )}
    </main>
  );
}

function InfoRow({ label, value }) {
  return (
    <div className="info-row">
      <span className="hint">{label}</span>
      <span>{value}</span>
    </div>
  );
}
