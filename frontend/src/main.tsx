import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

// T007 — tokens first, then global. `global.css` consumes the custom properties
// `tokens.css` declares, and this is the only place that order is established.
import '@/styles/tokens.css';
import '@/styles/global.css';

import { App } from '@/App';
import { applyPreferences } from '@/services/preferences';

// T038 — re-apply from the tested implementation.
//
// `index.html` already set both attributes before first paint, and had to: nothing from
// the module system exists that early. This call is what makes that duplication safe. The
// inline copy governs one frame; from here the module that `preferences.test.ts` covers is
// the authority, so a drift between the two costs a frame rather than a wrong interface.
//
// Before `createRoot`, so the attributes are settled before React's first commit reads any
// custom property they re-point.
applyPreferences();

const container = document.getElementById('root');
if (!container) throw new Error('#root is missing from index.html');

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
