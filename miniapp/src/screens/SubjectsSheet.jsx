// Manage Subjects (screen 3): bottom sheet with the list, a delete button on each, and an add field.
import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api';
import { useStore } from '../store';
import { strings } from '../strings';

export default function SubjectsSheet({ focusAdd, onAdded, onClose }) {
  const { subjects, addSubject, deleteSubject } = useStore();
  const [name, setName] = useState('');
  const [problem, setProblem] = useState(null);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef(null);

  useEffect(() => {
    if (focusAdd) inputRef.current?.focus();
  }, [focusAdd]);

  const submit = async (e) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setProblem(null);
    try {
      const subject = await addSubject(trimmed);
      setName('');
      onAdded?.(subject);
    } catch (err) {
      setProblem(err instanceof ApiError && err.status === 409 ? strings.subjectExists : strings.errorGeneric);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="overlay sheet-overlay" onClick={onClose}>
      <section
        className="sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="subjects-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="section-head">
          <h2 id="subjects-title">{strings.subjects}</h2>
          <button className="link-button" onClick={onClose}>
            {strings.done}
          </button>
        </div>

        {subjects.length === 0 ? (
          <p className="hint">{strings.noSubjectsYet}</p>
        ) : (
          <ul className="subject-list">
            {subjects.map((s) => (
              <li key={s.id} className="subject-row">
                <span>{s.name}</span>
                <button
                  className="icon-button"
                  aria-label={strings.deleteSubject(s.name)}
                  onClick={() => deleteSubject(s.id)}
                >
                  ✕
                </button>
              </li>
            ))}
          </ul>
        )}

        <form className="add-row" onSubmit={submit}>
          <input
            ref={inputRef}
            className="input"
            placeholder={strings.subjectPlaceholder}
            aria-label={strings.subjectPlaceholder}
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <button className="btn btn-secondary" type="submit" disabled={!name.trim() || busy}>
            {strings.add}
          </button>
        </form>
        {problem && <p className="field-error">{problem}</p>}
      </section>
    </div>
  );
}
