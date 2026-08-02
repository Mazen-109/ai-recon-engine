import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

// T007 — tokens first, then global. `global.css` consumes the custom properties
// `tokens.css` declares, and this is the only place that order is established.
import '@/styles/tokens.css';
import '@/styles/global.css';

import { App } from '@/App';

const container = document.getElementById('root');
if (!container) throw new Error('#root is missing from index.html');

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
