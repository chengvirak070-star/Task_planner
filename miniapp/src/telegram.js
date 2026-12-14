// Telegram SDK setup: theme, back button, and the signed initData used to sign in.
import {
  backButton,
  init,
  isTMA,
  miniApp,
  mockTelegramEnv,
  retrieveLaunchParams,
  retrieveRawInitData,
  themeParams,
} from '@telegram-apps/sdk';

/** Dev only: lets `npm run dev` work in a normal browser, with initData signed by the backend script. */
function mockForDev() {
  mockTelegramEnv({
    launchParams: {
      tgWebAppData: import.meta.env.VITE_DEV_INIT_DATA ?? '',
      tgWebAppVersion: '8.0',
      tgWebAppPlatform: 'tdesktop',
      tgWebAppThemeParams: {
        bg_color: '#ffffff',
        text_color: '#111827',
        hint_color: '#6b7280',
        link_color: '#2563eb',
        button_color: '#2563eb',
        button_text_color: '#ffffff',
        secondary_bg_color: '#f3f4f6',
        section_bg_color: '#ffffff',
        section_separator_color: '#e5e7eb',
        destructive_text_color: '#dc2626',
      },
    },
  });
}

/** A real Telegram client: native webview, Telegram Web iframe, or fresh launch params in the URL.
 *  (isTMA() alone can't tell: after a mocked dev load it also trusts the saved session data.) */
function inRealTelegram() {
  return 'TelegramWebviewProxy' in window || window.parent !== window || location.hash.includes('tgWebAppData');
}

/**
 * Returns { initData, startParam, mocked }, or null when the page is opened
 * outside Telegram in production. `mocked` is true in a dev browser.
 */
export function initTelegram() {
  let mocked = false;
  if (import.meta.env.DEV && !inRealTelegram()) {
    mockForDev();
    mocked = true;
  } else if (!isTMA()) {
    return null;
  }
  init();
  backButton.mount.ifAvailable();
  themeParams.mountSync.ifAvailable();
  themeParams.bindCssVars.ifAvailable();
  miniApp.mountSync.ifAvailable();
  miniApp.bindCssVars.ifAvailable();
  miniApp.ready.ifAvailable();

  // t.me links set tgWebAppStartParam; the bot's Edit button passes ?startapp= in the URL.
  const startParam =
    retrieveLaunchParams().tgWebAppStartParam ?? new URLSearchParams(location.search).get('startapp');
  return { initData: retrieveRawInitData() ?? '', startParam, mocked };
}

/** Show Telegram's native back button while `onBack` is set. Returns a cleanup function. */
export function bindBackButton(onBack) {
  if (!onBack || !backButton.isMounted()) {
    backButton.hide.ifAvailable();
    return () => {};
  }
  backButton.show.ifAvailable();
  backButton.onClick.ifAvailable(onBack);
  return () => {
    backButton.offClick.ifAvailable(onBack);
  };
}
