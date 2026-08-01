import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from '@/App';

// Tokens before global: `global.css` resolves `var(--…)` declared here, and the cascade
// reads in import order. Swapping these leaves every base element unstyled.
import '@/styles/tokens.css';
import '@/styles/global.css';

const container = document.getElementById('root');
if (!container) throw new Error('#root is missing from index.html');

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
