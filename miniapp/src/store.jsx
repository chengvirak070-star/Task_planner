// App state: the student's tasks and subjects.
// Changes are applied on screen first (optimistic, NFR-01) and rolled back if the API fails.
import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { ApiError, api } from './api';
import { strings } from './strings';

const StoreContext = createContext(null);

let tempId = -1;
const nextTempId = () => tempId--; // negative ids = not saved on the server yet

export const isSaved = (task) => task.id > 0;

function withCounts(task) {
  const steps = [...task.steps].sort((a, b) => a.position - b.position);
  return { ...task, steps, steps_total: steps.length, steps_done: steps.filter((s) => s.done).length };
}

function applyPatch(task, patch, subjects) {
  const next = { ...task, ...patch };
  if ('subject_id' in patch) {
    next.subject = subjects.find((s) => s.id === patch.subject_id) ?? null;
    delete next.subject_id;
  }
  if (patch.status === 'done' && task.status !== 'done') next.done_at = new Date().toISOString();
  if (patch.status === 'todo') next.done_at = null;
  return next;
}

function errorMessage(err) {
  if (err instanceof ApiError && err.status === 0) return strings.errorOffline;
  if (err instanceof ApiError && err.status === 401) return strings.errorSignIn;
  return strings.errorGeneric;
}

export function StoreProvider({ children }) {
  const [status, setStatus] = useState('loading'); // loading | ready | failed
  const [user, setUser] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [error, setError] = useState(null);

  // Latest values for async callbacks, so rollbacks restore the right thing.
  const tasksRef = useRef(tasks);
  tasksRef.current = tasks;
  const subjectsRef = useRef(subjects);
  subjectsRef.current = subjects;

  const fail = useCallback((err) => setError(errorMessage(err)), []);
  const findTask = (id) => tasksRef.current.find((t) => t.id === id);
  const putTask = (task) => setTasks((all) => all.map((t) => (t.id === task.id ? withCounts(task) : t)));
  const swapTask = (oldId, task) => setTasks((all) => all.map((t) => (t.id === oldId ? withCounts(task) : t)));
  const dropTask = (id) => setTasks((all) => all.filter((t) => t.id !== id));

  const load = useCallback(async () => {
    setStatus('loading');
    try {
      const [me, taskList, subjectList] = await Promise.all([api.me(), api.listTasks(), api.listSubjects()]);
      setUser(me);
      setTasks(taskList);
      setSubjects(subjectList);
      setStatus('ready');
    } catch (err) {
      setError(errorMessage(err));
      setStatus('failed');
    }
  }, []);

  /** FR-03. Returns the temporary task at once; the server copy replaces it when it arrives. */
  const createTask = useCallback(
    (fields, stepTexts, importId = null) => {
      const id = nextTempId();
      const now = new Date().toISOString();
      const temp = withCounts({
        id,
        ...applyPatch({}, { ...fields }, subjectsRef.current),
        status: fields.status ?? 'todo',
        done_at: fields.status === 'done' ? now : null,
        source: 'manual',
        steps: stepTexts.map((text, i) => ({ id: nextTempId(), text, done: false, position: i })),
        created_at: now,
        updated_at: now,
      });
      setTasks((all) => [temp, ...all]);
      api
        .createTask({ ...fields, steps: stepTexts, ...(importId ? { import_id: importId } : {}) })
        .then((saved) => swapTask(id, saved))
        .catch((err) => {
          dropTask(id);
          if (importId && err instanceof ApiError && err.status === 409) setError(strings.importHandled);
          else fail(err);
        });
      return temp;
    },
    [fail],
  );

  /** FR-04 / FR-05: change some fields; status 'done' records done_at. */
  const updateTask = useCallback(
    async (id, patch) => {
      const before = findTask(id);
      if (!before) return;
      putTask(applyPatch(before, patch, subjectsRef.current));
      try {
        putTask(await api.updateTask(id, patch));
      } catch (err) {
        putTask(before);
        fail(err);
      }
    },
    [fail],
  );

  /** Save the Edit Task form: fields plus a list of steps ({ id?, text, done? }). */
  const saveTaskEdits = useCallback(
    async (id, fields, draftSteps) => {
      const before = findTask(id);
      if (!before) return;
      const optimisticSteps = draftSteps.map((s, i) => ({
        id: s.id ?? nextTempId(),
        text: s.text,
        done: s.done ?? false,
        position: i,
      }));
      putTask({ ...applyPatch(before, fields, subjectsRef.current), steps: optimisticSteps });
      try {
        await api.updateTask(id, fields);
        const kept = new Set(draftSteps.filter((s) => s.id).map((s) => s.id));
        for (const old of before.steps) {
          if (!kept.has(old.id)) await api.deleteStep(old.id);
        }
        for (const s of draftSteps) {
          const old = s.id && before.steps.find((o) => o.id === s.id);
          if (old && old.text !== s.text) await api.updateStep(s.id, { text: s.text });
          if (!s.id) await api.addStep(id, s.text);
        }
        putTask(await api.getTask(id));
      } catch (err) {
        fail(err);
        // Some changes may have been saved: show what the server actually has.
        api.getTask(id).then(putTask, () => putTask(before));
      }
    },
    [fail],
  );

  /** FR-04 (the screen asks for confirmation first). */
  const deleteTask = useCallback(
    async (id) => {
      const before = findTask(id);
      if (!before) return;
      dropTask(id);
      try {
        await api.deleteTask(id);
      } catch (err) {
        setTasks((all) => [before, ...all]);
        fail(err);
      }
    },
    [fail],
  );

  /** FR-06: tick or untick a step. */
  const toggleStep = useCallback(
    async (taskId, stepId, done) => {
      const before = findTask(taskId);
      if (!before) return;
      putTask({ ...before, steps: before.steps.map((s) => (s.id === stepId ? { ...s, done } : s)) });
      try {
        await api.updateStep(stepId, { done });
      } catch (err) {
        putTask(before);
        fail(err);
      }
    },
    [fail],
  );

  /** FR-07. Not optimistic: a new subject needs its real id before a task can use it.
   *  Throws ApiError (409 = duplicate name) so the sheet can explain. */
  const addSubject = useCallback(async (name) => {
    const subject = await api.addSubject(name);
    setSubjects((all) => [...all, subject].sort((a, b) => a.name.localeCompare(b.name)));
    return subject;
  }, []);

  /** FR-07: the subject's tasks show "No subject". */
  const deleteSubject = useCallback(
    async (id) => {
      const subjectsBefore = subjectsRef.current;
      const tasksBefore = tasksRef.current;
      setSubjects((all) => all.filter((s) => s.id !== id));
      setTasks((all) => all.map((t) => (t.subject?.id === id ? { ...t, subject: null } : t)));
      try {
        await api.deleteSubject(id);
      } catch (err) {
        setSubjects(subjectsBefore);
        setTasks(tasksBefore);
        fail(err);
      }
    },
    [fail],
  );

  const value = useMemo(
    () => ({
      status,
      user,
      timeZone: user?.timezone ?? 'Asia/Phnom_Penh',
      tasks,
      subjects,
      error,
      clearError: () => setError(null),
      load,
      createTask,
      updateTask,
      saveTaskEdits,
      deleteTask,
      toggleStep,
      addSubject,
      deleteSubject,
    }),
    [status, user, tasks, subjects, error, load, createTask, updateTask, saveTaskEdits, deleteTask, toggleStep, addSubject, deleteSubject],
  );

  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}

export function useStore() {
  const store = useContext(StoreContext);
  if (!store) throw new Error('useStore must be used inside <StoreProvider>');
  return store;
}
