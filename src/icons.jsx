// src/icons.jsx — inline SVG icon set
// usage: <Icon name="search" size={14} />

const ICONS = {
  search:    <path d="M11 11l4 4M7 12.5a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11Z"/>,
  spaces:    <g><rect x="2.5" y="2.5" width="4.5" height="4.5" rx="0.8"/><rect x="9" y="2.5" width="4.5" height="4.5" rx="0.8"/><rect x="2.5" y="9" width="4.5" height="4.5" rx="0.8"/><rect x="9" y="9" width="4.5" height="4.5" rx="0.8"/></g>,
  home:      <path d="M2.5 7L8 2.5 13.5 7v6a.5.5 0 0 1-.5.5h-3v-4h-4v4H3a.5.5 0 0 1-.5-.5V7Z"/>,
  events:    <g><rect x="2" y="3" width="12" height="10.5" rx="1"/><path d="M2 6.5h12M5 1.5v3M11 1.5v3"/></g>,
  match:     <g><rect x="2" y="3.5" width="12" height="9" rx="1"/><path d="M8 3.5v9M5 6v4M11 6v4"/></g>,
  team:      <g><circle cx="6" cy="6.5" r="2"/><circle cx="11" cy="7" r="1.5"/><path d="M2.5 13c0-2 1.5-3 3.5-3s3.5 1 3.5 3M10 13c0-1.5 1-2.5 2-2.5s2 1 2 2.5"/></g>,
  job:       <g><rect x="2" y="3" width="12" height="10" rx="1"/><path d="M2 6h12M5 9.5h2M5 11h4"/></g>,
  upload:    <path d="M8 11V3M5 6l3-3 3 3M3 12.5h10"/>,
  link:      <path d="M6.5 9.5L9.5 6.5M5.7 11.4l-.7.7a2.5 2.5 0 0 1-3.5-3.5l2-2a2.5 2.5 0 0 1 3.5 0M10.3 4.6l.7-.7a2.5 2.5 0 0 1 3.5 3.5l-2 2a2.5 2.5 0 0 1-3.5 0"/>,
  calibrate: <g><rect x="2.5" y="2.5" width="11" height="11" rx="1"/><circle cx="5" cy="5" r="1.2"/><circle cx="11" cy="5" r="1.2"/><circle cx="5" cy="11" r="1.2"/><circle cx="11" cy="11" r="1.2"/></g>,
  topdown:   <g><rect x="2" y="3" width="12" height="10" rx="1"/><path d="M2 8h12M8 3v10"/></g>,
  heatmap:   <g><rect x="2" y="2.5" width="11" height="11" rx="1"/><path d="M2 5.7h11M2 8.5h11M2 11.3h11M4.7 2.5v11M7.7 2.5v11M10.7 2.5v11"/></g>,
  splitview: <g><rect x="2" y="3" width="5" height="10" rx="1"/><rect x="9" y="3" width="5" height="10" rx="1"/><path d="M4 6h1M4 8h1M11 6h1M11 8h1M11 10h1"/></g>,
  widetable: <g><rect x="2" y="3" width="12" height="10" rx="1"/><path d="M2 6h12M2 9h12M6 3v10M10 3v10"/></g>,
  bot:       <g><rect x="3" y="5" width="10" height="8" rx="1.5"/><path d="M6 8.5v1M10 8.5v1M8 5V3M6.5 13v1M9.5 13v1"/></g>,
  settings:  <g><circle cx="8" cy="8" r="2"/><path d="M8 1.5v2M8 12.5v2M14.5 8h-2M3.5 8h-2M12.6 3.4l-1.4 1.4M4.8 11.2l-1.4 1.4M12.6 12.6l-1.4-1.4M4.8 4.8L3.4 3.4"/></g>,
  play:      <path d="M5 3l8 5-8 5V3Z" fill="currentColor"/>,
  pause:     <g fill="currentColor" stroke="none"><rect x="4" y="3" width="3" height="10"/><rect x="9" y="3" width="3" height="10"/></g>,
  rewind:    <path d="M8 3v10L3 8l5-5ZM13 3v10l-5-5 5-5Z" fill="currentColor" stroke="none"/>,
  ff:        <path d="M3 3l5 5-5 5V3ZM8 3l5 5-5 5V3Z" fill="currentColor" stroke="none"/>,
  chevu:     <path d="M3.5 10l4.5-4.5 4.5 4.5"/>,
  chevr:     <path d="M6 3l4 5-4 5"/>,
  plus:      <path d="M8 3v10M3 8h10"/>,
  check:     <path d="M3 8l3 3 7-7"/>,
  x:         <path d="M3.5 3.5l9 9M12.5 3.5l-9 9"/>,
  filter:    <path d="M2 3.5h12L9.5 9v4l-3-1V9L2 3.5Z"/>,
  sort:      <path d="M5 3v10M3 5l2-2 2 2M11 3v10M9 11l2 2 2-2"/>,
  download:  <path d="M8 2.5v8M5 8l3 2.5 3-2.5M3 13.5h10"/>,
  trash:     <g><path d="M3 4.5h10M5.5 4.5V3a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v1.5M4 4.5l.7 8.4a1 1 0 0 0 1 .9h4.6a1 1 0 0 0 1-.9L12 4.5"/></g>,
  more:      <g fill="currentColor" stroke="none"><circle cx="3.5" cy="8" r="1.2"/><circle cx="8" cy="8" r="1.2"/><circle cx="12.5" cy="8" r="1.2"/></g>,
  copy:      <g><rect x="5" y="5" width="8.5" height="8.5" rx="1"/><path d="M2.5 10V3.5a1 1 0 0 1 1-1H10"/></g>,
  edit:      <path d="M2.5 13.5h11M3 10.5l7.5-7.5 3 3-7.5 7.5H3v-3Z"/>,
  open:      <path d="M9 2.5h4.5V7M13.5 2.5L7.5 8.5M7 3.5H3.5A1 1 0 0 0 2.5 4.5v8a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V9"/>,
  warn:      <g><path d="M8 2L1.5 13.5h13L8 2Z"/><path d="M8 6.5v3.5M8 12v0.3"/></g>,
  info:      <g><circle cx="8" cy="8" r="6"/><path d="M8 7v4M8 5v0.3"/></g>,
  reload:    <path d="M13.5 8a5.5 5.5 0 1 1-1.6-3.9M13.5 2v3h-3"/>,
  pause_sm:  <g fill="currentColor" stroke="none"><rect x="5" y="3" width="2" height="10"/><rect x="9" y="3" width="2" height="10"/></g>,
  eyeoff:    <path d="M2 2l12 12M3 5.5c-.8.9-1.5 2.5-1.5 2.5s2.5 5 6.5 5c1.4 0 2.6-.5 3.6-1.2M6 3.6A6.5 6.5 0 0 1 8 3.5c4 0 6.5 5 6.5 5s-.6 1.2-1.7 2.4M6.4 6.4a2 2 0 0 0 2.6 2.6"/>,
  arrow_r:   <path d="M3 8h10M9 4l4 4-4 4"/>,
  star:      <path d="M8 1.8l1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.6l-3.8 2 .7-4.3-3.1-3 4.3-.6L8 1.8Z"/>,
  starfill:  <path d="M8 1.8l1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.6l-3.8 2 .7-4.3-3.1-3 4.3-.6L8 1.8Z" fill="currentColor"/>,
};

export function Icon({ name, size = 14, style, className, strokeWidth = 1.3 }) {
  const node = ICONS[name];
  if (!node) return null;
  return (
    <svg width={size} height={size} viewBox="0 0 16 16"
         fill="none" stroke="currentColor"
         strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round"
         className={className} style={style} aria-hidden="true">
      {node}
    </svg>
  );
}
