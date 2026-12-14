import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { setInitData } from './api';
import App from './App';
import { StoreProvider } from './store';
import { strings } from './strings';
import { initTelegram } from './telegram';
import './styles.css';

const root = createRoot(document.getElementById('root'));

let session = null;
try {
  session = initTelegram();
} catch (err) {
  console.error('Telegram SDK failed to start', err);
}

if (!session) {
  root.render(<p className="center-message">{strings.openInTelegram}</p>);
} else {
  setInitData(session.initData);
  root.render(
    <StrictMode>
      <StoreProvider>
        <App mocked={session.mocked} startParam={session.startParam} />
      </StoreProvider>
    </StrictMode>,
  );
}
