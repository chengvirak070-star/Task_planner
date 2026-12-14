// Add Task / Edit Task (screen 2): title, subject chips, due date and time, priority,
// steps, reminder, note. Save is at the bottom.
import { useEffect, useState } from 'react';
import { ApiError, api } from '../api';
import { useStore } from '../store';
import { strings } from '../strings';
import { isoToLocalInputs, localInputsToIso } from '../time';
import SubjectsSheet from './SubjectsSheet';

const PRIORITIES = ['low', 'medium', 'high'];
const DEFAULT_REMINDER = 60;

function initialForm(task, timeZone) {
  const due = task?.due_at ? isoToLocalInputs(timeZone, task.due_at) : { date: '', time: '' };
  return {
    title: task?.title ?? '',
    subjectId: task?.subject?.id ?? null,
    date: due.date,
    time: due.time,
    priority: task?.priority ?? 'medium',
    steps: task?.steps.map((s) => ({ id: s.id, text: s.text, done: s.done })) ?? [],
    reminderOn: task ? task.remind_before_min != null : true,
    reminderMin: task?.remind_before_min ?? DEFAULT_REMINDER,
    note: task?.note ?? '',
  };
}

/** A bot import (FR-12 Edit) -> form values. Unsure fields arrive empty and flagged. */
function formFromImport(imp, timeZone) {
  const due = imp.due_at ? isoToLocalInputs(timeZone, imp.due_at) : { date: '', time: '' };
  return {
    ...initialForm(null, timeZone),
    title: imp.title ?? '',
    subjectId: imp.subject?.id ?? null,
    date: due.date,
    time: due.time,
    steps: imp.steps.map((text) => ({ text })),
  };
}

export default function TaskFormScreen({ taskId, importId, onSaved }) {
  if (importId) return <ImportedTaskForm importId={importId} onSaved={onSaved} />;
  return <TaskForm taskId={taskId} imported={null} onSaved={onSaved} />;
}

/** Loads what ML read, then shows the normal form pre-filled with it. */
function ImportedTaskForm({ importId, onSaved }) {
  const [state, setState] = useState({ status: 'loading' });

  useEffect(() => {
    let active = true;
    api.getImport(importId).then(
      (imp) => active && setState({ status: imp.accepted ? 'handled' : 'ready', imp }),
      (err) => active && setState({ status: err instanceof ApiError && err.status === 404 ? 'missing' : 'failed' }),
    );
    return () => {
      active = false;
    };
  }, [importId]);

  if (state.status === 'ready') return <TaskForm taskId={null} imported={state.imp} onSaved={onSaved} />;
  const message = {
    loading: strings.loading,
    handled: strings.importHandled,
    missing: strings.importMissing,
    failed: strings.errorGeneric,
  }[state.status];
  return (
    <main className="screen">
      <p className="empty">{message}</p>
      {state.status !== 'loading' && (
        <button className="btn btn-secondary btn-block" onClick={() => onSaved(null)}>
          {strings.goToTasks}
        </button>
      )}
    </main>
  );
}

function TaskForm({ taskId, imported, onSaved }) {
  const { tasks, subjects, timeZone, createTask, saveTaskEdits } = useStore();
  const task = taskId ? tasks.find((t) => t.id === taskId) : null;
  const [form, setForm] = useState(() =>
    imported ? formFromImport(imported, timeZone) : initialForm(task, timeZone),
  );
  const [newStep, setNewStep] = useState('');
  const [titleError, setTitleError] = useState(false);
  const [sheet, setSheet] = useState(null); // null | 'manage' | 'add'
  // Fields ML wasn't sure about: highlighted until the student touches them.
  const [flagged, setFlagged] = useState(() => new Set(imported?.flagged ?? []));
  const unflag = (field) =>
    setFlagged((f) => {
      if (!f.has(field)) return f;
      const next = new Set(f);
      next.delete(field);
      return next;
    });

  const set = (field) => (value) => setForm((f) => ({ ...f, [field]: value }));

  const addStep = () => {
    const text = newStep.trim();
    if (!text) return;
    setForm((f) => ({ ...f, steps: [...f.steps, { text }] }));
    setNewStep('');
  };
  const editStep = (index, text) =>
    setForm((f) => ({ ...f, steps: f.steps.map((s, i) => (i === index ? { ...s, text } : s)) }));
  const removeStep = (index) => setForm((f) => ({ ...f, steps: f.steps.filter((_, i) => i !== index) }));

  const save = (e) => {
    e.preventDefault();
    const title = form.title.trim();
    if (!title) {
      setTitleError(true);
      return;
    }
    const pendingStep = newStep.trim(); // typed but not added yet: keep it
    const steps = [...form.steps, ...(pendingStep ? [{ text: pendingStep }] : [])]
      .map((s) => ({ ...s, text: s.text.trim() }))
      .filter((s) => s.text);
    const fields = {
      title,
      subject_id: form.subjectId,
      due_at: form.date ? localInputsToIso(timeZone, form.date, form.time) : null,
      priority: form.priority,
      note: form.note.trim() || null,
      remind_before_min: form.reminderOn ? form.reminderMin : null,
    };
    if (task) {
      saveTaskEdits(task.id, fields, steps);
      onSaved(task.id);
    } else {
      const status = imported?.status === 'done' ? { status: 'done' } : {}; // FR-13
      createTask(
        { ...fields, ...status },
        steps.map((s) => s.text),
        imported?.id ?? null,
      );
      onSaved(null);
    }
  };

  const reminderOptions = strings.reminderOptions.some((o) => o.minutes === form.reminderMin)
    ? strings.reminderOptions
    : [...strings.reminderOptions, { minutes: form.reminderMin, label: strings.reminderLabel(form.reminderMin) }];

  return (
    <main className="screen has-bottom-bar">
      <h1>{task ? strings.editTask : strings.newTask}</h1>
      {imported && (
        <p className="import-note">
          {imported.ok ? strings.importIntro : strings.importUnreadable}
          {imported.status === 'done' && ` ${strings.importTurnedIn}`}
        </p>
      )}
      <form id="task-form" onSubmit={save} noValidate>
        <Field label={strings.title} htmlFor="title">
          <input
            id="title"
            className="input"
            placeholder={strings.titlePlaceholder}
            maxLength={300}
            value={form.title}
            aria-invalid={titleError || flagged.has('title')}
            onChange={(e) => {
              set('title')(e.target.value);
              unflag('title');
              if (e.target.value.trim()) setTitleError(false);
            }}
          />
          {titleError && <p className="field-error">{strings.titleRequired}</p>}
          {!titleError && flagged.has('title') && <p className="field-flag">{strings.checkThis}</p>}
        </Field>

        <div className="field" role="group" aria-labelledby="subject-label">
          <div className="section-head">
            <span id="subject-label" className="label">
              {strings.subject}
            </span>
            <button type="button" className="link-button" onClick={() => setSheet('manage')}>
              {strings.edit}
            </button>
          </div>
          <div className="chips">
            <Chip selected={form.subjectId === null} onClick={() => set('subjectId')(null)}>
              {strings.noSubject}
            </Chip>
            {subjects.map((s) => (
              <Chip key={s.id} selected={form.subjectId === s.id} onClick={() => set('subjectId')(s.id)}>
                {s.name}
              </Chip>
            ))}
            <Chip onClick={() => setSheet('add')}>{strings.newSubject}</Chip>
          </div>
        </div>

        <div className="field-row">
          <Field label={strings.dueDate} htmlFor="due-date">
            <input
              id="due-date"
              type="date"
              className="input"
              value={form.date}
              aria-invalid={flagged.has('due_at')}
              onChange={(e) => {
                setForm((f) => ({ ...f, date: e.target.value, time: f.time || '23:59' }));
                unflag('due_at');
              }}
            />
          </Field>
          <Field label={strings.dueTime} htmlFor="due-time">
            <input
              id="due-time"
              type="time"
              className="input"
              value={form.time}
              disabled={!form.date}
              onChange={(e) => set('time')(e.target.value)}
            />
          </Field>
        </div>
        {flagged.has('due_at') && <p className="field-flag field-row-note">{strings.checkThis}</p>}
        {form.date && (
          <button type="button" className="link-button" onClick={() => setForm((f) => ({ ...f, date: '', time: '' }))}>
            {strings.clearDate}
          </button>
        )}

        <fieldset className="field">
          <legend>{strings.priority}</legend>
          <div className="segmented">
            {PRIORITIES.map((p) => (
              <button
                key={p}
                type="button"
                aria-pressed={form.priority === p}
                className={form.priority === p ? 'segment is-active' : 'segment'}
                onClick={() => set('priority')(p)}
              >
                {strings.priorities[p]}
              </button>
            ))}
          </div>
        </fieldset>

        <fieldset className="field">
          <legend>{strings.stepsOptional}</legend>
          <ul className="step-edit-list">
            {form.steps.map((step, i) => (
              <li key={step.id ?? `new-${i}`} className="add-row">
                <input
                  className="input"
                  aria-label={`${strings.steps} ${i + 1}`}
                  maxLength={500}
                  value={step.text}
                  onChange={(e) => editStep(i, e.target.value)}
                />
                <button
                  type="button"
                  className="icon-button"
                  aria-label={strings.removeStep(step.text)}
                  onClick={() => removeStep(i)}
                >
                  ✕
                </button>
              </li>
            ))}
          </ul>
          <div className="add-row">
            <input
              className="input"
              placeholder={strings.stepPlaceholder}
              aria-label={strings.stepPlaceholder}
              maxLength={500}
              value={newStep}
              onChange={(e) => setNewStep(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  addStep();
                }
              }}
            />
            <button type="button" className="btn btn-secondary" onClick={addStep} disabled={!newStep.trim()}>
              {strings.addStep}
            </button>
          </div>
        </fieldset>

        <div className="field">
          <div className="toggle-row">
            <span id="reminder-label">{strings.reminder}</span>
            <button
              type="button"
              role="switch"
              aria-checked={form.reminderOn}
              aria-labelledby="reminder-label"
              className={form.reminderOn ? 'switch is-on' : 'switch'}
              onClick={() => set('reminderOn')(!form.reminderOn)}
            >
              <span className="switch-knob" />
            </button>
          </div>
          {form.reminderOn && (
            <select
              className="input"
              aria-label={strings.reminderBefore}
              value={form.reminderMin}
              onChange={(e) => set('reminderMin')(Number(e.target.value))}
            >
              {reminderOptions.map((o) => (
                <option key={o.minutes} value={o.minutes}>
                  {o.label}
                </option>
              ))}
            </select>
          )}
        </div>

        <Field label={strings.note} htmlFor="note">
          <textarea
            id="note"
            className="input"
            rows={3}
            maxLength={5000}
            placeholder={strings.notePlaceholder}
            value={form.note}
            onChange={(e) => set('note')(e.target.value)}
          />
        </Field>
      </form>

      <div className="bottom-bar">
        <button type="submit" form="task-form" className="btn btn-primary btn-block">
          {strings.save}
        </button>
      </div>

      {sheet && (
        <SubjectsSheet
          focusAdd={sheet === 'add'}
          onAdded={(subject) => set('subjectId')(subject.id)}
          onClose={() => {
            // a deleted subject can't stay selected
            setForm((f) => (subjects.some((s) => s.id === f.subjectId) ? f : { ...f, subjectId: null }));
            setSheet(null);
          }}
        />
      )}
    </main>
  );
}

function Field({ label, htmlFor, children }) {
  return (
    <div className="field">
      <label htmlFor={htmlFor}>{label}</label>
      {children}
    </div>
  );
}

function Chip({ selected = false, onClick, children }) {
  return (
    <button type="button" aria-pressed={selected} className={selected ? 'chip is-active' : 'chip'} onClick={onClick}>
      {children}
    </button>
  );
}
