// Inline error message at the top of the screen (the UI rules allow no toasts).
import { useStore } from '../store';
import { strings } from '../strings';

export default function ErrorBanner() {
  const { error, clearError } = useStore();
  if (!error) return null;
  return (
    <div className="error-banner" role="alert">
      <span>{error}</span>
      <button className="link-button" onClick={clearError}>
        {strings.dismiss}
      </button>
    </div>
  );
}
