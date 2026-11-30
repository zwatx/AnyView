import React from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/geist-sans/400.css';
import '@fontsource/geist-sans/500.css';
import '@fontsource/geist-sans/600.css';
import '@fontsource/geist-mono/400.css';
import '@fontsource/geist-mono/500.css';
import '@fontsource/geist-mono/600.css';
import './styles.css';
import './replay-transport.css';
import App from './App.jsx';
import { getInitialDensity, getInitialTheme } from './appearance.js';

// Resolve token values before React mounts so persisted appearance never
// flashes through the browser defaults.
document.documentElement.dataset.theme ||= getInitialTheme();
document.documentElement.dataset.density ||= getInitialDensity();

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
