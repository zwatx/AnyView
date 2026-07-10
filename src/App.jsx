import React from 'react';
import { BrowserRouter, useLocation, useNavigate } from 'react-router';
import { Toaster, toast } from 'sonner';
import { AnimatePresence, motion } from 'framer-motion';


// ===== icons.jsx =====
// src/icons.jsx — inline SVG icon set
// usage: <Icon name="search" size={14} />

const ICONS = {
  search:    <path d="M11 11l4 4M7 12.5a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11Z"/>,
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
  chev:      <path d="M6 3l4 5-4 5"/>,
  chevd:     <path d="M3 6l5 4 5-4"/>,
  chevu:     <path d="M3 10l5-4 5 4"/>,
  chevl:     <path d="M10 3l-4 5 4 5"/>,
  chevr:     <path d="M6 3l4 5-4 5"/>,
  plus:      <path d="M8 3v10M3 8h10"/>,
  check:     <path d="M3 8l3 3 7-7"/>,
  x:         <path d="M3.5 3.5l9 9M12.5 3.5l-9 9"/>,
  filter:    <path d="M2 3.5h12L9.5 9v4l-3-1V9L2 3.5Z"/>,
  sort:      <path d="M5 3v10M3 5l2-2 2 2M11 3v10M9 11l2 2 2-2"/>,
  cal:       <g><rect x="2" y="3" width="12" height="10" rx="1"/><path d="M2 6h12M5 1.5v3M11 1.5v3"/></g>,
  clock:     <g><circle cx="8" cy="8" r="6"/><path d="M8 4.5V8l2.5 1.5"/></g>,
  download:  <path d="M8 2.5v8M5 8l3 2.5 3-2.5M3 13.5h10"/>,
  trash:     <g><path d="M3 4.5h10M5.5 4.5V3a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v1.5M4 4.5l.7 8.4a1 1 0 0 0 1 .9h4.6a1 1 0 0 0 1-.9L12 4.5"/></g>,
  more:      <g fill="currentColor" stroke="none"><circle cx="3.5" cy="8" r="1.2"/><circle cx="8" cy="8" r="1.2"/><circle cx="12.5" cy="8" r="1.2"/></g>,
  copy:      <g><rect x="5" y="5" width="8.5" height="8.5" rx="1"/><path d="M2.5 10V3.5a1 1 0 0 1 1-1H10"/></g>,
  edit:      <path d="M2.5 13.5h11M3 10.5l7.5-7.5 3 3-7.5 7.5H3v-3Z"/>,
  open:      <path d="M9 2.5h4.5V7M13.5 2.5L7.5 8.5M7 3.5H3.5A1 1 0 0 0 2.5 4.5v8a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V9"/>,
  dot:       <circle cx="8" cy="8" r="2.5" fill="currentColor" stroke="none"/>,
  warn:      <g><path d="M8 2L1.5 13.5h13L8 2Z"/><path d="M8 6.5v3.5M8 12v0.3"/></g>,
  info:      <g><circle cx="8" cy="8" r="6"/><path d="M8 7v4M8 5v0.3"/></g>,
  reload:    <path d="M13.5 8a5.5 5.5 0 1 1-1.6-3.9M13.5 2v3h-3"/>,
  pause_sm:  <g fill="currentColor" stroke="none"><rect x="5" y="3" width="2" height="10"/><rect x="9" y="3" width="2" height="10"/></g>,
  bbox:      <g><rect x="2.5" y="2.5" width="11" height="11"/><path d="M2.5 2.5l3 3M13.5 2.5l-3 3M2.5 13.5l3-3M13.5 13.5l-3-3"/></g>,
  trail:     <path d="M2 12c2-5 4 0 6-3s4 2 6-2"/>,
  flag:      <path d="M3.5 14V2.5h7l-1 3 1 3H3.5"/>,
  eye:       <g><path d="M1.5 8s2.5-5 6.5-5 6.5 5 6.5 5-2.5 5-6.5 5-6.5-5-6.5-5Z"/><circle cx="8" cy="8" r="2"/></g>,
  eyeoff:    <path d="M2 2l12 12M3 5.5c-.8.9-1.5 2.5-1.5 2.5s2.5 5 6.5 5c1.4 0 2.6-.5 3.6-1.2M6 3.6A6.5 6.5 0 0 1 8 3.5c4 0 6.5 5 6.5 5s-.6 1.2-1.7 2.4M6.4 6.4a2 2 0 0 0 2.6 2.6"/>,
  zone:      <g><rect x="2" y="3" width="12" height="10" rx="1" strokeDasharray="2 2"/><path d="M2 2l12 12" opacity="0.5"/></g>,
  cmd:       <g><rect x="2" y="2" width="5" height="5" rx="1.5"/><rect x="9" y="2" width="5" height="5" rx="1.5"/><rect x="2" y="9" width="5" height="5" rx="1.5"/><rect x="9" y="9" width="5" height="5" rx="1.5"/></g>,
  spinner:   <path d="M8 1.5a6.5 6.5 0 1 1-6.5 6.5" />,
  arrow_r:   <path d="M3 8h10M9 4l4 4-4 4"/>,
  arrow_l:   <path d="M13 8H3M7 4L3 8l4 4"/>,
  status_q:  <g><circle cx="8" cy="8" r="6"/><path d="M8 5v3.5M8 11v0.3"/></g>,
  status_r:  <g><circle cx="8" cy="8" r="6"/><path d="M8 4.5l1.7 2.8L13 8l-2.4 2 .6 3-3.2-1.6L5 13l.6-3L3 8l3.3-.7L8 4.5Z" fill="currentColor" stroke="none"/></g>,
  status_ok: <g><circle cx="8" cy="8" r="6"/><path d="M5 8l2 2 4-4"/></g>,
  status_x:  <g><circle cx="8" cy="8" r="6"/><path d="M5.5 5.5l5 5M10.5 5.5l-5 5"/></g>,
};


const LOCAL_RF_DETR_SMALL_ID = "rfdetr-small-local";
const LOCAL_RF_DETR_LARGE_ID = "rfdetr-large-local";
const MODEL_OPTIONS = [
  { id: "roboflow-local", label: "Roboflow vigil-dataset-26s5n/7 (local video pipeline)", help: "Runs locally with Roboflow InferencePipeline using ROBOFLOW_API_KEY" },
  { id: LOCAL_RF_DETR_SMALL_ID, label: "RF-DETR Small (local .pth, Apple Silicon)", help: "Uses checkpoint_best_total.pth with MPS/float16 optimization when available" },
  { id: LOCAL_RF_DETR_LARGE_ID, label: "RF-DETR Large (local .pth, Apple Silicon)", help: "Uses a local large checkpoint with MPS/float16 optimization when available" },
  { id: "yolo11m", label: "YOLO11m (local ONNX)", help: "Uses server/best.onnx through ONNX Runtime" },
];

function modelHelp(modelId) {
  return MODEL_OPTIONS.find((model) => model.id === modelId)?.help || "Runs locally with configured server defaults";
}

function Icon({ name, size = 14, style, className, strokeWidth = 1.3 }) {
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

window.Icon = Icon;

const copyIconVariants = {
  hidden: { opacity: 0, scale: 0.5 },
  visible: { opacity: 1, scale: 1 },
};

async function writeClipboardText(text) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }

  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  textarea.style.pointerEvents = "none";
  document.body.appendChild(textarea);
  textarea.select();
  const copied = document.execCommand("copy");
  document.body.removeChild(textarea);
  if (!copied) throw new Error("Clipboard copy failed");
}

function CopyButton({ getText, className = "btn sm ghost", iconSize = 11, title, disabled }) {
  const [copied, setCopied] = React.useState(false);
  const resetTimerRef = React.useRef(null);

  React.useEffect(() => () => window.clearTimeout(resetTimerRef.current), []);

  const copy = async () => {
    if (disabled) return;
    window.clearTimeout(resetTimerRef.current);
    setCopied(true);
    try {
      const text = typeof getText === "function" ? getText() : getText;
      await writeClipboardText(String(text ?? ""));
      resetTimerRef.current = window.setTimeout(() => setCopied(false), 1400);
    } catch (error) {
      setCopied(false);
      console.error("Copy failed", error);
    }
  };

  return (
    <button className={className} onClick={copy} aria-label={title || "Copy"} title={title} disabled={disabled}>
      <span className="copy-icon-slot" aria-hidden="true">
        <AnimatePresence mode="wait" initial={false}>
          {copied ? (
            <motion.span
              key="checkmark"
              variants={copyIconVariants}
              initial="hidden"
              animate="visible"
              exit="hidden"
              transition={{ duration: 0.14, ease: "easeOut" }}
            >
              <Icon name="check" size={iconSize}/>
            </motion.span>
          ) : (
            <motion.span
              key="copy"
              variants={copyIconVariants}
              initial="hidden"
              animate="visible"
              exit="hidden"
              transition={{ duration: 0.14, ease: "easeOut" }}
            >
              <Icon name="copy" size={iconSize}/>
            </motion.span>
          )}
        </AnimatePresence>
      </span>
    </button>
  );
}


// ===== tweaks-panel.jsx =====

// tweaks-panel.jsx
// Reusable Tweaks shell + form-control helpers.
//
// Owns the host protocol (listens for __activate_edit_mode / __deactivate_edit_mode,
// posts __edit_mode_available / __edit_mode_set_keys / __edit_mode_dismissed) so
// individual prototypes don't re-roll it. Ships a consistent set of controls so you
// don't hand-draw <input type="range">, segmented radios, steppers, etc.
//
// Usage (in an HTML file that loads React + Babel):
//
//   const TWEAK_DEFAULTS = /*EDITMODE-BEGIN*/{
//     "primaryColor": "#D97757",
//     "palette": ["#D97757", "#29261b", "#f6f4ef"],
//     "fontSize": 16,
//     "density": "regular",
//     "dark": false
//   }/*EDITMODE-END*/;
//
//   function App() {
//     const [t, setTweak] = useTweaks(TWEAK_DEFAULTS);
//     return (
//       <div style={{ fontSize: t.fontSize, color: t.primaryColor }}>
//         Hello
//         <TweaksPanel>
//           <TweakSection label="Typography" />
//           <TweakSlider label="Font size" value={t.fontSize} min={10} max={32} unit="px"
//                        onChange={(v) => setTweak('fontSize', v)} />
//           <TweakRadio  label="Density" value={t.density}
//                        options={['compact', 'regular', 'comfy']}
//                        onChange={(v) => setTweak('density', v)} />
//           <TweakSection label="Theme" />
//           <TweakColor  label="Primary" value={t.primaryColor}
//                        options={['#D97757', '#2A6FDB', '#1F8A5B', '#7A5AE0']}
//                        onChange={(v) => setTweak('primaryColor', v)} />
//           <TweakColor  label="Palette" value={t.palette}
//                        options={[['#D97757', '#29261b', '#f6f4ef'],
//                                  ['#475569', '#0f172a', '#f1f5f9']]}
//                        onChange={(v) => setTweak('palette', v)} />
//           <TweakToggle label="Dark mode" value={t.dark}
//                        onChange={(v) => setTweak('dark', v)} />
//         </TweaksPanel>
//       </div>
//     );
//   }
//
// ─────────────────────────────────────────────────────────────────────────────

const __TWEAKS_STYLE = `
  .twk-panel{position:fixed;right:16px;bottom:16px;z-index:2147483646;width:280px;
    max-height:calc(100vh - 32px);display:flex;flex-direction:column;
    transform:scale(var(--dc-inv-zoom,1));transform-origin:bottom right;
    background:rgba(250,249,247,.78);color:#29261b;
    -webkit-backdrop-filter:blur(24px) saturate(160%);backdrop-filter:blur(24px) saturate(160%);
    border:.5px solid rgba(255,255,255,.6);border-radius:14px;
    box-shadow:0 1px 0 rgba(255,255,255,.5) inset,0 12px 40px rgba(0,0,0,.18);
    font:11.5px/1.4 ui-sans-serif,system-ui,-apple-system,sans-serif;overflow:hidden}
  .twk-hd{display:flex;align-items:center;justify-content:space-between;
    padding:10px 8px 10px 14px;cursor:move;user-select:none}
  .twk-hd b{font-size:12px;font-weight:600;letter-spacing:.01em}
  .twk-x{appearance:none;border:0;background:transparent;color:rgba(41,38,27,.55);
    width:22px;height:22px;border-radius:6px;cursor:default;font-size:13px;line-height:1}
  .twk-x:hover{background:rgba(0,0,0,.06);color:#29261b}
  .twk-body{padding:2px 14px 14px;display:flex;flex-direction:column;gap:10px;
    overflow-y:auto;overflow-x:hidden;min-height:0;
    scrollbar-width:thin;scrollbar-color:rgba(0,0,0,.15) transparent}
  .twk-body::-webkit-scrollbar{width:8px}
  .twk-body::-webkit-scrollbar-track{background:transparent;margin:2px}
  .twk-body::-webkit-scrollbar-thumb{background:rgba(0,0,0,.15);border-radius:4px;
    border:2px solid transparent;background-clip:content-box}
  .twk-body::-webkit-scrollbar-thumb:hover{background:rgba(0,0,0,.25);
    border:2px solid transparent;background-clip:content-box}
  .twk-row{display:flex;flex-direction:column;gap:5px}
  .twk-row-h{flex-direction:row;align-items:center;justify-content:space-between;gap:10px}
  .twk-lbl{display:flex;justify-content:space-between;align-items:baseline;
    color:rgba(41,38,27,.72)}
  .twk-lbl>span:first-child{font-weight:500}
  .twk-val{color:rgba(41,38,27,.5);font-variant-numeric:tabular-nums}

  .twk-sect{font-size:10px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;
    color:rgba(41,38,27,.45);padding:10px 0 0}
  .twk-sect:first-child{padding-top:0}

  .twk-field{appearance:none;box-sizing:border-box;width:100%;min-width:0;height:26px;padding:0 8px;
    border:.5px solid rgba(0,0,0,.1);border-radius:7px;
    background:rgba(255,255,255,.6);color:inherit;font:inherit;outline:none}
  .twk-field:focus{border-color:rgba(0,0,0,.25);background:rgba(255,255,255,.85)}
  select.twk-field{padding-right:22px;
    background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='10' height='6' viewBox='0 0 10 6'><path fill='rgba(0,0,0,.5)' d='M0 0h10L5 6z'/></svg>");
    background-repeat:no-repeat;background-position:right 8px center}

  .twk-slider{appearance:none;-webkit-appearance:none;width:100%;height:4px;margin:6px 0;
    border-radius:999px;background:rgba(0,0,0,.12);outline:none}
  .twk-slider::-webkit-slider-thumb{-webkit-appearance:none;appearance:none;
    width:14px;height:14px;border-radius:50%;background:#fff;
    border:.5px solid rgba(0,0,0,.12);box-shadow:0 1px 3px rgba(0,0,0,.2);cursor:default}
  .twk-slider::-moz-range-thumb{width:14px;height:14px;border-radius:50%;
    background:#fff;border:.5px solid rgba(0,0,0,.12);box-shadow:0 1px 3px rgba(0,0,0,.2);cursor:default}

  .twk-seg{position:relative;display:flex;padding:2px;border-radius:8px;
    background:rgba(0,0,0,.06);user-select:none}
  .twk-seg-thumb{position:absolute;top:2px;bottom:2px;border-radius:6px;
    background:rgba(255,255,255,.9);box-shadow:0 1px 2px rgba(0,0,0,.12);
    transition:left .15s cubic-bezier(.3,.7,.4,1),width .15s}
  .twk-seg.dragging .twk-seg-thumb{transition:none}
  .twk-seg button{appearance:none;position:relative;z-index:1;flex:1;border:0;
    background:transparent;color:inherit;font:inherit;font-weight:500;min-height:22px;
    border-radius:6px;cursor:default;padding:4px 6px;line-height:1.2;
    overflow-wrap:anywhere}

  .twk-toggle{position:relative;width:32px;height:18px;border:0;border-radius:999px;
    background:rgba(0,0,0,.15);transition:background .15s;cursor:default;padding:0}
  .twk-toggle[data-on="1"]{background:#34c759}
  .twk-toggle i{position:absolute;top:2px;left:2px;width:14px;height:14px;border-radius:50%;
    background:#fff;box-shadow:0 1px 2px rgba(0,0,0,.25);transition:transform .15s}
  .twk-toggle[data-on="1"] i{transform:translateX(14px)}

  .twk-num{display:flex;align-items:center;box-sizing:border-box;min-width:0;height:26px;padding:0 0 0 8px;
    border:.5px solid rgba(0,0,0,.1);border-radius:7px;background:rgba(255,255,255,.6)}
  .twk-num-lbl{font-weight:500;color:rgba(41,38,27,.6);cursor:ew-resize;
    user-select:none;padding-right:8px}
  .twk-num input{flex:1;min-width:0;height:100%;border:0;background:transparent;
    font:inherit;font-variant-numeric:tabular-nums;text-align:right;padding:0 8px 0 0;
    outline:none;color:inherit;-moz-appearance:textfield}
  .twk-num input::-webkit-inner-spin-button,.twk-num input::-webkit-outer-spin-button{
    -webkit-appearance:none;margin:0}
  .twk-num-unit{padding-right:8px;color:rgba(41,38,27,.45)}

  .twk-btn{appearance:none;height:26px;padding:0 12px;border:0;border-radius:7px;
    background:rgba(0,0,0,.78);color:#fff;font:inherit;font-weight:500;cursor:default}
  .twk-btn:hover{background:rgba(0,0,0,.88)}
  .twk-btn.secondary{background:rgba(0,0,0,.06);color:inherit}
  .twk-btn.secondary:hover{background:rgba(0,0,0,.1)}

  .twk-swatch{appearance:none;-webkit-appearance:none;width:56px;height:22px;
    border:.5px solid rgba(0,0,0,.1);border-radius:6px;padding:0;cursor:default;
    background:transparent;flex-shrink:0}
  .twk-swatch::-webkit-color-swatch-wrapper{padding:0}
  .twk-swatch::-webkit-color-swatch{border:0;border-radius:5.5px}
  .twk-swatch::-moz-color-swatch{border:0;border-radius:5.5px}

  .twk-chips{display:flex;gap:6px}
  .twk-chip{position:relative;appearance:none;flex:1;min-width:0;height:46px;
    padding:0;border:0;border-radius:6px;overflow:hidden;cursor:default;
    box-shadow:0 0 0 .5px rgba(0,0,0,.12),0 1px 2px rgba(0,0,0,.06);
    transition:transform .12s cubic-bezier(.3,.7,.4,1),box-shadow .12s}
  .twk-chip:hover{transform:translateY(-1px);
    box-shadow:0 0 0 .5px rgba(0,0,0,.18),0 4px 10px rgba(0,0,0,.12)}
  .twk-chip[data-on="1"]{box-shadow:0 0 0 1.5px rgba(0,0,0,.85),
    0 2px 6px rgba(0,0,0,.15)}
  .twk-chip>span{position:absolute;top:0;bottom:0;right:0;width:34%;
    display:flex;flex-direction:column;box-shadow:-1px 0 0 rgba(0,0,0,.1)}
  .twk-chip>span>i{flex:1;box-shadow:0 -1px 0 rgba(0,0,0,.1)}
  .twk-chip>span>i:first-child{box-shadow:none}
  .twk-chip svg{position:absolute;top:6px;left:6px;width:13px;height:13px;
    filter:drop-shadow(0 1px 1px rgba(0,0,0,.3))}
`;

// ── useTweaks ───────────────────────────────────────────────────────────────
// Single source of truth for tweak values. setTweak persists via the host
// (__edit_mode_set_keys → host rewrites the EDITMODE block on disk).
function useTweaks(defaults) {
  const [values, setValues] = React.useState(defaults);
  // Accepts either setTweak('key', value) or setTweak({ key: value, ... }) so a
  // useState-style call doesn't write a "[object Object]" key into the persisted
  // JSON block.
  const setTweak = React.useCallback((keyOrEdits, val) => {
    const edits = typeof keyOrEdits === 'object' && keyOrEdits !== null
      ? keyOrEdits : { [keyOrEdits]: val };
    setValues((prev) => ({ ...prev, ...edits }));
    window.parent.postMessage({ type: '__edit_mode_set_keys', edits }, '*');
    // Same-window signal so in-page listeners (deck-stage rail thumbnails)
    // can react — the parent message only reaches the host, not peers.
    window.dispatchEvent(new CustomEvent('tweakchange', { detail: edits }));
  }, []);
  return [values, setTweak];
}

// ── TweaksPanel ─────────────────────────────────────────────────────────────
// Floating shell. Registers the protocol listener BEFORE announcing
// availability — if the announce ran first, the host's activate could land
// before our handler exists and the toolbar toggle would silently no-op.
// The close button posts __edit_mode_dismissed so the host's toolbar toggle
// flips off in lockstep; the host echoes __deactivate_edit_mode back which
// is what actually hides the panel.
function TweaksPanel({ title = 'Tweaks', noDeckControls = false, children }) {
  const [open, setOpen] = React.useState(false);
  const dragRef = React.useRef(null);
  // Auto-inject a rail toggle when a <deck-stage> is on the page. The
  // toggle drives the deck's per-viewer _railVisible via window message;
  // state is mirrored from the same localStorage key the deck reads so
  // the control reflects reality across reloads. The mechanism is the
  // message — authors who want custom placement can post it directly
  // and pass noDeckControls to suppress this one.
  const hasDeckStage = React.useMemo(
    () => typeof document !== 'undefined' && !!document.querySelector('deck-stage'),
    [],
  );
  // deck-stage enables its rail in connectedCallback, but this panel can
  // mount before that element has upgraded. The initial read catches the
  // common case; the listener covers mounting first. (Older deck-stage.js
  // copies still wait for the host's __omelette_rail_enabled postMessage —
  // same listener handles those.)
  const [railEnabled, setRailEnabled] = React.useState(
    () => hasDeckStage && !!document.querySelector('deck-stage')?._railEnabled,
  );
  React.useEffect(() => {
    if (!hasDeckStage || railEnabled) return undefined;
    const onMsg = (e) => {
      if (e.data && e.data.type === '__omelette_rail_enabled') setRailEnabled(true);
    };
    window.addEventListener('message', onMsg);
    return () => window.removeEventListener('message', onMsg);
  }, [hasDeckStage, railEnabled]);
  const [railVisible, setRailVisible] = React.useState(() => {
    try { return localStorage.getItem('deck-stage.railVisible') !== '0'; } catch (e) { return true; }
  });
  const toggleRail = (on) => {
    setRailVisible(on);
    window.postMessage({ type: '__deck_rail_visible', on }, '*');
  };
  const offsetRef = React.useRef({ x: 16, y: 16 });
  const PAD = 16;

  const clampToViewport = React.useCallback(() => {
    const panel = dragRef.current;
    if (!panel) return;
    const w = panel.offsetWidth, h = panel.offsetHeight;
    const maxRight = Math.max(PAD, window.innerWidth - w - PAD);
    const maxBottom = Math.max(PAD, window.innerHeight - h - PAD);
    offsetRef.current = {
      x: Math.min(maxRight, Math.max(PAD, offsetRef.current.x)),
      y: Math.min(maxBottom, Math.max(PAD, offsetRef.current.y)),
    };
    panel.style.right = offsetRef.current.x + 'px';
    panel.style.bottom = offsetRef.current.y + 'px';
  }, []);

  React.useEffect(() => {
    if (!open) return;
    clampToViewport();
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', clampToViewport);
      return () => window.removeEventListener('resize', clampToViewport);
    }
    const ro = new ResizeObserver(clampToViewport);
    ro.observe(document.documentElement);
    return () => ro.disconnect();
  }, [open, clampToViewport]);

  React.useEffect(() => {
    const onMsg = (e) => {
      const t = e?.data?.type;
      if (t === '__activate_edit_mode') setOpen(true);
      else if (t === '__deactivate_edit_mode') setOpen(false);
    };
    window.addEventListener('message', onMsg);
    window.parent.postMessage({ type: '__edit_mode_available' }, '*');
    return () => window.removeEventListener('message', onMsg);
  }, []);

  const dismiss = () => {
    setOpen(false);
    window.parent.postMessage({ type: '__edit_mode_dismissed' }, '*');
  };

  const onDragStart = (e) => {
    const panel = dragRef.current;
    if (!panel) return;
    const r = panel.getBoundingClientRect();
    const sx = e.clientX, sy = e.clientY;
    const startRight = window.innerWidth - r.right;
    const startBottom = window.innerHeight - r.bottom;
    const move = (ev) => {
      offsetRef.current = {
        x: startRight - (ev.clientX - sx),
        y: startBottom - (ev.clientY - sy),
      };
      clampToViewport();
    };
    const up = () => {
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
  };

  if (!open) return null;
  return (
    <>
      <style>{__TWEAKS_STYLE}</style>
      <div ref={dragRef} className="twk-panel" data-noncommentable=""
           style={{ right: offsetRef.current.x, bottom: offsetRef.current.y }}>
        <div className="twk-hd" onMouseDown={onDragStart}>
          <b>{title}</b>
          <button className="twk-x" aria-label="Close tweaks"
                  onMouseDown={(e) => e.stopPropagation()}
                  onClick={dismiss}>✕</button>
        </div>
        <div className="twk-body">
          {children}
          {hasDeckStage && railEnabled && !noDeckControls && (
            <TweakSection label="Deck">
              <TweakToggle label="Thumbnail rail" value={railVisible} onChange={toggleRail} />
            </TweakSection>
          )}
        </div>
      </div>
    </>
  );
}

// ── Layout helpers ──────────────────────────────────────────────────────────

function TweakSection({ label, children }) {
  return (
    <>
      <div className="twk-sect">{label}</div>
      {children}
    </>
  );
}

function TweakRow({ label, value, children, inline = false }) {
  return (
    <div className={inline ? 'twk-row twk-row-h' : 'twk-row'}>
      <div className="twk-lbl">
        <span>{label}</span>
        {value != null && <span className="twk-val">{value}</span>}
      </div>
      {children}
    </div>
  );
}

// ── Controls ────────────────────────────────────────────────────────────────

function TweakSlider({ label, value, min = 0, max = 100, step = 1, unit = '', onChange }) {
  return (
    <TweakRow label={label} value={`${value}${unit}`}>
      <input type="range" className="twk-slider" min={min} max={max} step={step}
             value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </TweakRow>
  );
}

function TweakToggle({ label, value, onChange }) {
  return (
    <div className="twk-row twk-row-h">
      <div className="twk-lbl"><span>{label}</span></div>
      <button type="button" className="twk-toggle" data-on={value ? '1' : '0'}
              role="switch" aria-checked={!!value}
              onClick={() => onChange(!value)}><i /></button>
    </div>
  );
}

function TweakRadio({ label, value, options, onChange }) {
  const trackRef = React.useRef(null);
  const [dragging, setDragging] = React.useState(false);
  // The active value is read by pointer-move handlers attached for the lifetime
  // of a drag — ref it so a stale closure doesn't fire onChange for every move.
  const valueRef = React.useRef(value);
  valueRef.current = value;

  // Segments wrap mid-word once per-segment width runs out. The track is
  // ~248px (280 panel − 28 body pad − 4 seg pad), each button loses 12px
  // to its own padding, and 11.5px system-ui averages ~6.3px/char — so 2
  // options fit ~16 chars each, 3 fit ~10. Past that (or >3 options), fall
  // back to a dropdown rather than wrap.
  const labelLen = (o) => String(typeof o === 'object' ? o.label : o).length;
  const maxLen = options.reduce((m, o) => Math.max(m, labelLen(o)), 0);
  const fitsAsSegments = maxLen <= ({ 2: 16, 3: 10 }[options.length] ?? 0);
  if (!fitsAsSegments) {
    // <select> emits strings — map back to the original option value so the
    // fallback stays type-preserving (numbers, booleans) like the segment path.
    const resolve = (s) => {
      const m = options.find((o) => String(typeof o === 'object' ? o.value : o) === s);
      return m === undefined ? s : typeof m === 'object' ? m.value : m;
    };
    return <TweakSelect label={label} value={value} options={options}
                        onChange={(s) => onChange(resolve(s))} />;
  }
  const opts = options.map((o) => (typeof o === 'object' ? o : { value: o, label: o }));
  const idx = Math.max(0, opts.findIndex((o) => o.value === value));
  const n = opts.length;

  const segAt = (clientX) => {
    const r = trackRef.current.getBoundingClientRect();
    const inner = r.width - 4;
    const i = Math.floor(((clientX - r.left - 2) / inner) * n);
    return opts[Math.max(0, Math.min(n - 1, i))].value;
  };

  const onPointerDown = (e) => {
    setDragging(true);
    const v0 = segAt(e.clientX);
    if (v0 !== valueRef.current) onChange(v0);
    const move = (ev) => {
      if (!trackRef.current) return;
      const v = segAt(ev.clientX);
      if (v !== valueRef.current) onChange(v);
    };
    const up = () => {
      setDragging(false);
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  return (
    <TweakRow label={label}>
      <div ref={trackRef} role="radiogroup" onPointerDown={onPointerDown}
           className={dragging ? 'twk-seg dragging' : 'twk-seg'}>
        <div className="twk-seg-thumb"
             style={{ left: `calc(2px + ${idx} * (100% - 4px) / ${n})`,
                      width: `calc((100% - 4px) / ${n})` }} />
        {opts.map((o) => (
          <button key={o.value} type="button" role="radio" aria-checked={o.value === value}>
            {o.label}
          </button>
        ))}
      </div>
    </TweakRow>
  );
}

function TweakSelect({ label, value, options, onChange }) {
  return (
    <TweakRow label={label}>
      <select className="twk-field" value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => {
          const v = typeof o === 'object' ? o.value : o;
          const l = typeof o === 'object' ? o.label : o;
          return <option key={v} value={v}>{l}</option>;
        })}
      </select>
    </TweakRow>
  );
}

function TweakText({ label, value, placeholder, onChange }) {
  return (
    <TweakRow label={label}>
      <input className="twk-field" type="text" value={value} placeholder={placeholder}
             onChange={(e) => onChange(e.target.value)} />
    </TweakRow>
  );
}

function TweakNumber({ label, value, min, max, step = 1, unit = '', onChange }) {
  const clamp = (n) => {
    if (min != null && n < min) return min;
    if (max != null && n > max) return max;
    return n;
  };
  const startRef = React.useRef({ x: 0, val: 0 });
  const onScrubStart = (e) => {
    e.preventDefault();
    startRef.current = { x: e.clientX, val: value };
    const decimals = (String(step).split('.')[1] || '').length;
    const move = (ev) => {
      const dx = ev.clientX - startRef.current.x;
      const raw = startRef.current.val + dx * step;
      const snapped = Math.round(raw / step) * step;
      onChange(clamp(Number(snapped.toFixed(decimals))));
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };
  return (
    <div className="twk-num">
      <span className="twk-num-lbl" onPointerDown={onScrubStart}>{label}</span>
      <input type="number" value={value} min={min} max={max} step={step}
             onChange={(e) => onChange(clamp(Number(e.target.value)))} />
      {unit && <span className="twk-num-unit">{unit}</span>}
    </div>
  );
}

// Relative-luminance contrast pick — checkmarks drawn over a swatch need to
// read on both #111 and #fafafa without per-option configuration. Hex input
// only (#rgb / #rrggbb); named or rgb()/hsl() colors fall through to "light".
function __twkIsLight(hex) {
  const h = String(hex).replace('#', '');
  const x = h.length === 3 ? h.replace(/./g, (c) => c + c) : h.padEnd(6, '0');
  const n = parseInt(x.slice(0, 6), 16);
  if (Number.isNaN(n)) return true;
  const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  return r * 299 + g * 587 + b * 114 > 148000;
}

const __TwkCheck = ({ light }) => (
  <svg viewBox="0 0 14 14" aria-hidden="true">
    <path d="M3 7.2 5.8 10 11 4.2" fill="none" strokeWidth="2.2"
          strokeLinecap="round" strokeLinejoin="round"
          stroke={light ? 'rgba(0,0,0,.78)' : '#fff'} />
  </svg>
);

// TweakColor — curated color/palette picker. Each option is either a single
// hex string or an array of 1-5 hex strings; the card adapts — a lone color
// renders solid, a palette renders colors[0] as the hero (left ~2/3) with the
// rest stacked in a sharp column on the right. onChange emits the
// option in the shape it was passed (string stays string, array stays array).
// Without options it falls back to the native color input for back-compat.
function TweakColor({ label, value, options, onChange }) {
  if (!options || !options.length) {
    return (
      <div className="twk-row twk-row-h">
        <div className="twk-lbl"><span>{label}</span></div>
        <input type="color" className="twk-swatch" value={value}
               onChange={(e) => onChange(e.target.value)} />
      </div>
    );
  }
  // Native <input type=color> emits lowercase hex per the HTML spec, so
  // compare case-insensitively. String() guards JSON.stringify(undefined),
  // which returns the primitive undefined (no .toLowerCase).
  const key = (o) => String(JSON.stringify(o)).toLowerCase();
  const cur = key(value);
  return (
    <TweakRow label={label}>
      <div className="twk-chips" role="radiogroup">
        {options.map((o, i) => {
          const colors = Array.isArray(o) ? o : [o];
          const [hero, ...rest] = colors;
          const sup = rest.slice(0, 4);
          const on = key(o) === cur;
          return (
            <button key={i} type="button" className="twk-chip" role="radio"
                    aria-checked={on} data-on={on ? '1' : '0'}
                    aria-label={colors.join(', ')} title={colors.join(' · ')}
                    style={{ background: hero }}
                    onClick={() => onChange(o)}>
              {sup.length > 0 && (
                <span>
                  {sup.map((c, j) => <i key={j} style={{ background: c }} />)}
                </span>
              )}
              {on && <__TwkCheck light={__twkIsLight(hero)} />}
            </button>
          );
        })}
      </div>
    </TweakRow>
  );
}

function TweakButton({ label, onClick, secondary = false }) {
  return (
    <button type="button" className={secondary ? 'twk-btn secondary' : 'twk-btn'}
            onClick={onClick}>{label}</button>
  );
}

Object.assign(window, {
  useTweaks, TweaksPanel, TweakSection, TweakRow,
  TweakSlider, TweakToggle, TweakRadio, TweakSelect,
  TweakText, TweakNumber, TweakColor, TweakButton,
});


// ===== data.jsx =====
// src/data.jsx — fixture data for the prototype

let EVENTS = [
  { id: "2026week0", code: "WK0", name: "Week 0 Scrimmage", city: "Indianapolis, IN", venue: "Lawrence North HS",
    start: "2026-02-14", end: "2026-02-14", teams: 36, matches_total: 48,  matches_played: 48,  tracked: 41, calibrated: true,
    status: "complete", official: false },
  { id: "2026insmi", code: "INSMI", name: "Smoky Mountains Regional", city: "Knoxville, TN", venue: "Knoxville Convention Center",
    start: "2026-03-04", end: "2026-03-07", teams: 56, matches_total: 96, matches_played: 80, tracked: 71, calibrated: true,
    status: "live", official: true, district: false },
  { id: "2026mibatav", code: "MIBAT", name: "Battle Creek District", city: "Battle Creek, MI", venue: "Kellogg Arena",
    start: "2026-03-12", end: "2026-03-14", teams: 40, matches_total: 80, matches_played: 0,  tracked: 0,  calibrated: false,
    status: "upcoming", official: true, district: true },
  { id: "2026misjo", code: "MISJO", name: "St. Joseph District", city: "St. Joseph, MI", venue: "Lake Michigan College",
    start: "2026-03-20", end: "2026-03-22", teams: 40, matches_total: 80, matches_played: 0, tracked: 0, calibrated: false,
    status: "upcoming", official: true, district: true },
  { id: "2026micmp", code: "MICMP", name: "Michigan State Championship", city: "Saginaw, MI", venue: "Dow Event Center",
    start: "2026-04-08", end: "2026-04-11", teams: 160, matches_total: 0, matches_played: 0, tracked: 0, calibrated: false,
    status: "upcoming", official: true, district: true },
  { id: "2026cmptx", code: "CMPTX", name: "FIRST Championship — Houston", city: "Houston, TX", venue: "George R. Brown",
    start: "2026-04-15", end: "2026-04-18", teams: 600, matches_total: 0, matches_played: 0, tracked: 0, calibrated: false,
    status: "upcoming", official: true },
];

// teams roster (subset, well-known team numbers for realism)
let TEAMS = [
  { num: 254,  name: "The Cheesy Poofs",      city: "San Jose, CA",      tracked: 184, matches: 42, opr: 92.4 },
  { num: 1678, name: "Citrus Circuits",       city: "Davis, CA",         tracked: 162, matches: 38, opr: 88.2 },
  { num: 2056, name: "OP Robotics",           city: "Stoney Creek, ON",  tracked: 154, matches: 36, opr: 84.0 },
  { num: 118,  name: "Robonauts",             city: "Houston, TX",       tracked: 138, matches: 34, opr: 79.6 },
  { num: 1538, name: "The Holy Cows",         city: "San Diego, CA",     tracked: 122, matches: 30, opr: 76.1 },
  { num: 3015, name: "Ranger Robotics",       city: "Spencerport, NY",   tracked: 118, matches: 28, opr: 71.8 },
  { num: 4414, name: "HighTide",              city: "Newport Beach, CA", tracked: 110, matches: 26, opr: 70.2 },
  { num: 971,  name: "Spartan Robotics",      city: "Mountain View, CA", tracked: 102, matches: 24, opr: 69.4 },
  { num: 6328, name: "Mechanical Advantage",  city: "Littleton, MA",     tracked: 94,  matches: 22, opr: 67.1 },
  { num: 3476, name: "Code Orange",           city: "Fremont, CA",       tracked: 88,  matches: 22, opr: 65.0 },
  { num: 1323, name: "MadTown Robotics",      city: "Madera, CA",        tracked: 84,  matches: 20, opr: 63.7 },
  { num: 5406, name: "Celt-X",                city: "Burlington, ON",    tracked: 76,  matches: 18, opr: 60.2 },
  { num: 7457, name: "suPURDUEper",           city: "West Lafayette, IN",tracked: 64,  matches: 16, opr: 56.4 },
  { num: 868,  name: "TechHOUNDS",            city: "Carmel, IN",        tracked: 58,  matches: 16, opr: 55.8 },
  { num: 3940, name: "CyberTooth",            city: "Kokomo, IN",        tracked: 52,  matches: 14, opr: 50.1 },
  { num: 461,  name: "Westside Boiler Invasion", city: "Lafayette, IN",  tracked: 48,  matches: 14, opr: 48.2 },
];

// Matches for the live event INSMI — 80 played of 96
function buildMatches() {
  const out = [];
  const ts = ["q","q","q","q","q","q","q","q","q","q","q","q","q","q","q","q","q","q","q","q"];
  const teamPool = TEAMS.map(t => t.num);
  let seed = 42;
  const rand = () => { seed = (seed*9301+49297) % 233280; return seed/233280; };
  const pick = () => teamPool[Math.floor(rand()*teamPool.length)];

  // 80 qual matches played
  for (let i = 1; i <= 96; i++) {
    const played = i <= 80;
    const red  = [pick(), pick(), pick()];
    const blue = [pick(), pick(), pick()];
    // ensure unique within match
    const all = new Set();
    [...red, ...blue].forEach(n => all.add(n));
    if (all.size < 6) { // simple fixup
      let j = 0;
      while (all.size < 6 && j < 30) {
        const n = pick(); if (!all.has(n)) all.add(n); j++;
      }
      const arr = [...all];
      red[0]=arr[0]; red[1]=arr[1]; red[2]=arr[2];
      blue[0]=arr[3]; blue[1]=arr[4]; blue[2]=arr[5];
    }
    const rScore = played ? Math.round(50 + rand()*120) : null;
    const bScore = played ? Math.round(50 + rand()*120) : null;
    const tracked = played && rand() > 0.12;
    const calibrated = tracked;
    const startHour = 9 + Math.floor((i-1)/8);
    const startMin  = ((i-1)%8)*7;
    out.push({
      id: `2026insmi_qm${i}`,
      event_id: "2026insmi",
      key: `qm${i}`,
      number: i,
      level: "qm",
      label: `Qual ${i}`,
      time: `Day ${1 + Math.floor((i-1)/24)} · ${String(startHour).padStart(2,"0")}:${String(startMin).padStart(2,"0")}`,
      red, blue, rScore, bScore,
      played,
      tracked,
      calibrated,
      duration: played ? 163 : 0,
      auto_end: 20, teleop_end: 133, end_end: 163,
      auto_winner: rand() > 0.5 ? "red" : "blue",
    });
  }
  return out;
}
let MATCHES = buildMatches();

// Calibrations library
let CALIBRATIONS = [
  { id: "cal_insmi_cam1", venue: "Knoxville Convention Center", camera: "Center, ~30° above",
    event_id: "2026insmi", points: 12, rms: 0.84, created: "2026-03-04 08:12",
    snapshot: "Qual 1, t=04.2s", verified: true, used_by: 71 },
  { id: "cal_insmi_red",  venue: "Knoxville Convention Center", camera: "Red alliance station",
    event_id: "2026insmi", points: 8,  rms: 1.42, created: "2026-03-04 09:01",
    snapshot: "Qual 4, t=02.0s", verified: true, used_by: 8 },
  { id: "cal_wk0_main",   venue: "Lawrence North HS",           camera: "Audience center",
    event_id: "2026week0", points: 10, rms: 1.06, created: "2026-02-14 08:34",
    snapshot: "Practice 2, t=10.5s", verified: true, used_by: 48 },
  { id: "cal_wk0_alt",    venue: "Lawrence North HS",           camera: "Press box, wide",
    event_id: "2026week0", points: 6,  rms: 2.31, created: "2026-02-14 11:20",
    snapshot: "Qual 12, t=06.0s", verified: false, used_by: 2 },
  { id: "cal_mibat_main", venue: "Kellogg Arena",               camera: "Audience center",
    event_id: "2026mibatav", points: 0, rms: null, created: "—",
    snapshot: "—", verified: false, used_by: 0, draft: true },
];

// Inference jobs
let JOBS = [
  { id: "job_8e21", filename: "INSMI_Q80_audience.mp4", source: "upload",   event: "2026insmi", match: "qm80",
    calibration: "cal_insmi_cam1", model: "yolo11m",
    status: "processing", progress: 0.62, started: "2026-03-07 14:02", duration_in: 152, duration_done: 94, fps: 22.4 },
  { id: "job_8e22", filename: "youtu.be/8FmJ-dRk0Vw",   source: "youtube",  event: "2026insmi", match: "qm79",
    calibration: "cal_insmi_cam1", model: "yolo11m",
    status: "processing", progress: 0.18, started: "2026-03-07 14:01", duration_in: 156, duration_done: 28, fps: 19.8 },
  { id: "job_8e1f", filename: "INSMI_Q78.mp4",          source: "upload",   event: "2026insmi", match: "qm78",
    calibration: "cal_insmi_cam1", model: "yolo11m",
    status: "queued", progress: 0, started: null, duration_in: 150, duration_done: 0, fps: 0 },
  { id: "job_8e1e", filename: "INSMI_Q77.mp4",          source: "upload",   event: "2026insmi", match: "qm77",
    calibration: "cal_insmi_cam1", model: "yolo11m",
    status: "queued", progress: 0, started: null, duration_in: 152, duration_done: 0, fps: 0 },
  { id: "job_8d92", filename: "INSMI_Q76.mp4",          source: "upload",   event: "2026insmi", match: "qm76",
    calibration: "cal_insmi_cam1", model: "yolo11m",
    status: "complete", progress: 1, started: "2026-03-07 13:42", duration_in: 154, duration_done: 154, fps: 24.1 },
  { id: "job_8d8b", filename: "INSMI_Q75.mp4",          source: "upload",   event: "2026insmi", match: "qm75",
    calibration: "cal_insmi_cam1", model: "yolo11m",
    status: "complete", progress: 1, started: "2026-03-07 13:28", duration_in: 151, duration_done: 151, fps: 23.7 },
  { id: "job_8d84", filename: "INSMI_Q74.mp4",          source: "upload",   event: "2026insmi", match: "qm74",
    calibration: "cal_insmi_cam1", model: "yolo11m",
    status: "complete", progress: 1, started: "2026-03-07 13:14", duration_in: 153, duration_done: 153, fps: 24.0 },
  { id: "job_8d3a", filename: "INSMI_Q73.mp4",          source: "upload",   event: "2026insmi", match: "qm73",
    calibration: "cal_insmi_cam1", model: "yolo11m",
    status: "failed", progress: 0.34, started: "2026-03-07 13:01", duration_in: 152, duration_done: 52, fps: 18.0, error: "Homography rank check failed at frame 1284" },
  { id: "job_8d22", filename: "INSMI_Q72.mp4",          source: "upload",   event: "2026insmi", match: "qm72",
    calibration: "cal_insmi_cam1", model: "yolo11m",
    status: "complete", progress: 1, started: "2026-03-07 12:46", duration_in: 154, duration_done: 154, fps: 24.2 },
];

// Watch bots — auto-monitor a stream
let WATCHBOTS = [
  { id: "wb_insmi", name: "INSMI Field 1 Stream", url: "twitch.tv/firstinspires-tn", event: "2026insmi",
    status: "watching", last_detected: "Q80 · 2 min ago", queued: 12, model: "match-detect-v3", auto_track: true },
  { id: "wb_mibat", name: "MIBAT Practice", url: "youtube.com/live/abc123", event: "2026mibatav",
    status: "idle", last_detected: "—", queued: 0, model: "match-detect-v3", auto_track: false },
];

const REBUILT_TIMING = {
  total: 163,
  segments: [
    { id: "auto", label: "A", name: "AUTO", duration: 20 },
    { id: "switch", label: "S", name: "SWITCH", duration: 3 },
    { id: "transition", label: "T", name: "TRANSITION", duration: 10 },
    { id: "shift1", label: "1", name: "SHIFT 1", duration: 25 },
    { id: "shift2", label: "2", name: "SHIFT 2", duration: 25 },
    { id: "shift3", label: "3", name: "SHIFT 3", duration: 25 },
    { id: "shift4", label: "4", name: "SHIFT 4", duration: 25 },
    { id: "endgame", label: "E", name: "END GAME", duration: 30 },
  ],
};

const REBUILT_CUMULATIVE = REBUILT_TIMING.segments.reduce((acc, seg) => {
  const start = acc.length ? acc[acc.length - 1].end : 0;
  acc.push({ ...seg, start, end: start + seg.duration });
  return acc;
}, []);

function autoSeedForMatch(m) {
  if (m?.auto_winner === "red" || m?.auto_winner === "blue") return m.auto_winner;
  if (typeof m?.rScore === "number" && typeof m?.bScore === "number") return m.rScore >= m.bScore ? "red" : "blue";
  return "red";
}

function rebuiltPhaseAt(t, m, visibleTotal = REBUILT_TIMING.total) {
  const total = Number.isFinite(visibleTotal) && visibleTotal > 0 ? visibleTotal : REBUILT_TIMING.total;
  const clamped = Math.min(total, Math.max(0, t));
  const segment = REBUILT_CUMULATIVE.find(seg => clamped < seg.end) || REBUILT_CUMULATIVE[REBUILT_CUMULATIVE.length - 1];
  const seed = autoSeedForMatch(m);
  let redActive = false;
  let blueActive = false;
  if (segment.id === "auto" || segment.id === "transition" || segment.id === "endgame") {
    redActive = true;
    blueActive = true;
  } else if (segment.id.startsWith("shift")) {
    const oddShift = segment.id === "shift1" || segment.id === "shift3";
    redActive = seed === "red" ? !oddShift : oddShift;
    blueActive = !redActive;
  }
  const nextActive = seed === "red" ? "blue" : "red";
  return {
    ...segment,
    elapsed: clamped,
    remaining: Math.max(0, Math.min(segment.end, total) - clamped),
    matchRemaining: Math.max(0, total - clamped),
    redActive,
    blueActive,
    seed,
    nextActive,
  };
}

function clippedTimingSegments(total = REBUILT_TIMING.total) {
  const visibleTotal = Number.isFinite(total) && total > 0 ? total : REBUILT_TIMING.total;
  return REBUILT_CUMULATIVE
    .filter(seg => seg.start < visibleTotal)
    .map(seg => ({ ...seg, visibleDuration: Math.max(0, Math.min(seg.end, visibleTotal) - seg.start) }))
    .filter(seg => seg.visibleDuration > 0);
}

// Detections for the active match — used by player + tracking views
// Each robot has phase + a path (canonical 0..1 field coords; x: 0=red, 1=blue side)
function buildDetections() {
  const detsByMatch = {};
  for (const m of MATCHES) {
    if (!m.played || !m.tracked) continue;
    const teams = [
      ...m.red.map((n,i)=>({n,alliance:"red",station:i+1, robot_id:i+1})),
      ...m.blue.map((n,i)=>({n,alliance:"blue",station:i+1, robot_id:i+4})),
    ];
    detsByMatch[m.id] = teams.map((t,idx) => {
      // build a quirky path with both auto and teleop segments
      const path = [];
      let x = t.alliance === "red" ? 0.12 + 0.04*t.station : 0.88 - 0.04*t.station;
      let y = 0.18 + (idx%3)*0.3;
      for (let s = 0; s <= REBUILT_TIMING.total; s += 1) {
        const phase = rebuiltPhaseAt(s, m).id;
        // wandering toward midfield in teleop
        const targetX = phase==="auto" ? (t.alliance==="red"?0.30:0.70) : (0.5 + (t.alliance==="red"?-0.05:0.05)*Math.sin(s/14+idx));
        const targetY = 0.5 + 0.28*Math.sin(s/22 + idx*1.1);
        x += (targetX - x) * 0.05 + (Math.sin(s*0.7 + idx)*0.005);
        y += (targetY - y) * 0.05 + (Math.cos(s*0.6 + idx)*0.004);
        x = Math.max(0.04, Math.min(0.96, x));
        y = Math.max(0.06, Math.min(0.94, y));
        path.push({ t: s, x, y, phase, conf: 0.65 + 0.30*Math.abs(Math.sin(s*0.3+idx)) });
      }
      return { robot_id: t.robot_id, team: t.n, alliance: t.alliance, station: t.station, path };
    });
  }
  return detsByMatch;
}
let DETECTIONS = buildDetections();

// helpers
function getEvent(id)   { return EVENTS.find(e => e.id === id); }
function getMatch(id)   { return MATCHES.find(m => m.id === id); }
function getTeam(num)   { return TEAMS.find(t => t.num === num); }
function matchesOf(eventId) { return MATCHES.filter(m => m.event_id === eventId); }
function matchesForTeam(num) { return MATCHES.filter(m => m.red.includes(num) || m.blue.includes(num)); }
function isQualificationMatch(match) { return (match?.level || match?.comp_level || "").toLowerCase() === "qm" || /^qm\d+$/i.test(match?.key || ""); }
function normalizeSearchToken(value) { return String(value || "").trim().toLowerCase().replace(/\s+/g, ""); }
function eventSearchTokens(event) {
  const key = event?.id || "";
  const code = event?.code || key.replace(/^\d{4}/, "");
  return [
    key,
    key.replace(/^\d{4}/, ""),
    code,
    event?.name,
  ].map(normalizeSearchToken).filter(Boolean);
}
function matchSearchTokens(match) {
  const level = String(match?.level || match?.comp_level || "").toLowerCase();
  const number = String(match?.number || match?.match_number || "");
  const setNumber = String(match?.set_number || "");
  const label = match?.label || "";
  const tokens = [match?.id, match?.key, label];
  if (level === "qm") tokens.push(`q${number}`, `qm${number}`, `qual${number}`, `qualification${number}`, number);
  if (level === "sf") tokens.push("sf", `sf${number}`, setNumber ? `sf${setNumber}-${number}` : "");
  if (level === "f") tokens.push("f", `f${number}`, number === "1" ? "final" : "");
  return tokens.map(normalizeSearchToken).filter(Boolean);
}
function formatEventSearchLabel(event) {
  if (!event?.id) return "No event selected";
  return `${event.code || event.id} · ${event.name || event.id}`;
}
function formatMatchSearchLabel(match) {
  if (!match?.id) return "Pair later from TBA schedule";
  return `${match.label} · ${(match.red || []).join(",")} vs ${(match.blue || []).join(",")}`;
}

// expose
Object.assign(window, {
  EVENTS, TEAMS, MATCHES, CALIBRATIONS, JOBS, WATCHBOTS, DETECTIONS,
  getEvent, getMatch, getTeam, matchesOf, matchesForTeam,
});

// The arrays above are retained as visual fixture scaffolding while the real
// backend comes online. The running app starts from backend data instead of
// showing those samples as if they were real competition records.
EVENTS = [];
TEAMS = [];
MATCHES = [];
CALIBRATIONS = [];
JOBS = [];
WATCHBOTS = [];
DETECTIONS = {};


// ===== primitives.jsx =====
// src/primitives.jsx — shared small components

function Pill({ kind = "gray", children }) {
  return <span className={`pill ${kind}`}><span className="pd"/>{children}</span>;
}

function StatusPill({ status }) {
  const map = {
    complete:   { kind: "ok",   label: "complete" },
    completed:  { kind: "ok",   label: "complete" },
    processing: { kind: "info", label: "processing" },
    queued:     { kind: "gray", label: "queued" },
    failed:     { kind: "err",  label: "failed" },
    watching:   { kind: "ok",   label: "watching" },
    idle:       { kind: "gray", label: "idle" },
    live:       { kind: "err",  label: "live" },
    upcoming:   { kind: "info", label: "upcoming" },
  };
  const m = map[status] || { kind: "gray", label: status };
  return <Pill kind={m.kind}>{m.label}</Pill>;
}

function normalizeJobStatus(status) {
  const value = String(status || "queued").toLowerCase();
  if (["queued", "queued_for_remote", "pending", "requested"].includes(value)) return "queued";
  if (["processing", "active", "running", "in_progress"].includes(value)) return "processing";
  if (["complete", "completed", "done", "success", "succeeded"].includes(value)) return "complete";
  if (["failed", "error"].includes(value)) return "failed";
  return value;
}

function isActiveJob(job) {
  return job.status === "processing" || job.status === "queued";
}

function isHistoricalJob(job) {
  return job.status === "complete" || job.status === "failed" || job.status === "cancelled";
}

function clamp01(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return 0;
  return Math.max(0, Math.min(1, number));
}

function normalizeJobProgress(job) {
  const params = job.params || {};
  const progress = clamp01(job.progress);
  const sourceFps = Number(params.source_fps || params.fps || 0);
  const effectiveFps = Number(params.effective_fps || params.max_fps || sourceFps || 0);
  const totalFrames = Number(params.total_frames || params.frames_total || 0);
  const framesProcessed = Number(params.frames_processed || 0);
  const durationIn = Number(
    job.duration_in
    || params.duration_seconds
    || (sourceFps > 0 && totalFrames > 0 ? totalFrames / sourceFps : 0)
  );
  const durationDone = Number(
    job.duration_done
    || (sourceFps > 0 && framesProcessed > 0 ? framesProcessed / sourceFps : 0)
    || (durationIn > 0 ? durationIn * progress : 0)
  );
  return {
    progress,
    duration_in: durationIn,
    duration_done: durationDone,
    fps: Number(job.fps || effectiveFps || 0),
    frames_processed: framesProcessed || (totalFrames > 0 ? Math.round(totalFrames * progress) : 0),
  };
}

function formatJobSeconds(value) {
  const number = Number(value);
  if (!Number.isFinite(number) || number <= 0) return "0s";
  if (number < 10) return `${number.toFixed(1)}s`;
  return `${Math.round(number)}s`;
}

function hasJobCalibration(job) {
  const value = String(job?.calibration || job?.calibration_id || job?.params?.calibration_id || "").trim().toLowerCase();
  return !!value && !["none", "remote", "null", "undefined", "no top-down", "unpaired"].includes(value);
}

function hasTopDownForMatch(match) {
  if (!match) return false;
  return !!match.calibrated || JOBS.some(job => job.status === "complete" && (job.match === match.id || job.match === match.key) && hasJobCalibration(job));
}

function youtubeEmbedUrl(videoKey) {
  const key = String(videoKey || "").trim();
  if (!key) return "";
  return `https://www.youtube-nocookie.com/embed/${encodeURIComponent(key)}?rel=0&modestbranding=1`;
}

function getTrackingTarget(id) {
  const job = JOBS.find(j => j.id === id);
  const match = job
    ? MATCHES.find(x => x.id === job.match || x.key === job.match)
    : getMatch(id);
  const trackingJob = job && job.status === "complete" && hasJobCalibration(job)
    ? job
    : JOBS.find(j => j.status === "complete" && hasJobCalibration(j) && (j.match === match?.id || j.match === match?.key));
  return { job, match, trackingJob };
}

function TeamChip({ num, alliance, muted }) {
  const cls = alliance ? alliance : muted ? "muted" : "muted";
  return (
    <span className={`teamchip ${cls}`}>
      <span className="sw"/>{num}
    </span>
  );
}

function Meter({ value, tone, width = 80 }) {
  const cls = `meter ${tone || ""}`;
  return <span className={cls} style={{ width }}><i style={{ width: `${Math.round((value||0)*100)}%` }}/></span>;
}

function Sparkline({ data, w = 60, h = 18 }) {
  if (!data.length) return null;
  const min = Math.min(...data), max = Math.max(...data);
  const span = max - min || 1;
  const pts = data.map((v, i) => `${(i / (data.length - 1)) * w},${h - ((v - min) / span) * h}`).join(" ");
  return (
    <svg width={w} height={h} className="spark">
      <polyline fill="none" stroke="currentColor" strokeWidth="1.2" points={pts}/>
    </svg>
  );
}

function PhaseBadge({ phase }) {
  const label = REBUILT_CUMULATIVE.find(seg => seg.id === phase)?.name || phase;
  return <span className="phase">{label}</span>;
}

function Tabs({ items, value, onChange }) {
  return (
    <div className="tabs">
      {items.map(it => (
        <div key={it.id}
             className={`tab ${value === it.id ? "active" : ""}`}
             onClick={() => onChange(it.id)}>
          {it.label}
          {typeof it.count === "number" && <span className="count">{it.count}</span>}
        </div>
      ))}
    </div>
  );
}

function Segmented({ items, value, onChange }) {
  return (
    <div className="seg seg-control">
      {items.map(it => (
        <div key={it.id} className={value === it.id ? "active" : ""} onClick={() => onChange(it.id)}>
          {it.icon && <Icon name={it.icon} size={12} className="seg-ico"/>}
          {it.label}{typeof it.count === "number" && <span className="count">{it.count}</span>}
        </div>
      ))}
    </div>
  );
}

function Checkbox({ checked, onChange, children }) {
  return (
    <label className={`chk ${checked ? "on" : ""}`} onClick={() => onChange(!checked)}>
      <span className="bx">
        <Icon name="check" size={10} strokeWidth={2.2}/>
      </span>
      {children}
    </label>
  );
}

function FilterChip({ children, onRemove }) {
  return (
    <span className="chip">
      {children}
      {onRemove && <span className="x" onClick={onRemove}><Icon name="x" size={10}/></span>}
    </span>
  );
}

function KeyboardKey({ children }) {
  return <span className="kbd">{children}</span>;
}

function MatchClock({ t, autoEnd = 20, teleopEnd = 133, endEnd = 163 }) {
  const phase = t < autoEnd ? "auto" : t < teleopEnd ? "teleop" : "endgame";
  const remaining = phase === "auto" ? autoEnd - t : phase === "teleop" ? teleopEnd - t : endEnd - t;
  const mm = Math.max(0, Math.floor(remaining));
  const dd = Math.max(0, Math.round((remaining - Math.floor(remaining)) * 10));
  return (
    <span className="clock">
      <PhaseBadge phase={phase}/>
      <span className="tnum">{mm}.{dd}s</span>
    </span>
  );
}

function Avatar({ num, alliance }) {
  const c = alliance === "red" ? "var(--red)" : alliance === "blue" ? "var(--blue)" : "var(--border-2)";
  return (
    <span style={{
      display: "inline-flex", alignItems: "center", justifyContent: "center",
      width: 22, height: 22, borderRadius: 4, background: c,
      color: "white", fontFamily: "Geist Mono", fontSize: 10, fontWeight: 600,
    }}>{num}</span>
  );
}

function CrumbBar({ crumbs }) {
  const items = crumbs.filter((c) => c && c.label != null && c.label !== "");
  return (
    <div className="crumbs">
      {items.map((c, i) => (
        <React.Fragment key={i}>
          <span className={`crumb ${i === items.length - 1 ? "now" : ""}`}
                onClick={c.onClick}>{c.label}</span>
          {i < items.length - 1 && <span className="sep"><Icon name="chevr" size={10}/></span>}
        </React.Fragment>
      ))}
    </div>
  );
}

function Empty({ title, sub, icon = "info" }) {
  return (
    <div style={{
      display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center",
      gap: 6, color: "var(--text-3)", padding: "40px 20px", height: "100%",
    }}>
      <Icon name={icon} size={20}/>
      <div style={{ color: "var(--text-2)", fontWeight: 500 }}>{title}</div>
      {sub && <div style={{ fontSize: 12 }}>{sub}</div>}
    </div>
  );
}

// drawer
function Drawer({ title, children, onClose, width = 360 }) {
  return (
    <div style={{
      position: "absolute", top: 0, right: 0, bottom: 0, width,
      background: "var(--panel)", borderLeft: "1px solid var(--border)",
      display: "flex", flexDirection: "column", zIndex: 10,
      boxShadow: "var(--shadow-2)",
    }}>
      <div style={{
        padding: "10px 12px", borderBottom: "1px solid var(--border)",
        display: "flex", alignItems: "center", gap: 8,
      }}>
        <strong style={{ fontSize: 13, fontWeight: 500 }}>{title}</strong>
        <button className="icon-btn" style={{ marginLeft: "auto" }} onClick={onClose}>
          <Icon name="x" size={12}/>
        </button>
      </div>
      <div style={{ flex: 1, overflow: "auto", padding: 12 }}>{children}</div>
    </div>
  );
}

Object.assign(window, {
  Pill, StatusPill, TeamChip, Meter, Sparkline, PhaseBadge,
  Tabs, Segmented, Checkbox, FilterChip, KeyboardKey,
  MatchClock, Avatar, CrumbBar, Empty, Drawer,
});


// ===== field.jsx =====
// src/field.jsx — 2026 field rendered from official assets
// Coordinate system: 0..1 in x and y mapped to the playing surface (black
// perimeter), so detections stay correct. The alliance stations / loading
// stations bleed outside the perimeter and are part of the image asset.

// Image is 7992 × 3240. Playing surface (perimeter) bounds within the image:
const FIELD_IMG_W = 7992;
const FIELD_IMG_H = 3240;
const FIELD_BOUNDS = { x0: 1049, y0: 171, x1: 6942, y1: 3068 }; // playing surface within image

const FIELD_OVERALL_W = FIELD_IMG_W;
const FIELD_OVERALL_H = FIELD_IMG_H;

function FieldSchematic({ children, showLabels = true, accent, vertical = false }) {
  const [theme, setTheme] = React.useState(document.body.dataset.theme || "dark");
  React.useEffect(() => {
    const obs = new MutationObserver(() => setTheme(document.body.dataset.theme || "dark"));
    obs.observe(document.body, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);
  const src = theme === "light" ? "/assets/field-2026-light.png" : "/assets/field-2026-dark.png";
  const verticalCrop = {
    x: 0,
    y: Math.max(0, FIELD_BOUNDS.x0 - 260),
    w: FIELD_IMG_H,
    h: Math.min(FIELD_IMG_W, (FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0) + 780),
  };
  const viewW = vertical ? verticalCrop.w : FIELD_IMG_W;
  const viewH = vertical ? verticalCrop.h : FIELD_IMG_H;
  const fieldContent = (
    <>
      {/* Carpet texture */}
      <defs>
        <pattern id="carpet" width="60" height="60" patternUnits="userSpaceOnUse">
          <rect width="60" height="60" fill="var(--field-carpet)"/>
          <circle cx="10" cy="10" r="2" fill="oklch(1 0 0 / 0.025)"/>
          <circle cx="40" cy="40" r="2" fill="oklch(0 0 0 / 0.05)"/>
        </pattern>
      </defs>
      <rect x={FIELD_BOUNDS.x0} y={FIELD_BOUNDS.y0}
            width={FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0}
            height={FIELD_BOUNDS.y1 - FIELD_BOUNDS.y0}
            fill="url(#carpet)"/>

      {/* Field render */}
      <image href={src} x="0" y="0" width={FIELD_IMG_W} height={FIELD_IMG_H} preserveAspectRatio="xMidYMid meet"/>

      {showLabels && (
        <g fontFamily="Geist Mono" fontSize="46" fill="var(--field-line)" opacity="0.55">
          <text x={FIELD_BOUNDS.x0 + 40} y={FIELD_BOUNDS.y0 + 64}>RED</text>
          <text x={FIELD_BOUNDS.x1 - 40} y={FIELD_BOUNDS.y0 + 64} textAnchor="end">BLUE</text>
        </g>
      )}

      {children}
    </>
  );

  return (
    <div className="field-wrap" style={{ position: "relative", width: "100%", aspectRatio: `${viewW} / ${viewH}` }}>
      <svg
        viewBox={vertical ? `${verticalCrop.x} ${verticalCrop.y} ${verticalCrop.w} ${verticalCrop.h}` : `0 0 ${viewW} ${viewH}`}
        className="field-svg"
        preserveAspectRatio="xMidYMid meet"
           style={{ background: "var(--field-carpet)", borderRadius: 6, border: "1px solid var(--border)" }}>
        {vertical ? (
          <g transform={`translate(${FIELD_IMG_H} 0) rotate(90)`}>
            {fieldContent}
          </g>
        ) : fieldContent}
      </svg>
    </div>
  );
}

// Convert normalized 0..1 field coords to image pixel coords
function fcoord(x, y) {
  return {
    cx: FIELD_BOUNDS.x0 + x * (FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0),
    cy: FIELD_BOUNDS.y0 + y * (FIELD_BOUNDS.y1 - FIELD_BOUNDS.y0),
  };
}

function DiagnosticFocusPoint({ point, label }) {
  if (!point) return null;
  const { cx, cy } = fcoord(point.x, point.y);
  return (
    <g className="diagnostic-focus-point" transform={`translate(${cx} ${cy})`}>
      <circle className="diagnostic-focus-pulse" r="310"/>
      <circle className="diagnostic-focus-ring" r="170"/>
      <circle className="diagnostic-focus-core" r="34"/>
      <text x="220" y="-190">{label}</text>
    </g>
  );
}

function fieldNormFromSvg(x, y) {
  return {
    x: Math.min(1, Math.max(0, (x - FIELD_BOUNDS.x0) / (FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0))),
    y: Math.min(1, Math.max(0, (y - FIELD_BOUNDS.y0) / (FIELD_BOUNDS.y1 - FIELD_BOUNDS.y0))),
  };
}

// Robot pip rendered as an SVG group, positioned by normalized coords.
// `size` is the pip size in image-space units (the SVG viewBox).
function RobotPip({ x, y, team, alliance, heading = 0, trail = [], faded = false, size = 110, showLabel = true, labelScale = 1, calloutLabel = false }) {
  const { cx, cy } = fcoord(x, y);
  const color = alliance === "red" ? "var(--red)" : alliance === "blue" ? "var(--blue)" : "var(--accent)";
  const calloutDir = alliance === "blue" ? 1 : -1;
  const calloutX = calloutDir * size * 2.2;
  const calloutY = -size * 0.62;
  const calloutWidth = size * 2.6;
  const calloutHeight = size * 1.0;
  const calloutTextY = calloutY + calloutHeight / 2 + size * 0.11;
  const trailSegments = [];
  for (let i = 1; i < trail.length; i += 1) {
    const a = trail[i - 1];
    const b = trail[i];
    const ca = fcoord(a.x, a.y);
    const cb = fcoord(b.x, b.y);
    const dt = Math.max(0.05, (b.video_ts ?? i) - (a.video_ts ?? i - 1));
    const speed = Math.hypot(b.x - a.x, b.y - a.y) / dt;
    const age = i / Math.max(1, trail.length - 1);
    trailSegments.push({
      key: `${i}-${a.video_ts ?? i}`,
      x1: ca.cx,
      y1: ca.cy,
      x2: cb.cx,
      y2: cb.cy,
      width: size * (0.045 + Math.min(0.08, speed * 0.18)),
      opacity: 0.12 + age * 0.5,
    });
  }
  return (
    <g opacity={faded ? 0.35 : 1} style={{transition:"opacity 200ms"}}>
      {trail.length > 1 && (
        <g>
          {trailSegments.map(seg => (
            <line
              key={seg.key}
              x1={seg.x1}
              y1={seg.y1}
              x2={seg.x2}
              y2={seg.y2}
              stroke={color}
              strokeWidth={seg.width}
              strokeOpacity={seg.opacity}
              strokeLinecap="round"
            />
          ))}
        </g>
      )}
      <g transform={`translate(${cx} ${cy})`}>
        <rect x={-size/2} y={-size/2} width={size} height={size} rx={size * 0.14}
              fill={color} stroke="white" strokeOpacity="0.85" strokeWidth={size * 0.07}/>
        {showLabel && !calloutLabel && (
          <text x="0" y={size * 0.18} textAnchor="middle"
                fontSize={size * 0.46 * labelScale} fontFamily="Geist Mono"
                fontWeight="600" fill="white">{team}</text>
        )}
        {showLabel && calloutLabel && (
          <g>
            <line
              x1={calloutDir * size * 0.58}
              y1={0}
              x2={calloutX - calloutDir * calloutWidth * 0.52}
              y2={calloutY + calloutHeight * 0.5}
              stroke={color}
              strokeWidth={size * 0.06}
              strokeLinecap="round"
              strokeOpacity="0.9"
            />
            <rect
              x={calloutX - calloutWidth / 2}
              y={calloutY}
              width={calloutWidth}
              height={calloutHeight}
              rx={size * 0.16}
              fill="oklch(0.12 0.004 245 / 0.92)"
              stroke={color}
              strokeWidth={size * 0.055}
            />
            <g transform={`translate(${calloutX} ${calloutTextY})`}>
              <text
                x="0"
                y="0"
                textAnchor="middle"
                dominantBaseline="central"
                alignmentBaseline="middle"
                fontSize={size * 0.48 * labelScale}
                fontFamily="Geist Mono"
                fontWeight="800"
                fill="white"
              >
                {team}
              </text>
            </g>
          </g>
        )}
      </g>
    </g>
  );
}

// Heatmap layer — smooth radial density, not bucketed tiles.
function HeatmapLayer({ points }) {
  const bins = React.useMemo(() => {
    const grouped = new Map();
    for (const p of points || []) {
      if (p.x == null || p.y == null) continue;
      const x = Math.max(0, Math.min(1, Number(p.x)));
      const y = Math.max(0, Math.min(1, Number(p.y)));
      const key = `${Math.round(x * 120)}:${Math.round(y * 64)}`;
      const prev = grouped.get(key) || { x: 0, y: 0, w: 0 };
      const weight = Math.max(0.2, Math.min(1.5, Number(p.w ?? p.conf ?? 1)));
      grouped.set(key, { x: prev.x + x * weight, y: prev.y + y * weight, w: prev.w + weight });
    }
    const values = [...grouped.values()].map(v => ({ x: v.x / v.w, y: v.y / v.w, w: v.w }));
    const max = Math.max(1, ...values.map(v => v.w));
    return values.map(v => ({ ...v, heat: Math.pow(v.w / max, 0.42) }));
  }, [points]);

  if (!bins.length) return null;
  const radius = (FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0) * 0.041;
  return (
    <g style={{ mixBlendMode: "normal" }}>
      <defs>
        <radialGradient id="heatmapWarmGlow">
          <stop offset="0%" stopColor="#e85a36" stopOpacity="0.72"/>
          <stop offset="32%" stopColor="#ef9a2a" stopOpacity="0.48"/>
          <stop offset="66%" stopColor="#efd56a" stopOpacity="0.22"/>
          <stop offset="100%" stopColor="#fff2a8" stopOpacity="0"/>
        </radialGradient>
        <filter id="heatmapSoften" x="-35%" y="-35%" width="170%" height="170%">
          <feGaussianBlur stdDeviation="2.6"/>
        </filter>
      </defs>
      <g filter="url(#heatmapSoften)">
        {bins.map((p, i) => (
          <circle
            key={i}
            cx={FIELD_BOUNDS.x0 + p.x * (FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0)}
            cy={FIELD_BOUNDS.y0 + p.y * (FIELD_BOUNDS.y1 - FIELD_BOUNDS.y0)}
            r={radius * (0.68 + p.heat * 0.56)}
            fill="url(#heatmapWarmGlow)"
            opacity={0.28 + p.heat * 0.3}
          />
        ))}
      </g>
    </g>
  );
}

window.FieldSchematic = FieldSchematic;
window.RobotPip = RobotPip;
window.HeatmapLayer = HeatmapLayer;
window.fcoord = fcoord;
window.FIELD_BOUNDS = FIELD_BOUNDS;

let backendSnapshotRefresh = () => {
  window.dispatchEvent(new Event("backend-snapshot-refresh"));
};

function requestBackendSnapshotRefresh() {
  backendSnapshotRefresh();
}

function youtubeWatchUrl(videoKey) {
  const key = String(videoKey || "").trim();
  if (!key) return "";
  return `https://www.youtube.com/watch?v=${encodeURIComponent(key)}`;
}

function latestCalibrationForEvent(eventId) {
  const eventKey = String(eventId || "");
  if (!eventKey) return null;
  return CALIBRATIONS
    .filter(calibration => !calibration?.draft && calibration.event_id === eventKey && calibration.id)
    .slice()
    .sort((a, b) => {
      const bTime = Date.parse(b.created || b.updated || "") || 0;
      const aTime = Date.parse(a.created || a.updated || "") || 0;
      return bTime - aTime || String(b.id).localeCompare(String(a.id));
    })[0] || null;
}

async function startYoutubeTrackingJobForMatch(match) {
  const video = match?.youtubeVideos?.find(item => item?.type === "youtube" && item?.key) || match?.youtubeVideos?.[0];
  const sourceUrl = youtubeWatchUrl(video?.key);
  if (!match?.id || !sourceUrl) {
    throw new Error("This match does not have a YouTube video to track.");
  }

  const settingsRes = await fetch("/api/settings");
  const settingsData = settingsRes.ok ? await settingsRes.json() : {};
  const defaults = settingsData.inference || settingsData.inference_defaults || {};
  const modelId = defaults.default_model_id || LOCAL_RF_DETR_LARGE_ID;
  const modelInfo = settingsData.model || {};
  const modelPath = modelId === LOCAL_RF_DETR_LARGE_ID
    ? modelInfo.rfdetr_large_path || null
    : modelId === LOCAL_RF_DETR_SMALL_ID
      ? modelInfo.rfdetr_small_path || null
      : null;
  const calibration = latestCalibrationForEvent(match.event_id);
  const calibrationId = calibration?.id || null;

  const res = await fetch("/api/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      source_type: "youtube",
      event_key: match.event_id || null,
      match_key: match.id,
      source_url: sourceUrl,
      upload_path: null,
      calibration_id: calibrationId,
      model_id: modelId,
      params: {
        model_path: modelPath,
        confidence: typeof defaults.confidence === "number" ? defaults.confidence : 0.5,
        iou_threshold: typeof defaults.iou_threshold === "number" ? defaults.iou_threshold : 0.55,
        max_fps: typeof defaults.max_fps === "number" ? defaults.max_fps : 20,
        max_width: typeof defaults.max_width === "number" ? defaults.max_width : 960,
        tracker: defaults.tracker || "frc-anchor-hybrid",
        detect_match_bounds: true,
        auto_pair_schedule: true,
        write_annotated_mp4: true,
        save_raw_detections_json: false,
        calibration_mode: calibrationId ? "existing" : "none",
        calibration_id: calibrationId,
      },
    }),
  });
  if (!res.ok) throw new Error(`Queue failed (${res.status})`);
  const queued = await res.json();
  if (!queued?.job_id) throw new Error("Queue succeeded but did not return a job id.");
  return queued.job_id;
}


// ===== view-library.jsx =====
// src/view-library.jsx — Home, Events, Event detail, Matches, Match detail, Teams, Team detail

// ─── Home / Library ──────────────────────────────────────────
function HomeView({ navigate, variant, onVariantChange }) {
  const live = EVENTS.find(e => e.status === "live");
  const upcoming = EVENTS.filter(e => e.status === "upcoming").slice(0, 4);
  const recentJobs = JOBS.slice(0, 6);
  const recentMatches = MATCHES.filter(m => m.tracked).slice(-6).reverse();
  const totals = {
    events: EVENTS.filter(e => e.status !== "upcoming").length,
    matches: MATCHES.filter(m => m.tracked).length,
    teams: TEAMS.length,
    jobs_running: JOBS.filter(isActiveJob).length,
  };

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Library</h1>
          <div className="lede">Backend-backed events, matches, teams, and jobs.</div>
        </div>
        <div className="tail">
          <Segmented value={variant} onChange={onVariantChange} items={[
            { id: "split", label: "Split", icon: "splitview" },
            { id: "wide",  label: "Wide", icon: "widetable" },
          ]}/>
          <button className="btn" onClick={requestBackendSnapshotRefresh}><Icon name="reload" size={12}/> Refresh</button>
          <button className="btn primary" onClick={() => navigate({ view: "jobs", new: true })}>
            <Icon name="plus" size={12}/> New job
          </button>
        </div>
      </div>

      {/* Stat strip */}
      <div className="stat-strip" style={{ borderBottom: "1px solid var(--border)" }}>
        <div className="stat"><div className="l">Events tracked</div><div className="v">{totals.events}</div><div className="d">of {EVENTS.length} loaded</div></div>
        <div className="stat"><div className="l">Matches tracked</div><div className="v">{totals.matches}</div><div className="d">across {totals.events} events</div></div>
        <div className="stat"><div className="l">Teams in roster</div><div className="v">{totals.teams}</div><div className="d">from backend cache</div></div>
        <div className="stat"><div className="l">Active jobs</div><div className="v">{totals.jobs_running}</div><div className="d">remote requests + pulled jobs</div></div>
        <div className="stat"><div className="l">Calibrations</div><div className="v">{CALIBRATIONS.filter(c=>!c.draft).length}</div><div className="d">local changes sync upstream</div></div>
        <div className="stat"><div className="l">Storage</div><div className="v">—</div><div className="d">waiting for backend scan</div></div>
      </div>

      <div className="view-body" style={{ padding: 12 }}>
        {variant === "split" ? <HomeSplit live={live} upcoming={upcoming} recentJobs={recentJobs} recentMatches={recentMatches} navigate={navigate}/>
                              : <HomeWide live={live} navigate={navigate}/>}
      </div>
    </>
  );
}

function HomeSplit({ live, upcoming, recentJobs, recentMatches, navigate }) {
  const topTeams = TEAMS.filter(team => Number(team.tracked || 0) > 0).slice(0, 6);
  const showUpcoming = upcoming.length > 0;
  const showJobs = recentJobs.length > 0;
  const showRecentMatches = recentMatches.length > 0;
  const showTopTeams = topTeams.length > 0;
  const jobsWide = showJobs && (!showUpcoming || recentJobs.some(job => String(job.filename || "").length > 48));
  return (
    <div className="home-dashboard-grid">
        {/* Live event */}
        {live && (
          <div className="panel home-panel-wide">
            <div className="hd">
              <Pill kind="err">live</Pill>
              <span style={{ fontWeight: 600 }}>{live.name}</span>
              <span className="muted">· {live.venue} · {live.city}</span>
              <span className="tail">
                <span className="muted">{live.matches_played}/{live.matches_total} played · {live.tracked} tracked</span>
                <button className="btn sm" onClick={() => navigate({ view: "event", id: live.id })}>
                  Open <Icon name="chevr" size={10}/>
                </button>
              </span>
            </div>
            <table className="tbl">
              <thead><tr>
                <th style={{ width: 90 }}>Match</th><th>Time</th>
                <th>Red alliance</th><th>Blue alliance</th>
                <th style={{ width: 90 }}>Score</th><th style={{ width: 110 }}>Tracking</th>
                <th style={{ width: 40 }}/>
              </tr></thead>
              <tbody>
                {matchesOf(live.id).slice(-7).reverse().map(m => (
                  <tr key={m.id} onClick={() => navigate({ view: "match", id: m.id })}>
                    <td><span className="mono">{m.label}</span></td>
                    <td className="muted">{m.time}</td>
                    <td><AllianceRow alliance="red" teams={m.red}/></td>
                    <td><AllianceRow alliance="blue" teams={m.blue}/></td>
                    <td>{m.played
                        ? <ScoreCell r={m.rScore} b={m.bScore}/>
                        : <span className="dash">—</span>}</td>
                    <td>{m.tracked ? <Pill kind="ok">tracked</Pill>
                                   : m.played ? <Pill kind="warn">untracked</Pill>
                                              : <Pill kind="gray">scheduled</Pill>}</td>
                    <td className="muted"><Icon name="chevr" size={11}/></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Upcoming events */}
        {showUpcoming && (
        <div className={`panel ${upcoming.length > 2 ? "home-panel-wide" : ""}`}>
          <div className="hd">Upcoming events <span className="tail muted">next 30 days</span></div>
          <table className="tbl home-jobs-table">
            <thead><tr>
              <th style={{ width: 80 }}>Code</th><th>Event</th><th>Dates</th>
              <th>Venue</th><th style={{ width: 90 }}>Teams</th><th style={{ width: 110 }}>Status</th><th style={{ width: 40 }}/>
            </tr></thead>
            <tbody>
              {upcoming.map(e => (
                <tr key={e.id} onClick={() => navigate({ view: "event", id: e.id })}>
                  <td><span className="mono muted">{e.code}</span></td>
                  <td>{e.name}</td>
                  <td className="muted mono">{e.start}{e.end !== e.start ? ` → ${e.end.slice(5)}` : ""}</td>
                  <td className="muted">{e.venue}</td>
                  <td className="mono">{e.teams}</td>
                  <td>{e.calibrated ? <Pill kind="ok">calibrated</Pill> : <Pill kind="gray">not calibrated</Pill>}</td>
                  <td className="muted"><Icon name="chevr" size={11}/></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        )}

        {showJobs && (
        <div className={`panel home-panel-jobs ${jobsWide ? "home-panel-wide" : ""}`}>
          <div className="hd">Active jobs
            <span className="tail">
              <button className="btn sm ghost" onClick={()=>navigate({view:"jobs"})}>All jobs <Icon name="chevr" size={10}/></button>
            </span>
          </div>
          <table className="tbl">
            <thead><tr><th>Source</th><th style={{ width: 110 }}>Status</th><th style={{ width: 110 }}>Progress</th></tr></thead>
            <tbody>
              {recentJobs.map(j => (
                <tr key={j.id} onClick={() => navigate({ view: "job", id: j.id })}>
                  <td>
                    <div className="home-job-source">
                      <Icon name={j.source === "youtube" ? "link" : "upload"} size={12}/>
                      <span className="truncate" title={j.filename}>{j.filename}</span>
                    </div>
                    <div className="muted mono home-job-meta">{j.match.toUpperCase()} · {j.id}</div>
                  </td>
                  <td><StatusPill status={j.status}/></td>
                  <td>
                    <div className="cellbar">
                      <Meter value={j.progress} tone={j.status==="failed"?"err":j.status==="complete"?"ok":""}/>
                      <span className="v">{Math.round(j.progress*100)}%</span>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        )}

        {showRecentMatches && (
        <div className="panel">
          <div className="hd">Recently tracked
            <span className="tail muted">last 6 matches</span>
          </div>
          <table className="tbl jobs-table">
            <thead><tr><th>Match</th><th>Event</th><th style={{ width: 90 }}>Score</th></tr></thead>
            <tbody>
              {recentMatches.map(m => {
                const ev = getEvent(m.event_id);
                return (
                  <tr key={m.id} onClick={() => navigate({ view: "match", id: m.id })}>
                    <td><span className="mono">{m.label}</span></td>
                    <td className="muted">{ev?.code}</td>
                    <td><ScoreCell r={m.rScore} b={m.bScore}/></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        )}

        {showTopTeams && (
        <div className="panel">
          <div className="hd">Top teams by data <span className="tail muted">tracked frames</span></div>
          <table className="tbl">
            <thead><tr><th style={{ width: 60 }}>#</th><th>Team</th><th style={{ width: 90 }}>Frames</th></tr></thead>
            <tbody>
              {topTeams.map(t => (
                <tr key={t.num} onClick={() => navigate({ view: "team", id: t.num })}>
                  <td><span className="mono">{t.num}</span></td>
                  <td>{t.name}</td>
                  <td className="mono">{(t.tracked*1000).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        )}
    </div>
  );
}

function HomeWide({ live, navigate }) {
  const all = [...MATCHES].filter(m=>m.played).reverse().slice(0, 60);
  return (
    <div className="panel">
      <div className="hd">
        All recent matches
        <span className="tail">
          <span className="muted">scope:</span>
          <Segmented value="all" onChange={()=>{}} items={[
            { id: "all", label: "All events" },
            { id: "live", label: live?.code || "—" },
          ]}/>
        </span>
      </div>
      <table className="tbl home-wide-table">
        <thead><tr>
          <th style={{ width: 70 }}>Event</th>
          <th style={{ width: 80 }}>Match</th>
          <th style={{ width: 130 }}>Time</th>
          <th>Red alliance</th>
          <th>Blue alliance</th>
          <th style={{ width: 100 }}>Score</th>
          <th style={{ width: 110 }}>Tracking</th>
          <th style={{ width: 90 }}>Calibration</th>
          <th style={{ width: 50 }}/>
        </tr></thead>
        <tbody>
          {all.map(m => {
            const ev = getEvent(m.event_id);
            return (
              <tr key={m.id} onClick={()=>navigate({view:"match", id:m.id})}>
                <td><span className="mono muted">{ev?.code}</span></td>
                <td><span className="mono">{m.label}</span></td>
                <td className="muted mono">{m.time}</td>
                <td><AllianceRow alliance="red" teams={m.red}/></td>
                <td><AllianceRow alliance="blue" teams={m.blue}/></td>
                <td><ScoreCell r={m.rScore} b={m.bScore}/></td>
                <td>{m.tracked ? <Pill kind="ok">tracked</Pill> : <Pill kind="warn">untracked</Pill>}</td>
                <td>{m.calibrated ? <span className="mono muted">cal_insmi…</span> : <span className="dash">—</span>}</td>
                <td className="muted"><Icon name="chevr" size={11}/></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function AllianceRow({ alliance, teams }) {
  return (
    <div className={`alliance ${alliance}`}>
      {teams.map((n, i) => (
        <React.Fragment key={n + "-" + i}>
          <span className="mono team-link" style={{ minWidth: 38 }}>{n}</span>
          {i < teams.length - 1 && <span style={{ color: "var(--border-2)" }}>·</span>}
        </React.Fragment>
      ))}
    </div>
  );
}

function ScoreCell({ r, b }) {
  if (r == null) return <span className="dash">—</span>;
  const rW = r > b;
  return (
    <span className="mono" style={{ display: "inline-flex", gap: 6 }}>
      <span style={{ color: "var(--red)",  fontWeight: rW ? 600 : 400 }}>{r}</span>
      <span style={{ color: "var(--text-4)" }}>–</span>
      <span style={{ color: "var(--blue)", fontWeight: !rW ? 600 : 400 }}>{b}</span>
    </span>
  );
}

// ─── Events list ─────────────────────────────────────────────
function EventsView({ navigate }) {
  const [statusFilter, setStatusFilter] = React.useState("all");
  const items = EVENTS.filter(e => statusFilter === "all" ? true : e.status === statusFilter);
  return (
    <>
      <div className="view-head">
        <div>
          <h1>Events</h1>
          <div className="lede">{EVENTS.length} events · {EVENTS.filter(e=>e.status!=="upcoming").length} have data</div>
        </div>
        <div className="tail">
          <button className="btn" onClick={requestBackendSnapshotRefresh}><Icon name="reload" size={12}/> Refresh</button>
          <button className="btn"><Icon name="plus" size={12}/> Add event</button>
        </div>
      </div>
      <div className="filterbar">
        <Segmented value={statusFilter} onChange={setStatusFilter} items={[
          { id: "all", label: "All", count: EVENTS.length },
          { id: "live", label: "Live", count: EVENTS.filter(e=>e.status==="live").length },
          { id: "complete", label: "Complete", count: EVENTS.filter(e=>e.status==="complete").length },
          { id: "upcoming", label: "Upcoming", count: EVENTS.filter(e=>e.status==="upcoming").length },
        ]}/>
        <span className="grow"/>
        <button className="btn sm ghost"><Icon name="sort" size={12}/> Sort: Date desc</button>
      </div>
      <div className="view-body">
        <table className="tbl">
          <thead><tr>
            <th style={{ width: 80 }}>Code</th>
            <th>Event</th>
            <th style={{ width: 160 }}>Dates</th>
            <th>Venue</th>
            <th style={{ width: 80 }}>Teams</th>
            <th style={{ width: 130 }}>Matches</th>
            <th style={{ width: 110 }}>Tracking</th>
            <th style={{ width: 110 }}>Calibration</th>
            <th style={{ width: 100 }}>Status</th>
            <th style={{ width: 40 }}/>
          </tr></thead>
          <tbody>
            {items.map(e => (
              <tr key={e.id} onClick={() => navigate({ view: "event", id: e.id })}>
                <td><span className="mono muted">{e.code}</span></td>
                <td>
                  <div style={{ fontWeight: 500 }}>{e.name}</div>
                  <div className="muted" style={{ fontSize: 11 }}>{e.city}</div>
                </td>
                <td className="muted mono">{e.start}{e.end !== e.start ? ` → ${e.end.slice(5)}` : ""}</td>
                <td className="muted">{e.venue}</td>
                <td className="mono">{e.teams || <span className="dash">—</span>}</td>
                <td>
                  {e.matches_total ? (
                    <div className="cellbar">
                      <Meter value={e.matches_played/e.matches_total} tone={e.status==="complete"?"ok":""} width={70}/>
                      <span className="v">{e.matches_played}/{e.matches_total}</span>
                    </div>
                  ) : <span className="dash">—</span>}
                </td>
                <td>
                  {e.tracked > 0 ? (
                    <div className="cellbar">
                      <Meter value={e.tracked / Math.max(1,e.matches_played)} tone="ok" width={50}/>
                      <span className="v">{e.tracked}</span>
                    </div>
                  ) : <span className="dash">—</span>}
                </td>
                <td>{e.calibrated ? <Pill kind="ok">ready</Pill> : <Pill kind="gray">none</Pill>}</td>
                <td><StatusPill status={e.status}/></td>
                <td className="muted"><Icon name="chevr" size={11}/></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

// ─── Event detail ────────────────────────────────────────────
function EventDetailView({ id, navigate }) {
  const ev = getEvent(id);
  const all = matchesOf(id);
  const [tab, setTab] = React.useState("matches");
  const [matchFilter, setMatchFilter] = React.useState("all");
  const [teamFilter, setTeamFilter] = React.useState("");
  const [sortDirection, setSortDirection] = React.useState("asc");
  const [syncingEvent, setSyncingEvent] = React.useState(false);
  const [startingMatchId, setStartingMatchId] = React.useState("");
  if (!ev) return <Empty title="Event not found"/>;

  const jobForMatch = (match) => JOBS.find(job => job.match === match.id || job.match === match.key);
  const teamQuery = teamFilter.trim();
  const matchSortValue = (match) => {
    const levelOrder = { qm: 10, ef: 20, qf: 30, sf: 40, f: 50 };
    return [
      levelOrder[match.level] ?? 90,
      Number(match.set_number || 0),
      Number(match.number || 0),
    ];
  };
  const filtered = all
    .filter(m => {
      if (matchFilter === "tracked") return m.tracked;
      if (matchFilter === "untracked") return m.played && !m.tracked;
      if (matchFilter === "upcoming") return !m.played;
      return true;
    })
    .filter(m => {
      if (!teamQuery) return true;
      return [...m.red, ...m.blue].some(team => String(team).includes(teamQuery));
    })
    .slice()
    .sort((a, b) => {
      const aValue = matchSortValue(a);
      const bValue = matchSortValue(b);
      const result = aValue[0] - bValue[0] || aValue[1] - bValue[1] || aValue[2] - bValue[2];
      return sortDirection === "asc" ? result : -result;
    });

  const eventTeams = [...new Set(all.flatMap(m => [...m.red, ...m.blue]))].sort((a,b) => a-b);
  const resyncEvent = async () => {
    setSyncingEvent(true);
    try {
      const res = await fetch(`/api/tba/events/${ev.id}/sync`, { method: "POST" });
      const data = await res.json();
      if (data.ok) {
        toast.success("Event synced from TBA", { description: `${data.matches} matches · ${data.teams} teams` });
        requestBackendSnapshotRefresh();
      } else {
        toast.error("Event sync failed", { description: data.message || "Check TBA key and internet" });
      }
    } catch (error) {
      toast.error("Event sync failed", { description: String(error.message || error) });
    } finally {
      setSyncingEvent(false);
    }
  };
  const startMatchTracking = async (match) => {
    if (startingMatchId) return;
    setStartingMatchId(match.id);
    try {
      await startYoutubeTrackingJobForMatch(match);
      toast.success("Tracking job queued", { description: `${match.label} is downloading from YouTube.` });
      requestBackendSnapshotRefresh();
    } catch (error) {
      toast.error("Could not start tracking", { description: String(error.message || error) });
    } finally {
      setStartingMatchId("");
    }
  };

  return (
    <>
      <div className="view-head">
        <div>
          <div className="row" style={{ gap: 8 }}>
            <span className="mono" style={{ color: "var(--accent)", fontSize: 12 }}>{ev.code}</span>
            <StatusPill status={ev.status}/>
            {ev.official && <Pill kind="gray">official</Pill>}
            {ev.district && <Pill kind="gray">district</Pill>}
          </div>
          <h1 style={{ marginTop: 4 }}>{ev.name}</h1>
          <div className="lede">{ev.venue} · {ev.city} · {ev.start}{ev.end !== ev.start ? ` → ${ev.end}` : ""}</div>
        </div>
        <div className="tail">
          <button className="btn" onClick={() => window.open(`https://www.thebluealliance.com/event/${ev.id}`, "_blank", "noopener,noreferrer")}><Icon name="open" size={12}/> Open on TBA</button>
          <button className="btn" onClick={resyncEvent} disabled={syncingEvent}>
            <Icon name="reload" size={12}/> {syncingEvent ? "Syncing..." : "Re-sync schedule"}
          </button>
          <button className="btn primary" onClick={() => navigate({ view: "jobs", new: true, event: ev.id })}>
            <Icon name="plus" size={12}/> Track match
          </button>
        </div>
      </div>

      <div className="stat-strip" style={{ borderBottom: "1px solid var(--border)" }}>
        <div className="stat"><div className="l">Matches scheduled</div><div className="v">{ev.matches_total}</div></div>
        <div className="stat"><div className="l">Matches played</div><div className="v">{ev.matches_played}</div><div className="d">{Math.round(ev.matches_played/Math.max(1,ev.matches_total)*100)}% of schedule</div></div>
        <div className="stat"><div className="l">Tracked</div><div className="v">{ev.tracked}</div><div className="d up">{ev.matches_played - ev.tracked} untracked</div></div>
        <div className="stat"><div className="l">Teams</div><div className="v">{ev.teams}</div></div>
        <div className="stat"><div className="l">Calibration</div><div className="v" style={{ fontSize: 13 }}>{ev.calibrated ? "cal_insmi_cam1" : "Not configured"}</div><div className="d">{ev.calibrated ? "RMS 0.84 px · 12 points" : "Set up before tracking"}</div></div>
      </div>

      <Tabs value={tab} onChange={setTab} items={[
        { id: "matches", label: "Matches", count: all.length },
        { id: "teams", label: "Teams", count: eventTeams.length },
        { id: "calibrations", label: "Calibrations", count: CALIBRATIONS.filter(c => c.event_id === ev.id).length },
        { id: "rankings", label: "Rankings", count: ev.teams },
      ]}/>

      {tab === "matches" && (
        <>
          <div className="filterbar">
            <Segmented value={matchFilter} onChange={setMatchFilter} items={[
              { id: "all", label: "All", count: all.length },
              { id: "tracked", label: "Tracked", count: all.filter(m=>m.tracked).length },
              { id: "untracked", label: "Untracked", count: all.filter(m=>m.played && !m.tracked).length },
              { id: "upcoming", label: "Upcoming", count: all.filter(m=>!m.played).length },
            ]}/>
            <span className="grow"/>
            <input
              className="input"
              value={teamFilter}
              onChange={e => setTeamFilter(e.target.value.replace(/[^\d]/g, ""))}
              placeholder="Filter by team #"
              style={{ width: 140 }}
              aria-label="Filter event matches by team number"
            />
            <button className="btn sm" onClick={() => setSortDirection(value => value === "asc" ? "desc" : "asc")}>
              <Icon name="sort" size={12}/> Match # {sortDirection === "asc" ? "↑" : "↓"}
            </button>
          </div>
          <div className="view-body">
            <table className="tbl">
              <thead><tr>
                <th style={{ width: 80 }}>Match</th>
                <th style={{ width: 130 }}>Time</th>
                <th>Red alliance</th>
                <th>Blue alliance</th>
                <th style={{ width: 100 }}>Score</th>
                <th style={{ width: 160 }}>Tracking</th>
                <th style={{ width: 120 }}>Video</th>
                <th style={{ width: 40 }}/>
              </tr></thead>
              <tbody>
                {filtered.map(m => {
                  const matchJob = jobForMatch(m);
                  const hasMatchJob = !!matchJob || startingMatchId === m.id;
                  const canStartFromYoutube = !hasMatchJob && !m.tracked && m.played && m.youtubeVideos?.length;
                  const isStarting = startingMatchId === m.id;
                  return (
                  <tr key={m.id} onClick={() => navigate({ view: "match", id: m.id })}>
                    <td><span className="mono">{m.label}</span></td>
                    <td className="muted mono">{m.time}</td>
                    <td><AllianceRow alliance="red" teams={m.red}/></td>
                    <td><AllianceRow alliance="blue" teams={m.blue}/></td>
                    <td>{m.played ? <ScoreCell r={m.rScore} b={m.bScore}/> : <span className="dash">—</span>}</td>
                    <td>
                      {isStarting ? (
                        <Pill kind="warn">queueing</Pill>
                      ) : matchJob ? (
                        <div className="job-progress compact-progress">
                          <StatusPill status={matchJob.status}/>
                          <Meter value={matchJob.progress || 0} tone={matchJob.status==="failed"?"err":matchJob.status==="complete"?"ok":""} width={54}/>
                          <span className="pct">{Math.round((matchJob.progress || 0) * 100)}%</span>
                        </div>
                      ) : m.tracked ? <Pill kind="ok">tracked</Pill> :
                        m.played ? <Pill kind="warn">untracked</Pill> :
                                   <Pill kind="gray">scheduled</Pill>}
                    </td>
                    <td>
                      {canStartFromYoutube ? (
                        <button
                          className="btn sm"
                          disabled={!!startingMatchId}
                          onClick={(event) => {
                            event.stopPropagation();
                            startMatchTracking(m);
                          }}
                        >
                          <Icon name={isStarting ? "spinner" : "link"} size={10}/> {isStarting ? "Starting..." : "Start"}
                        </button>
                      ) : matchJob
                        ? <button
                            className="btn sm ghost"
                            onClick={(event) => {
                              event.stopPropagation();
                              navigate({ view: "job", id: matchJob.id });
                            }}
                          >
                            <Icon name="job" size={10}/> Job
                          </button>
                        : m.tracked
                          ? <span className="muted" style={{ display: "inline-flex", gap: 4, alignItems: "center" }}><Icon name="play" size={10}/> mp4 + youtube</span>
                          : m.played ? <span className="muted" style={{ display: "inline-flex", gap: 4, alignItems: "center" }}><Icon name="link" size={10}/> youtube</span>
                                   : <span className="dash">—</span>}
                    </td>
                    <td className="muted"><Icon name="chevr" size={11}/></td>
                  </tr>
                );})}
              </tbody>
            </table>
          </div>
        </>
      )}

      {tab === "teams" && (
        <div className="view-body">
          <table className="tbl">
            <thead><tr>
              <th style={{ width: 90 }}>Team</th>
              <th>Name</th>
              <th>City</th>
              <th style={{ width: 110 }}>Matches at event</th>
              <th style={{ width: 110 }}>Tracked</th>
              <th style={{ width: 110 }}>Avg conf.</th>
              <th style={{ width: 40 }}/>
            </tr></thead>
            <tbody>
              {eventTeams.map(num => {
                const t = getTeam(num);
                if (!t) return null;
                const played = all.filter(m => m.red.includes(num) || m.blue.includes(num));
                const tracked = played.filter(m => m.tracked);
                return (
                  <tr key={num} onClick={() => navigate({ view: "team", id: num })}>
                    <td><span className="mono" style={{ fontWeight: 600 }}>{t.num}</span></td>
                    <td>{t.name}</td>
                    <td className="muted">{t.city}</td>
                    <td className="mono">{played.length}</td>
                    <td>
                      <div className="cellbar">
                        <Meter value={tracked.length/Math.max(1,played.length)} tone="ok" width={60}/>
                        <span className="v">{tracked.length}/{played.length}</span>
                      </div>
                    </td>
                    <td><span className="mono">{(0.78 + (num%9)/100).toFixed(2)}</span></td>
                    <td className="muted"><Icon name="chevr" size={11}/></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {tab === "calibrations" && (
        <CalibrationsTableInline eventId={ev.id} navigate={navigate}/>
      )}

      {tab === "rankings" && (
        <div className="view-body">
          <table className="tbl">
            <thead><tr>
              <th style={{ width: 50 }}>#</th><th style={{ width: 90 }}>Team</th><th>Name</th>
              <th style={{ width: 70 }}>W-L-T</th><th style={{ width: 70 }}>RP</th><th style={{ width: 70 }}>OPR</th><th style={{ width: 70 }}>DPR</th>
              <th style={{ width: 100 }}>Avg score</th>
            </tr></thead>
            <tbody>
              {TEAMS.slice(0,12).map((t,i) => (
                <tr key={t.num} onClick={()=>navigate({view:"team", id:t.num})}>
                  <td className="mono">{i+1}</td>
                  <td><span className="mono">{t.num}</span></td>
                  <td>{t.name}</td>
                  <td className="mono">{8-Math.floor(i/2)}-{Math.floor(i/3)}-0</td>
                  <td className="mono">{(2.4 - i*0.08).toFixed(2)}</td>
                  <td className="mono">{t.opr.toFixed(1)}</td>
                  <td className="mono">{(38 - i*0.5).toFixed(1)}</td>
                  <td className="mono">{Math.round(120 - i*3.2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

// ─── Matches list ────────────────────────────────────────────
function MatchesView({ navigate }) {
  const [eventFilter, setEventFilter] = React.useState("2026insmi");
  const [trackedOnly, setTrackedOnly] = React.useState(false);
  const all = MATCHES.filter(m => eventFilter === "all" ? true : m.event_id === eventFilter)
                     .filter(m => !trackedOnly || m.tracked);
  return (
    <>
      <div className="view-head">
        <div>
          <h1>Matches</h1>
          <div className="lede">Across all events · search by team or match number</div>
        </div>
        <div className="tail">
          <button className="btn"><Icon name="download" size={12}/> Export CSV</button>
          <button className="btn primary" onClick={() => navigate({ view: "jobs", new: true })}>
            <Icon name="plus" size={12}/> Track match
          </button>
        </div>
      </div>

      <div className="filterbar">
        <label className="row" style={{ gap: 6 }}>
          <span className="muted" style={{ fontSize: 11 }}>EVENT</span>
          <select className="input" value={eventFilter} onChange={e=>setEventFilter(e.target.value)} style={{ width: 220 }}>
            <option value="all">All events</option>
            {EVENTS.filter(e=>e.matches_played > 0).map(e => <option key={e.id} value={e.id}>{e.code} — {e.name}</option>)}
          </select>
        </label>
        <FilterChip onRemove={()=>{}}>Team includes <span className="mono">6328</span></FilterChip>
        <Checkbox checked={trackedOnly} onChange={setTrackedOnly}>Tracked only</Checkbox>
        <span className="grow"/>
        <span className="muted mono">{all.length} matches</span>
      </div>

      <div className="view-body">
        <table className="tbl">
          <thead><tr>
            <th style={{ width: 80 }}>Event</th>
            <th style={{ width: 80 }}>Match</th>
            <th style={{ width: 130 }}>Time</th>
            <th>Red</th>
            <th>Blue</th>
            <th style={{ width: 100 }}>Score</th>
            <th style={{ width: 110 }}>Tracking</th>
            <th style={{ width: 90 }}>Conf.</th>
            <th style={{ width: 40 }}/>
          </tr></thead>
          <tbody>
            {all.slice(0, 200).map(m => {
              const ev = getEvent(m.event_id);
              return (
                <tr key={m.id} onClick={()=>navigate({view:"match", id:m.id})}>
                  <td><span className="mono muted">{ev?.code}</span></td>
                  <td><span className="mono">{m.label}</span></td>
                  <td className="muted mono">{m.time}</td>
                  <td><AllianceRow alliance="red" teams={m.red}/></td>
                  <td><AllianceRow alliance="blue" teams={m.blue}/></td>
                  <td>{m.played ? <ScoreCell r={m.rScore} b={m.bScore}/> : <span className="dash">—</span>}</td>
                  <td>{m.tracked ? <Pill kind="ok">tracked</Pill> :
                        m.played ? <Pill kind="warn">untracked</Pill> :
                                   <Pill kind="gray">scheduled</Pill>}</td>
                  <td>{m.tracked ? <span className="mono">{(0.82 + ((m.number*7)%9)/100).toFixed(2)}</span>
                                 : <span className="dash">—</span>}</td>
                  <td className="muted"><Icon name="chevr" size={11}/></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

// ─── Match detail ────────────────────────────────────────────
function MatchDetailView({ id, navigate, route = {} }) {
  const m = getMatch(id);
  if (!m) return <Empty title="Match not found"/>;
  const ev = getEvent(m.event_id);
  const sourceJob = JOBS.find(job => job.status === "complete" && (job.match === m.id || job.match === m.key));
  const trackingJob = JOBS.find(job => job.status === "complete" && hasJobCalibration(job) && (job.match === m.id || job.match === m.key));
  const videoSrc = sourceJob ? `/api/jobs/${encodeURIComponent(sourceJob.id)}/source-video` : null;
  const youtubeSrc = !videoSrc ? youtubeEmbedUrl(m.youtubeVideos?.[0]?.key) : "";
  const { data: detData, loading: detLoading } = useDetections(sourceJob?.id || null);
  const { events: trackEvents, loading: trackEventsLoading } = useTrackEvents(sourceJob?.id || null);
  const videoRef = React.useRef(null);
  const [videoTime, setVideoTime] = React.useState(0);
  const [videoDuration, setVideoDuration] = React.useState(REBUILT_TIMING.total);
  const [playing, setPlaying] = React.useState(false);
  const [calibrationDetails, setCalibrationDetails] = React.useState(null);
  const [tracks, setTracks] = React.useState([]);
  const [startingTracking, setStartingTracking] = React.useState(false);
  const [diagnosticsMode, setDiagnosticsMode] = React.useState(false);
  const [selectedDiagnosticFrame, setSelectedDiagnosticFrame] = React.useState(null);
  const showLocalCrumbs = route.localCrumbs === true;
  const robots = DETECTIONS[m.id] || [];
  const hasTopDown = hasTopDownForMatch(m);
  const vw = detData?.video_width || 1280;
  const vh = detData?.video_height || 720;
  const projectedFrames = React.useMemo(
    () => detData ? rebuildProjectedFieldFrames(detData.frames, calibrationDetails, vw, vh) : [],
    [detData, calibrationDetails, vw, vh],
  );
  const trackedFrames = React.useMemo(
    () => projectedFrames.length
      ? buildMotionTrackedFrames(projectedFrames, vw, vh, [], calibrationDetails?.section_of_interest || null)
      : [],
    [projectedFrames, vw, vh, calibrationDetails],
  );
  const trackAssignments = React.useMemo(() => {
    const byId = new Map();
    for (const track of tracks) {
      if (!track?.track_id || track.ignored) continue;
      const shortId = String(track.track_id).replace(`${sourceJob?.id || ""}_`, "");
      const team = TEAMS.find(t => t.key === track.team_key);
      byId.set(shortId, {
        ...track,
        shortId,
        teamNumber: team?.num || (track.team_key ? String(track.team_key).replace(/^frc/, "") : null),
      });
    }
    return byId;
  }, [tracks, sourceJob?.id]);
  const autoRobots = React.useMemo(() => {
    const fromFrames = buildTopDownRobotsFromFrames(trackedFrames, STRATEGY_AUTO_DURATION, STRATEGY_AUTO_DURATION, 0.3, trackAssignments);
    if (fromFrames.length) return fromFrames;
    return robots.map(robot => {
      const path = (robot.path || []).slice(0, 30);
      return { ...robot, path };
    }).filter(robot => robot.path?.length);
  }, [trackedFrames, trackAssignments, robots]);
  const diagnosticsFieldTime = React.useMemo(() => {
    const frames = detData?.frames || [];
    if (!frames.length) return videoTime;
    let best = frames[0];
    for (const frame of frames) {
      const sourceTs = Number.isFinite(Number(frame.source_video_ts)) ? Number(frame.source_video_ts) : Number(frame.video_ts || 0);
      if (sourceTs > videoTime) break;
      best = frame;
    }
    return Number.isFinite(Number(best?.video_ts)) ? Number(best.video_ts) : videoTime;
  }, [detData?.frames, videoTime]);
  const diagnosticsRobots = React.useMemo(
    () => buildTopDownRobotsFromFrames(trackedFrames, diagnosticsFieldTime, 3.5, 0, trackAssignments),
    [trackedFrames, diagnosticsFieldTime, trackAssignments],
  );
  const diagnosticsGroups = React.useMemo(() => {
    if (!trackEvents.length) return [];
    const frameSourceTs = new Map((detData?.frames || []).map(frame => [
      Number(frame.frame_index),
      Number.isFinite(Number(frame.source_video_ts)) ? Number(frame.source_video_ts) : Number(frame.video_ts || 0),
    ]));
    const groups = new Map();
    for (const event of trackEvents) {
      const frameIndex = Number.isFinite(event.frame_index) ? event.frame_index : -1;
      const sourceVideoTs = frameSourceTs.get(frameIndex) ?? event.video_ts ?? 0;
      const entry = {
        ...event,
        sourceVideoTs,
        summary: diagnosticEventSummary(event, trackAssignments),
        teamNumber: event.short_track_id ? trackAssignments.get(String(event.short_track_id))?.teamNumber : null,
        tone: diagnosticEventTone(event.event_type),
        label: diagnosticEventLabel(event.event_type),
        severity: diagnosticEventSeverity(event.event_type),
        focus: diagnosticEventFocusPoint(event),
      };
      const key = `${frameIndex}`;
      if (!groups.has(key)) {
        groups.set(key, {
          frameIndex,
          sourceVideoTs,
          events: [],
        });
      }
      groups.get(key).events.push(entry);
    }
    return [...groups.values()]
      .sort((a, b) => a.sourceVideoTs - b.sourceVideoTs || a.frameIndex - b.frameIndex)
      .map(group => ({
        ...group,
        events: group.events.sort((a, b) => b.severity - a.severity),
        severity: Math.max(...group.events.map(event => event.severity)),
        focus: group.events.find(event => event.focus)?.focus || null,
        summary: summarizeDiagnosticGroup(group.events),
        score: scoreDiagnosticGroup(group),
      }));
  }, [trackEvents, detData?.frames, trackAssignments]);
  const visibleDiagnosticGroups = React.useMemo(() => {
    const selected = [];
    const lastByBucket = new Map();
    const ranked = [...diagnosticsGroups]
      .filter(group => group.score >= 30)
      .sort((a, b) => b.score - a.score || a.sourceVideoTs - b.sourceVideoTs);

    for (const group of ranked) {
      const bucket = diagnosticGroupBucket(group);
      const lastTime = lastByBucket.get(bucket);
      if (lastTime != null && Math.abs(group.sourceVideoTs - lastTime) < 1.5) continue;
      selected.push(group);
      lastByBucket.set(bucket, group.sourceVideoTs);
      if (selected.length >= 20) break;
    }

    return selected.sort((a, b) => a.sourceVideoTs - b.sourceVideoTs || a.frameIndex - b.frameIndex);
  }, [diagnosticsGroups]);
  const selectedDiagnosticGroup = React.useMemo(
    () => diagnosticsGroups.find(group => group.frameIndex === selectedDiagnosticFrame) || null,
    [diagnosticsGroups, selectedDiagnosticFrame],
  );
  const seekVideoTime = React.useCallback((nextTime) => {
    const value = typeof nextTime === "function" ? nextTime(videoRef.current?.currentTime ?? videoTime) : nextTime;
    const maxTime = Number.isFinite(videoDuration) && videoDuration > 0 ? videoDuration : REBUILT_TIMING.total;
    const clamped = Math.min(maxTime, Math.max(0, value));
    setVideoTime(clamped);
    if (videoRef.current && Number.isFinite(clamped)) videoRef.current.currentTime = clamped;
  }, [videoDuration, videoTime]);
  const setVideoPlaying = React.useCallback((nextPlaying) => {
    setPlaying(current => {
      const value = typeof nextPlaying === "function" ? nextPlaying(current) : nextPlaying;
      const v = videoRef.current;
      if (v) {
        if (value) v.play().catch(() => setPlaying(false));
        else v.pause();
      }
      return value;
    });
  }, []);
  const jumpToDiagnosticFrame = React.useCallback((group) => {
    setSelectedDiagnosticFrame(group.frameIndex);
    setDiagnosticsMode(true);
    setVideoPlaying(false);
    seekVideoTime(group.sourceVideoTs ?? 0);
  }, [seekVideoTime, setVideoPlaying]);
  const startTracking = async () => {
    if (startingTracking) return;
    setStartingTracking(true);
    try {
      await startYoutubeTrackingJobForMatch(m);
      toast.success("Tracking job queued", { description: `${m.label} is downloading from YouTube.` });
      requestBackendSnapshotRefresh();
    } catch (error) {
      toast.error("Could not start tracking", { description: String(error.message || error) });
    } finally {
      setStartingTracking(false);
    }
  };

  React.useEffect(() => {
    const calibrationId = trackingJob?.calibration_id || trackingJob?.calibration || sourceJob?.calibration_id || sourceJob?.calibration;
    if (!calibrationId || calibrationId === "none") {
      setCalibrationDetails(null);
      return undefined;
    }
    let cancelled = false;
    fetch(`/api/calibrations/${encodeURIComponent(calibrationId)}`)
      .then(res => res.ok ? res.json() : Promise.reject(res.status))
      .then(data => {
        if (!cancelled) setCalibrationDetails(normalizeBackendCalibration(data));
      })
      .catch(() => {
        if (!cancelled) setCalibrationDetails(null);
      });
    return () => { cancelled = true; };
  }, [trackingJob?.calibration_id, trackingJob?.calibration, sourceJob?.calibration_id, sourceJob?.calibration]);

  React.useEffect(() => {
    if (!sourceJob?.id) {
      setTracks([]);
      return undefined;
    }
    let cancelled = false;
    fetch(`/api/jobs/${encodeURIComponent(sourceJob.id)}/tracks`)
      .then(res => res.ok ? res.json() : Promise.reject(res.status))
      .then(data => {
        if (!cancelled) setTracks(data.tracks || []);
      })
      .catch(() => {
        if (!cancelled) setTracks([]);
      });
    return () => { cancelled = true; };
  }, [sourceJob?.id]);

  React.useEffect(() => {
    const v = videoRef.current;
    if (!v) return undefined;
    let rafId = 0;
    const syncTime = () => {
      setVideoTime(v.currentTime);
      if (!v.paused && !v.ended) rafId = requestAnimationFrame(syncTime);
    };
    const onPlay = () => setPlaying(true);
    const onPause = () => {
      setPlaying(false);
      cancelAnimationFrame(rafId);
      rafId = 0;
      setVideoTime(v.currentTime);
    };
    const onLoadedMetadata = () => {
      if (Number.isFinite(v.duration) && v.duration > 0) setVideoDuration(v.duration);
    };
    v.addEventListener("timeupdate", syncTime);
    v.addEventListener("play", onPlay);
    v.addEventListener("pause", onPause);
    v.addEventListener("loadedmetadata", onLoadedMetadata);
    onLoadedMetadata();
    return () => {
      cancelAnimationFrame(rafId);
      v.removeEventListener("timeupdate", syncTime);
      v.removeEventListener("play", onPlay);
      v.removeEventListener("pause", onPause);
      v.removeEventListener("loadedmetadata", onLoadedMetadata);
    };
  }, [videoSrc]);

  return (
    <>
      <div className="view-head">
        <div>
          {showLocalCrumbs && (
            <CrumbBar crumbs={[
              { label: "Events", onClick: ()=>navigate({view:"events"}) },
              { label: ev?.code, onClick: ()=>navigate({view:"event", id: ev?.id}) },
              { label: m.label },
            ]}/>
          )}
          <h1 style={{ marginTop: 4 }}>{m.label} · {ev?.name}</h1>
          <div className="lede">{m.time} · {m.duration}s · {m.tracked ? "tracked" : "not tracked"}</div>
        </div>
        <div className="tail">
          {m.tracked && <>
            <button className="btn" onClick={()=>navigate({view:"player", id: m.id, from: { view: "match", id: m.id }})}>
              <Icon name="play" size={12}/> Open in player
            </button>
            <button className="btn" disabled={!hasTopDown} onClick={()=>hasTopDown && navigate({view:"tracking", id: m.id})}>
              <Icon name="topdown" size={12}/> Top-down
            </button>
            <button className="btn"><Icon name="download" size={12}/> Annotated MP4</button>
          </>}
          <button className="btn primary" onClick={()=>navigate({view:"strategy", id: m.id})}>
            <Icon name="flag" size={12}/> Strategy
          </button>
          {!m.tracked && m.played && (
            <button
              className="btn primary"
              disabled={startingTracking}
              onClick={m.youtubeVideos?.length ? startTracking : ()=>navigate({view:"jobs", new: true, match: m.id})}
              title={m.youtubeVideos?.length ? "Start tracking from the match YouTube video" : "No YouTube video available"}
            >
              <Icon name={startingTracking ? "spinner" : "plus"} size={12}/> {startingTracking ? "Starting..." : "Run tracking"}
            </button>
          )}
        </div>
      </div>

      {/* Scoreboard band */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 120px 1fr", borderBottom: "1px solid var(--border)" }}>
        <div style={{ background: "var(--red-bg)", padding: "14px 18px" }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span style={{ fontSize: 11, letterSpacing: ".08em", color: "var(--red)", fontWeight: 600 }}>RED ALLIANCE</span>
            <span className="mono" style={{ color: "var(--red)", fontSize: 22, fontWeight: 600 }}>{m.rScore ?? "—"}</span>
          </div>
          <div className="row" style={{ gap: 6, marginTop: 8 }}>
            {m.red.map(n => {
              const t = getTeam(n);
              return (
                <div key={n} className="row" style={{ gap: 6, padding: "4px 8px", border: "1px solid var(--border)", borderRadius: 6, background: "var(--panel)" }} onClick={()=>navigate({view:"team", id:n})}>
                  <span style={{ width: 4, height: 16, background: "var(--red)", borderRadius: 1 }}/>
                  <span className="mono" style={{ fontWeight: 600 }}>{n}</span>
                  <span className="muted" style={{ fontSize: 11 }}>{t?.name || "—"}</span>
                </div>
              );
            })}
          </div>
        </div>
        <div style={{ display: "grid", placeItems: "center", borderLeft: "1px solid var(--border)", borderRight: "1px solid var(--border)" }}>
          <div style={{ textAlign: "center" }}>
            <div className="muted" style={{ fontSize: 11, letterSpacing: ".08em" }}>RESULT</div>
            <div className="mono" style={{ fontSize: 13, marginTop: 4, color: m.rScore > m.bScore ? "var(--red)" : "var(--blue)" }}>
              {m.rScore > m.bScore ? "Red wins" : "Blue wins"}
            </div>
            <div className="mono muted" style={{ fontSize: 11 }}>by {Math.abs((m.rScore||0)-(m.bScore||0))}</div>
          </div>
        </div>
        <div style={{ background: "var(--blue-bg)", padding: "14px 18px" }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span style={{ fontSize: 11, letterSpacing: ".08em", color: "var(--blue)", fontWeight: 600 }}>BLUE ALLIANCE</span>
            <span className="mono" style={{ color: "var(--blue)", fontSize: 22, fontWeight: 600 }}>{m.bScore ?? "—"}</span>
          </div>
          <div className="row" style={{ gap: 6, marginTop: 8 }}>
            {m.blue.map(n => {
              const t = getTeam(n);
              return (
                <div key={n} className="row" style={{ gap: 6, padding: "4px 8px", border: "1px solid var(--border)", borderRadius: 6, background: "var(--panel)" }} onClick={()=>navigate({view:"team", id:n})}>
                  <span style={{ width: 4, height: 16, background: "var(--blue)", borderRadius: 1 }}/>
                  <span className="mono" style={{ fontWeight: 600 }}>{n}</span>
                  <span className="muted" style={{ fontSize: 11 }}>{t?.name || "—"}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      <div className="view-body match-detail-body">
        <div className="match-review-grid">
          <div className="match-video-focus">
            <div className="match-video-stage">
              {videoSrc ? (
                <video
                  ref={videoRef}
                  key={videoSrc}
                  src={videoSrc}
                  preload="metadata"
                  muted
                  playsInline
                  onClick={() => setVideoPlaying(p => !p)}
                />
              ) : youtubeSrc ? (
                <iframe
                  title={`${m.label} match video`}
                  src={youtubeSrc}
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                  allowFullScreen
                />
              ) : (
                <InferenceRequiredState
                  title={detLoading ? "Loading match video..." : "Video unavailable"}
                  detail={sourceJob ? "The source video is still loading." : "Run or open a completed tracking job to attach source video to this match."}
                />
              )}
            </div>
            <PhaseTimeline
              t={videoTime}
              setT={seekVideoTime}
              m={m}
              playing={playing}
              setPlaying={setVideoPlaying}
              duration={videoDuration}
              step={5}
              variant="player"
            />
          </div>

          <div className="panel match-field-panel">
            <div className="hd">
              {diagnosticsMode ? "Tracker diagnostics" : "Auto path preview"}
              <span className="tail">
                {!!diagnosticsGroups.length && (
                  <button className="btn sm ghost" onClick={()=>setDiagnosticsMode(v => !v)}>
                    {diagnosticsMode ? "Show auto" : "Diagnostics"}
                  </button>
                )}
                <button className="btn sm ghost" onClick={()=>navigate({view:"tracking", id:m.id})}>
                  Expand <Icon name="open" size={10}/>
                </button>
              </span>
            </div>
            <div className="match-field-stage">
              <FieldSchematic vertical>
                {(diagnosticsMode ? diagnosticsRobots : autoRobots).map((r, idx) => {
                  const trail = diagnosticsMode
                    ? (r.path || [])
                    : (r.path || []).filter(point => (point.video_ts ?? 0) <= STRATEGY_AUTO_DURATION);
                  const start = trail[0] || r.path?.[0];
                  if (!start) return null;
                  return (
                    <RobotPip
                      key={r.robot_id || r.team || idx}
                      {...start}
                      team={r.team}
                      alliance={r.alliance}
                      trail={trail}
                      size={230}
                      labelScale={2}
                      calloutLabel
                    />
                  );
                })}
                {diagnosticsMode && selectedDiagnosticGroup?.focus && (
                  <DiagnosticFocusPoint
                    point={selectedDiagnosticGroup.focus}
                    label={selectedDiagnosticGroup.summary?.primary || "Tracker focus"}
                  />
                )}
              </FieldSchematic>
            </div>
            {diagnosticsMode && (
              <div style={{ padding: "0 14px 14px", display: "flex", flexDirection: "column", gap: 8 }}>
                <div className="row" style={{ justifyContent: "space-between", fontSize: 11, color: "var(--text-2)" }}>
                  <span>Synced to player time</span>
                  <span className="mono">{fmtTime(videoTime)}</span>
                </div>
                <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                  {selectedDiagnosticFrame != null && (
                    <span className="chip">Frame {selectedDiagnosticFrame}</span>
                  )}
                  <span className="chip">{diagnosticsRobots.length} robots visible</span>
                  <span className="chip">{diagnosticsGroups.length} debug frames</span>
                </div>
              </div>
            )}
          </div>
        </div>

        {!!diagnosticsGroups.length && (
          <TrackerDiagnosticsTimeline
            groups={visibleDiagnosticGroups}
            selectedFrame={selectedDiagnosticFrame}
            onSelect={jumpToDiagnosticFrame}
            loading={trackEventsLoading}
            rawCount={diagnosticsGroups.length}
          />
        )}
      </div>
    </>
  );
}

function TrackerDiagnosticsTimeline({
  groups,
  selectedFrame,
  onSelect,
  loading,
  rawCount,
}) {
  return (
    <div className="panel tracker-diagnostics-panel">
      <div className="hd">
        Tracker diagnostics
        <span className="tail mono muted">{loading ? "loading..." : `${groups.length} picked`}</span>
      </div>
      <div className="tracker-diagnostics-toolbar">
        <strong>Top review moments</strong>
        <span className="mono muted">{groups.length} shown from {rawCount} raw frames</span>
      </div>
      <div className="tracker-diagnostics-list">
        {groups.length ? groups.map(group => {
          const active = selectedFrame === group.frameIndex;
          const summary = group.summary;
          const primaryEvent = group.events[0];
          const overflowCount = Math.max(0, group.events.length - 2);
          return (
            <button
              key={`${group.frameIndex}-${group.sourceVideoTs}`}
              className={`tracker-diagnostic-row ${active ? "active" : ""} severity-${group.severity}`}
              onClick={() => onSelect(group)}
              type="button"
            >
              <span className="diagnostic-time">
                <strong className="mono">{fmtTime(group.sourceVideoTs)}</strong>
                <span className="mono">f{group.frameIndex}</span>
              </span>
              <span className="diagnostic-main">
                <span className="diagnostic-title">
                  <span className="diagnostic-dot"/>
                  {summary.primary || primaryEvent.label}
                </span>
                <span className="diagnostic-detail">{summary.detail || primaryEvent.summary || "Tracker decision recorded"}</span>
              </span>
              <span className="diagnostic-meta">
                {summary.teamLabel && <span className="chip">{summary.teamLabel}</span>}
                {group.focus && <span className="chip">field focus</span>}
                {overflowCount > 0 && <span className="chip">+{overflowCount}</span>}
              </span>
            </button>
          );
        }) : (
          <div className="tracker-diagnostics-empty">No tracker moments match this filter.</div>
        )}
      </div>
    </div>
  );
}

function KV({ label, value }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <span style={{ fontSize: 10, color: "var(--text-3)", textTransform: "uppercase", letterSpacing: ".06em" }}>{label}</span>
      <span style={{ fontFamily: "Geist Mono", fontSize: 12, color: "var(--text)" }}>{value}</span>
    </div>
  );
}

// ─── Teams list ──────────────────────────────────────────────
function TeamsView({ navigate }) {
  return (
    <>
      <div className="view-head">
        <div>
          <h1>Teams</h1>
          <div className="lede">{TEAMS.length} teams · {TEAMS.reduce((s,t)=>s+t.tracked,0).toLocaleString()} tracked frames total</div>
        </div>
        <div className="tail">
          <button className="btn"><Icon name="reload" size={12}/> Sync from TBA</button>
          <button className="btn"><Icon name="plus" size={12}/> Add team</button>
        </div>
      </div>
      <div className="filterbar">
        <input className="input" placeholder="Search team number or name" style={{ width: 280 }}/>
        <Segmented value="all" onChange={()=>{}} items={[
          { id: "all", label: "All", count: TEAMS.length },
          { id: "watched", label: "Watched", count: 3 },
          { id: "alliance", label: "My alliance", count: 4 },
        ]}/>
        <span className="grow"/>
        <button className="btn sm ghost"><Icon name="sort" size={12}/> Sort: Tracked desc</button>
      </div>
      <div className="view-body">
        <table className="tbl">
          <thead><tr>
            <th style={{ width: 90 }}>Team</th>
            <th>Name</th>
            <th>Location</th>
            <th style={{ width: 110 }}>Matches</th>
            <th style={{ width: 130 }}>Tracking</th>
            <th style={{ width: 120 }}>Stats source</th>
            <th style={{ width: 40 }}/>
          </tr></thead>
          <tbody>
            {TEAMS.map(t => (
              <tr key={t.num} onClick={()=>navigate({view:"team", id:t.num})}>
                <td><span className="mono" style={{ fontWeight: 600 }}>{t.num}</span></td>
                <td>{t.name}</td>
                <td className="muted">{t.city}</td>
                <td className="mono">{t.matches}</td>
                <td>{t.tracked ? <Pill kind="ok">tracked</Pill> : <Pill kind="gray">not run</Pill>}</td>
                <td className="muted">TBA roster only</td>
                <td className="muted"><Icon name="chevr" size={11}/></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

// ─── Team detail ─────────────────────────────────────────────
function TeamDetailView({ id, navigate }) {
  const t = getTeam(id);
  if (!t) return <Empty title="Team not found"/>;
  const teamMatches = matchesForTeam(id);
  const trackedTeamMatches = teamMatches.filter(m => m.tracked);
  const hasInference = trackedTeamMatches.length > 0;

  return (
    <>
      <div className="view-head">
        <div>
          <div className="row" style={{ gap: 8 }}>
            <span className="mono" style={{ color: "var(--accent)", fontSize: 12 }}>Team</span>
          </div>
          <h1 style={{ marginTop: 4, display: "flex", gap: 12, alignItems: "baseline" }}>
            <span className="mono">{t.num}</span>
            <span>{t.name}</span>
          </h1>
          <div className="lede">{t.city || "Location unknown"} · TBA schedule data loaded</div>
        </div>
        <div className="tail">
          <button className="btn"><Icon name="open" size={12}/> Team on TBA</button>
          <button className="btn" onClick={()=>navigate({view:"heatmap", team: id})}>
            <Icon name="heatmap" size={12}/> Heatmap
          </button>
          <button className="btn"><Icon name="download" size={12}/> Export</button>
        </div>
      </div>

      <div className="stat-strip" style={{ borderBottom: "1px solid var(--border)" }}>
        <div className="stat"><div className="l">Scheduled matches</div><div className="v">{teamMatches.length}</div><div className="d">from TBA</div></div>
        <div className="stat"><div className="l">Played matches</div><div className="v">{teamMatches.filter(m=>m.played).length}</div><div className="d">from TBA scores</div></div>
        <div className="stat"><div className="l">Tracked matches</div><div className="v">{trackedTeamMatches.length}</div><div className="d">requires inference</div></div>
        <div className="stat"><div className="l">Tracked frames</div><div className="v">—</div><div className="d">not generated yet</div></div>
        <div className="stat"><div className="l">Avg confidence</div><div className="v">—</div><div className="d">not generated yet</div></div>
        <div className="stat"><div className="l">Field zones</div><div className="v" style={{fontSize:14}}>—</div><div className="d">not generated yet</div></div>
      </div>

      <div className="view-body" style={{ padding: 12 }}>
        <div style={{ display: "grid", gridTemplateColumns: "1.5fr 1fr", gap: 12 }}>
          <div className="panel">
            <div className="hd">Match history <span className="tail muted">{teamMatches.length} matches</span></div>
            <table className="tbl">
              <thead><tr>
                <th style={{ width: 70 }}>Event</th>
                <th style={{ width: 80 }}>Match</th>
                <th style={{ width: 60 }}>Alliance</th>
                <th>Partners</th>
                <th style={{ width: 80 }}>Result</th>
                <th style={{ width: 90 }}>Tracked</th>
                <th style={{ width: 40 }}/>
              </tr></thead>
              <tbody>
                {teamMatches.slice(0, 18).map(m => {
                  const onRed = m.red.includes(id);
                  const partners = onRed ? m.red.filter(n=>n!==id) : m.blue.filter(n=>n!==id);
                  const won = onRed ? (m.rScore > m.bScore) : (m.bScore > m.rScore);
                  return (
                    <tr key={m.id} onClick={()=>navigate({view:"match", id:m.id})}>
                      <td><span className="mono muted">{getEvent(m.event_id)?.code}</span></td>
                      <td><span className="mono">{m.label}</span></td>
                      <td>
                        <span className="alliance-label">
                          <TeamChip num="" alliance={onRed?"red":"blue"}/>
                          <span>{onRed?"Red":"Blue"}</span>
                        </span>
                      </td>
                      <td><AllianceRow alliance={onRed?"red":"blue"} teams={partners}/></td>
                      <td className="mono" style={{ color: won ? "var(--ok)" : "var(--text-3)" }}>
                        {m.played ? (won ? `W ${onRed?m.rScore:m.bScore}-${onRed?m.bScore:m.rScore}` : `L ${onRed?m.rScore:m.bScore}-${onRed?m.bScore:m.rScore}`) : "—"}
                      </td>
                      <td>{m.tracked ? <Pill kind="ok">tracked</Pill> : <Pill kind="gray">no</Pill>}</td>
                      <td className="muted"><Icon name="chevr" size={11}/></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="col" style={{ gap: 12 }}>
            <div className="panel">
              <div className="hd">Heatmap — full event <span className="tail"><Pill kind="info">INSMI</Pill></span></div>
              <div style={{ padding: 10 }}>
                {hasInference ? (
                  <FieldSchematic showLabels={false}>
                    <HeatmapLayer
                      points={trackedTeamMatches.flatMap(m => DETECTIONS[m.id]?.find(r => r.team===id)?.path || [])}
                      alliance={null}
                      intensity={1.1}
                    />
                  </FieldSchematic>
                ) : (
                  <InferenceRequiredState title="No heatmap yet" detail="Run remote inference for this team’s matches to generate field positions and zone share."/>
                )}
              </div>
              {hasInference ? <ZoneShareTable/> : null}
            </div>

            <div className="panel">
              <div className="hd">Auto vs teleop performance</div>
              {hasInference ? (
                <div style={{ padding: 12, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                  <div>
                    <div className="muted" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: ".06em" }}>Auto avg pts</div>
                    <div className="mono" style={{ fontSize: 22, fontWeight: 600, marginTop: 2 }}>—</div>
                  </div>
                  <div>
                    <div className="muted" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: ".06em" }}>Teleop avg pts</div>
                    <div className="mono" style={{ fontSize: 22, fontWeight: 600, marginTop: 2 }}>—</div>
                  </div>
                </div>
              ) : (
                <InferenceRequiredState title="No phase performance yet" detail="TBA provides match scores, but auto/teleop team splits require processed video or another scoring data source."/>
              )}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

// Used inside event-detail tabs
function CalibrationsTableInline({ eventId, navigate }) {
  const rows = CALIBRATIONS.filter(c => c.event_id === eventId);
  return (
    <div className="view-body">
      <table className="tbl">
        <thead><tr>
          <th style={{ width: 180 }}>ID</th>
          <th>Camera</th>
          <th style={{ width: 90 }}>Points</th>
          <th style={{ width: 90 }}>RMS</th>
          <th style={{ width: 120 }}>Snapshot</th>
          <th style={{ width: 120 }}>Created</th>
          <th style={{ width: 90 }}>Used by</th>
          <th style={{ width: 110 }}>Status</th>
        </tr></thead>
        <tbody>
          {rows.map(c => (
            <tr key={c.id} onClick={()=>navigate({view:"calibration", id:c.id})}>
              <td><span className="mono">{c.id}</span></td>
              <td>{c.camera}</td>
              <td className="mono">{c.points || "—"}</td>
              <td className="mono">{c.rms == null ? "—" : `${c.rms.toFixed(2)} px`}</td>
              <td className="muted mono">{c.snapshot}</td>
              <td className="muted mono">{c.created}</td>
              <td className="mono">{c.used_by}</td>
              <td>{c.draft ? <Pill kind="warn">draft</Pill> : c.verified ? <Pill kind="ok">verified</Pill> : <Pill kind="gray">unverified</Pill>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

Object.assign(window, {
  HomeView, EventsView, EventDetailView,
  MatchesView, MatchDetailView,
  TeamsView, TeamDetailView,
  AllianceRow, ScoreCell, KV,
});


// ===== view-jobs.jsx =====
// src/view-jobs.jsx — Jobs list, Upload form, Job processing detail, Watch bots

function JobsView({ navigate, route }) {
  const initialTab = route.new ? "new" : (route.tab || "active");
  const [tab, setTab] = React.useState(initialTab);
  const [statusFilter, setStatusFilter] = React.useState("all");
  React.useEffect(() => {
    setTab(route.new ? "new" : (route.tab || "active"));
  }, [route.new, route.tab]);
  const setJobsTab = (nextTab) => {
    setTab(nextTab);
    if (nextTab === "new") navigate({ view: "jobs", new: true, event: route.event, match: route.match });
    else navigate({ view: "jobs", tab: nextTab === "active" ? undefined : nextTab });
  };
  const handleStatusFilterChange = (nextStatus) => {
    setStatusFilter(nextStatus);
    if (nextStatus === "complete" || nextStatus === "failed") setJobsTab("history");
    if (nextStatus === "processing" || nextStatus === "queued") setJobsTab("active");
  };

  const activeJobs = JOBS.filter(isActiveJob);
  const historicalJobs = JOBS.filter(isHistoricalJob);
  const filterJobsByStatus = (jobs) => (
    statusFilter === "all" ? jobs : jobs.filter(j => j.status === statusFilter)
  );

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Jobs</h1>
          <div className="lede">Inference runs, watch bots, queue management</div>
        </div>
        <div className="tail">
          <button className="btn" onClick={requestBackendSnapshotRefresh}><Icon name="reload" size={12}/> Refresh</button>
          <button className="btn primary" onClick={() => setJobsTab("new")}>
            <Icon name="plus" size={12}/> New job
          </button>
        </div>
      </div>

      <Tabs value={tab} onChange={setJobsTab} items={[
        { id: "new", label: "Create job" },
        { id: "active", label: "Active", count: JOBS.filter(isActiveJob).length },
        { id: "history", label: "History", count: JOBS.filter(isHistoricalJob).length },
        { id: "watch", label: "Watch bots", count: WATCHBOTS.length },
      ]}/>

      {tab === "new" && <NewJobForm navigate={navigate} route={route}/>}
      {tab === "active" && <JobsTable items={filterJobsByStatus(activeJobs)} baseItems={activeJobs} navigate={navigate} statusFilter={statusFilter} setStatusFilter={handleStatusFilterChange}/>}
      {tab === "history" && <JobsTable items={filterJobsByStatus(historicalJobs)} baseItems={historicalJobs} navigate={navigate} statusFilter={statusFilter} setStatusFilter={handleStatusFilterChange}/>}
      {tab === "watch" && <WatchBotsTable navigate={navigate}/>}
    </>
  );
}

function JobsTable({ items, baseItems, navigate, statusFilter, setStatusFilter }) {
  return (
    <>
      <div className="filterbar">
        <Segmented value={statusFilter} onChange={setStatusFilter} items={[
          { id: "all", label: "All", count: baseItems.length },
          { id: "processing", label: "Processing", count: JOBS.filter(j=>j.status==="processing").length },
          { id: "queued", label: "Queued", count: JOBS.filter(j=>j.status==="queued").length },
          { id: "complete", label: "Complete", count: JOBS.filter(j=>j.status==="complete").length },
          { id: "failed", label: "Failed", count: JOBS.filter(j=>j.status==="failed").length },
        ]}/>
        <span className="grow"/>
        <span className="muted mono">{items.length} jobs</span>
      </div>
      <div className="view-body">
        <table className="tbl">
          <thead><tr>
            <th style={{ width: 80 }}>Job</th>
            <th>Source</th>
            <th style={{ width: 80 }}>Match</th>
            <th style={{ width: 110 }}>Status</th>
            <th style={{ width: 170 }}>Progress</th>
            <th style={{ width: 80 }}>FPS</th>
            <th style={{ width: 120 }}>Calibration</th>
            <th style={{ width: 120 }}>Started</th>
            <th style={{ width: 40 }}/>
          </tr></thead>
          <tbody>
            {items.map(j => (
              <tr key={j.id} onClick={()=>navigate({view:"job", id:j.id})}>
                <td><span className="mono">{j.id}</span></td>
                <td>
                  <div className="job-source-cell">
                    <Icon name={j.source === "youtube" ? "link" : "upload"} size={12}/>
                    <span className="truncate job-source-path" title={j.filename}>{j.filename}</span>
                  </div>
                </td>
                <td><span className="mono">{j.match}</span></td>
                <td>
                  <StatusPill status={j.status}/>
                  {j.error && <div className="muted" style={{ fontSize: 10.5, marginTop: 2, color: "var(--err)" }}>{j.error.slice(0,40)}…</div>}
                </td>
                <td>
                  <div className="job-progress">
                    <Meter value={j.progress} tone={j.status==="failed"?"err":j.status==="complete"?"ok":""}/>
                    <span className="pct">{Math.round(j.progress*100)}%</span>
                    <span className="time">
                      {j.status==="processing" ? `${formatJobSeconds(j.duration_done)} / ${formatJobSeconds(j.duration_in)}` : "—"}
                    </span>
                  </div>
                </td>
                <td className="mono">{j.fps ? j.fps.toFixed(1) : "—"}</td>
                <td><span className="mono muted">{j.calibration}</span></td>
                <td className="muted mono">{j.started ?? "—"}</td>
                <td className="muted"><Icon name="chevr" size={11}/></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

// ─── New job form ────────────────────────────────────────────
function NewJobForm({ navigate, route }) {
  const routedMatch = route?.match ? MATCHES.find(m => m.id === route.match || m.key === route.match) : null;
  const initialEventId = route?.event || routedMatch?.event_id || "";
  const [source, setSource] = React.useState("upload");
  const [eventId, setEventId] = React.useState(initialEventId);
  const [matchId, setMatchId] = React.useState(routedMatch?.id || "");
  const [calMode, setCalMode] = React.useState("none");
  const [calId, setCalId] = React.useState(CALIBRATIONS.find(c => !c.draft)?.id || "");
  const [detect, setDetect] = React.useState(true);
  const [autoPair, setAutoPair] = React.useState(true);
  const [writeAnnotated, setWriteAnnotated] = React.useState(true);
  const [saveRaw, setSaveRaw] = React.useState(false);
  const [modelId, setModelId] = React.useState(LOCAL_RF_DETR_LARGE_ID);
  const [modelInfo, setModelInfo] = React.useState(null);
  const [conf, setConf] = React.useState(0.5);
  const [iou, setIou] = React.useState(0.55);
  const [maxFps, setMaxFps] = React.useState(20);
  const [maxW, setMaxW] = React.useState(960);
  const [tracker, setTracker] = React.useState("frc-anchor-hybrid");
  const [selectedFile, setSelectedFile] = React.useState(null);
  const [sourceUrl, setSourceUrl] = React.useState("");
  const [queueState, setQueueState] = React.useState({ busy: false, error: "" });
  const [eventQuery, setEventQuery] = React.useState("");
  const [matchQuery, setMatchQuery] = React.useState("");
  const [eventSearchOpen, setEventSearchOpen] = React.useState(false);
  const [matchSearchOpen, setMatchSearchOpen] = React.useState(false);
  const fileInputRef = React.useRef(null);
  const ev = getEvent(eventId);
  const eventMatches = matchesOf(eventId);
  const match = eventMatches.find(item => item.id === matchId) || null;
  const hasCalibrations = CALIBRATIONS.some(c => !c.draft);
  const eventOptions = React.useMemo(() => {
    const query = normalizeSearchToken(eventQuery);
    const fallback = [{ id: "", code: "", name: "No event selected" }];
    if (!query || eventQuery === formatEventSearchLabel(ev)) return [...fallback, ...EVENTS.slice(0, 8)];
    return [
      ...fallback.filter(item => formatEventSearchLabel(item).toLowerCase().includes(eventQuery.trim().toLowerCase())),
      ...EVENTS
        .filter(item => (
          eventSearchTokens(item).some(token => token.includes(query))
          || formatEventSearchLabel(item).toLowerCase().includes(eventQuery.trim().toLowerCase())
        ))
        .slice(0, 8),
    ];
  }, [ev, eventQuery]);
  const matchOptions = React.useMemo(() => {
    if (!eventId) return [];
    const fallback = [{ id: "", label: "", red: [], blue: [], key: "pair-later" }];
    const query = normalizeSearchToken(matchQuery);
    if (!query || matchQuery === formatMatchSearchLabel(match)) return [...fallback, ...eventMatches.slice(0, 12)];
    return [
      ...fallback.filter(item => formatMatchSearchLabel(item).toLowerCase().includes(matchQuery.trim().toLowerCase())),
      ...eventMatches
        .filter(item => (
          matchSearchTokens(item).some(token => token.includes(query))
          || formatMatchSearchLabel(item).toLowerCase().includes(matchQuery.trim().toLowerCase())
        ))
        .slice(0, 12),
    ];
  }, [eventId, eventMatches, match, matchQuery]);
  React.useEffect(() => {
    let cancelled = false;
    fetch("/api/settings")
      .then((res) => res.ok ? res.json() : Promise.reject(new Error(`settings ${res.status}`)))
      .then((data) => {
        if (cancelled) return;
        const defaults = data.inference || data.inference_defaults || {};
        if (typeof defaults.confidence === "number") setConf(defaults.confidence);
        if (typeof defaults.iou_threshold === "number") setIou(defaults.iou_threshold);
        if (typeof defaults.max_fps === "number") setMaxFps(defaults.max_fps);
        if (typeof defaults.max_width === "number") setMaxW(defaults.max_width);
        if (typeof defaults.tracker === "string") setTracker(defaults.tracker);
        if (typeof defaults.default_model_id === "string") setModelId(defaults.default_model_id);
        setModelInfo(data.model || null);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);
  React.useEffect(() => {
    if (calMode === "existing" && !hasCalibrations) setCalMode("none");
  }, [calMode, hasCalibrations]);
  React.useEffect(() => {
    if (matchId && !eventMatches.some(m => m.id === matchId)) setMatchId("");
  }, [eventMatches, matchId]);
  React.useEffect(() => {
    setEventQuery(formatEventSearchLabel(ev));
  }, [ev?.id, eventId]);
  React.useEffect(() => {
    setMatchQuery(formatMatchSearchLabel(match));
  }, [match?.id, eventId]);
  const pickFile = (file) => {
    if (!file) return;
    setSelectedFile(file);
    setQueueState({ busy: false, error: "" });
  };
  const commitEventSearch = (picked) => {
    const next = picked || (eventQuery !== formatEventSearchLabel(ev) ? eventOptions[0] : ev);
    setEventId(next?.id || "");
    setEventSearchOpen(false);
  };
  const commitMatchSearch = (picked) => {
    const next = picked || (matchQuery !== formatMatchSearchLabel(match) ? matchOptions[0] : match);
    setMatchId(next?.id || "");
    setMatchSearchOpen(false);
  };
  const queueJob = async () => {
    setQueueState({ busy: true, error: "" });
    try {
      let uploadPath = null;
      let uploadName = null;
      if (source === "upload") {
        if (!selectedFile) throw new Error("Choose a video file first.");
        const form = new FormData();
        form.append("file", selectedFile);
        const uploadRes = await fetch("/api/uploads", { method: "POST", body: form });
        if (!uploadRes.ok) throw new Error(`Upload failed (${uploadRes.status})`);
        const upload = await uploadRes.json();
        uploadPath = upload.path;
        uploadName = upload.filename;
      } else if (!sourceUrl.trim()) {
        throw new Error(source === "youtube" ? "Paste a YouTube URL first." : "Paste a stream URL first.");
      }
      if (calMode === "existing" && !calId) throw new Error("Choose a calibration or switch to no top-down.");
      if (calMode === "new") throw new Error("Create and save the calibration before queueing this job.");

      const res = await fetch("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source_type: source === "watch" ? "stream" : source,
          event_key: eventId || null,
          match_key: matchId || null,
          source_url: source === "upload" ? uploadName : sourceUrl.trim(),
          upload_path: uploadPath,
          calibration_id: calMode === "existing" ? calId || null : null,
          model_id: modelId,
          params: {
            model_path: modelId === LOCAL_RF_DETR_LARGE_ID ? modelInfo?.rfdetr_large_path || null : modelId === LOCAL_RF_DETR_SMALL_ID ? modelInfo?.rfdetr_small_path || null : null,
            confidence: conf,
            iou_threshold: iou,
            max_fps: maxFps,
            max_width: maxW,
            tracker,
            detect_match_bounds: detect,
            auto_pair_schedule: autoPair,
            write_annotated_mp4: writeAnnotated,
            save_raw_detections_json: saveRaw,
            calibration_mode: calMode,
          },
        }),
      });
      if (!res.ok) throw new Error(`Queue failed (${res.status})`);
      const queued = await res.json();
      const jobId = queued?.job_id;
      if (!jobId) throw new Error("Queue succeeded but did not return a job id.");
      if (!JOBS.some((job) => job.id === jobId)) {
        JOBS.unshift({
          id: jobId,
          filename: source === "upload" ? uploadName : sourceUrl.trim(),
          source: source === "watch" ? "stream" : source,
          event: eventId || null,
          match: matchId || "unpaired",
          calibration: calMode === "existing" ? calId || "none" : "none",
          calibration_id: calMode === "existing" ? calId || null : null,
          model: modelId,
          status: "queued",
          progress: 0,
          started: new Date().toISOString(),
          duration_in: 0,
          duration_done: 0,
          fps: 0,
          error: null,
          params: {
            model_path: modelId === LOCAL_RF_DETR_LARGE_ID ? modelInfo?.rfdetr_large_path || null : modelId === LOCAL_RF_DETR_SMALL_ID ? modelInfo?.rfdetr_small_path || null : null,
            confidence: conf,
            iou_threshold: iou,
            max_fps: maxFps,
            max_width: maxW,
            tracker,
            detect_match_bounds: detect,
            auto_pair_schedule: autoPair,
            write_annotated_mp4: writeAnnotated,
            save_raw_detections_json: saveRaw,
            calibration_mode: calMode,
          },
        });
      }
      requestBackendSnapshotRefresh();
      navigate({ view: "job", id: jobId });
    } catch (err) {
      setQueueState({ busy: false, error: err instanceof Error ? err.message : "Could not queue job." });
    }
  };

  return (
    <div className="view-body" style={{ padding: 16 }}>
      <div style={{ maxWidth: 880, margin: "0 auto", display: "grid", gap: 16 }}>

        {/* Source selection */}
        <div className="panel">
          <div className="hd">1 · Video source</div>
          <div style={{ padding: 14, display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
            {[
              { id: "upload",   icon: "upload", title: "Upload file",  sub: "mp4 · mov · avi · mkv" },
              { id: "youtube",  icon: "link",   title: "YouTube link", sub: "single match VOD" },
              { id: "watch",    icon: "bot",    title: "Watch a stream", sub: "auto match start/stop" },
            ].map(o => (
              <div key={o.id} onClick={() => setSource(o.id)}
                   style={{
                     padding: 12, borderRadius: 8, cursor: "default",
                     border: `1px solid ${source===o.id ? "var(--accent)" : "var(--border)"}`,
                     background: source===o.id ? "var(--accent-bg)" : "var(--panel)",
                   }}>
                <div className="row" style={{ gap: 8 }}>
                  <Icon name={o.icon} size={14}/> <strong style={{ fontWeight: 500, fontSize: 12.5 }}>{o.title}</strong>
                </div>
                <div className="muted" style={{ fontSize: 11.5, marginTop: 4 }}>{o.sub}</div>
              </div>
            ))}
          </div>

          <div style={{ padding: "0 14px 14px" }}>
            {source === "upload" && (
              <div
                className="dropzone"
                onClick={() => fileInputRef.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  pickFile(e.dataTransfer.files?.[0]);
                }}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="video/mp4,video/quicktime,video/x-msvideo,video/x-matroska,.mp4,.mov,.avi,.mkv"
                  onChange={(e) => pickFile(e.target.files?.[0])}
                  hidden
                />
                <Icon name="upload" size={20}/>
                <div style={{ marginTop: 8 }}>
                  <strong>{selectedFile ? selectedFile.name : "Drop a video here"}</strong>
                  {!selectedFile && <> or <span style={{ color: "var(--accent)" }}>browse</span></>}
                </div>
                <div style={{ fontSize: 11.5, marginTop: 4 }}>Up to 2 GB · stored locally in <code>data/uploads</code></div>
              </div>
            )}
            {source === "youtube" && (
              <div className="col">
                <label className="field">
                  <span className="l">YouTube URL</span>
                  <input className="input" value={sourceUrl} onChange={e=>setSourceUrl(e.target.value)} placeholder="https://youtu.be/…"/>
                </label>
              </div>
            )}
            {source === "watch" && (
              <div className="col">
                <label className="field">
                  <span className="l">Stream URL</span>
                  <input className="input" value={sourceUrl} onChange={e=>setSourceUrl(e.target.value)} placeholder="twitch.tv/…  ·  youtube.com/live/…"/>
                </label>
                <Checkbox checked={detect} onChange={setDetect}>Watch indefinitely and auto-queue matches as they start</Checkbox>
                <Checkbox checked={autoPair} onChange={setAutoPair}>Auto-pair with TBA schedule by start time</Checkbox>
              </div>
            )}
          </div>
        </div>

        {/* Match & event linking */}
        <div className="panel job-match-event-panel">
          <div className="hd">2 · Match &amp; event</div>
          <div className="job-match-event-grid" style={{ padding: 14 }}>
            <label className="field job-search-field">
              <span className="l">Event</span>
              <div className="job-search-select">
                <Icon name="events" size={12}/>
                <input
                  className="input"
                  value={eventQuery}
                  onFocus={() => setEventSearchOpen(true)}
                  onChange={e => {
                    setEventQuery(e.target.value);
                    setEventSearchOpen(true);
                  }}
                  onKeyDown={e => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      commitEventSearch();
                    } else if (e.key === "Escape") {
                      setEventSearchOpen(false);
                      setEventQuery(formatEventSearchLabel(ev));
                    }
                  }}
                  onBlur={() => {
                    setEventSearchOpen(false);
                    setEventQuery(formatEventSearchLabel(ev));
                  }}
                  placeholder="Event code or name"
                  aria-label="Search events"
                />
                {eventSearchOpen && (
                  <div className="job-search-menu">
                    {eventOptions.length ? eventOptions.map(item => (
                      <button
                        key={item.id || "none"}
                        type="button"
                        onMouseDown={e => e.preventDefault()}
                        onClick={() => commitEventSearch(item)}
                      >
                        <span>{formatEventSearchLabel(item)}</span>
                        <span className="mono muted">{item.id || "none"}</span>
                      </button>
                    )) : <div className="job-search-empty">No events</div>}
                  </div>
                )}
              </div>
              <span className="help">{ev ? `${ev.matches_played}/${ev.matches_total} matches played · ${ev.tracked} tracked` : "Queue without event metadata and pair it later"}</span>
            </label>
            <label className="field job-search-field">
              <span className="l">Match (optional)</span>
              <div className="job-search-select">
                <Icon name="match" size={12}/>
                <input
                  className="input"
                  value={matchQuery}
                  disabled={!eventId}
                  onFocus={() => { if (eventId) setMatchSearchOpen(true); }}
                  onChange={e => {
                    setMatchQuery(e.target.value);
                    if (eventId) setMatchSearchOpen(true);
                  }}
                  onKeyDown={e => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      commitMatchSearch();
                    } else if (e.key === "Escape") {
                      setMatchSearchOpen(false);
                      setMatchQuery(formatMatchSearchLabel(match));
                    }
                  }}
                  onBlur={() => {
                    setMatchSearchOpen(false);
                    setMatchQuery(formatMatchSearchLabel(match));
                  }}
                  placeholder={eventId ? "q1, sf, f" : "Select an event first"}
                  aria-label="Search matches"
                />
                {matchSearchOpen && eventId && (
                  <div className="job-search-menu">
                    {matchOptions.length ? matchOptions.map(item => (
                      <button
                        key={item.id}
                        type="button"
                        onMouseDown={e => e.preventDefault()}
                        onClick={() => commitMatchSearch(item)}
                      >
                        <span>{formatMatchSearchLabel(item)}</span>
                        <span className="mono muted">{item.id ? (item.key || item.id) : "later"}</span>
                      </button>
                    )) : <div className="job-search-empty">No matches</div>}
                  </div>
                )}
              </div>
              <span className="help">Used to label teams in detections &amp; aggregate by team</span>
            </label>
          </div>
        </div>

        {/* Calibration */}
        <div className="panel">
          <div className="hd">3 · Calibration</div>
          <div style={{ padding: 14 }}>
            <div className="row" style={{ gap: 8, marginBottom: 10 }}>
              <Segmented value={calMode} onChange={setCalMode} items={[
                { id: "none", label: "No top-down" },
                { id: "existing", label: "Use existing" },
                { id: "new", label: "Create new" },
              ]}/>
            </div>
            {calMode === "none" && (
              <div className="muted" style={{ fontSize: 12 }}>Job will run without field projection or top-down outputs.</div>
            )}
            {calMode === "new" && (
              <div className="row" style={{ justifyContent: "space-between" }}>
                <span className="muted" style={{ fontSize: 12 }}>Create a calibration first, then return here to attach it.</span>
                <button className="btn" onClick={()=>navigate({view:"calibration", id:"new"})}><Icon name="plus" size={12}/> Create calibration</button>
              </div>
            )}
            {calMode === "existing" && (
              hasCalibrations ? (
                <table className="tbl">
                  <thead><tr>
                    <th style={{ width: 30 }}/>
                    <th>ID / camera</th><th style={{ width: 90 }}>Points</th><th style={{ width: 90 }}>RMS</th>
                    <th style={{ width: 90 }}>Used by</th><th style={{ width: 110 }}>Status</th>
                  </tr></thead>
                  <tbody>
                    {CALIBRATIONS.filter(c=>!c.draft).map(c => (
                      <tr key={c.id} className={calId===c.id?"selected":""} onClick={()=>setCalId(c.id)}>
                        <td>
                          <span style={{
                            width: 12, height: 12, display: "inline-block", borderRadius: "50%",
                            border: `1.5px solid ${calId===c.id ? "var(--accent)" : "var(--border-2)"}`,
                            background: calId===c.id ? "var(--accent)" : "transparent",
                          }}/>
                        </td>
                        <td>
                          <span className="mono">{c.id}</span>
                          <div className="muted" style={{ fontSize: 11 }}>{c.camera} · {c.venue}</div>
                        </td>
                        <td className="mono">{c.points}</td>
                        <td className="mono">{c.rms?.toFixed(2) ?? "—"} px</td>
                        <td className="mono">{c.used_by}</td>
                        <td>{c.verified ? <Pill kind="ok">verified</Pill> : <Pill kind="gray">unverified</Pill>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="muted" style={{ fontSize: 12 }}>No saved calibrations yet.</span>
                  <button className="btn" onClick={()=>navigate({view:"calibration", id:"new"})}><Icon name="plus" size={12}/> Create calibration</button>
                </div>
              )
            )}
          </div>
        </div>

        {/* Inference settings */}
        <div className="panel">
          <div className="hd">4 · Inference</div>
          <div style={{ padding: 14, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
            <label className="field">
              <span className="l">Model</span>
              <select className="input" value={modelId} onChange={e=>setModelId(e.target.value)}>
                {MODEL_OPTIONS.map((model) => <option key={model.id} value={model.id}>{model.label}</option>)}
              </select>
              <span className="help">{modelHelp(modelId)}</span>
              {modelId === LOCAL_RF_DETR_SMALL_ID && modelInfo?.rfdetr_small_path && (
                <span className="help mono">{modelInfo.rfdetr_small_path}</span>
              )}
              {modelId === LOCAL_RF_DETR_LARGE_ID && modelInfo?.rfdetr_large_path && (
                <span className="help mono">{modelInfo.rfdetr_large_path}</span>
              )}
            </label>
            <label className="field">
              <span className="l">Default confidence threshold</span>
              <div className="row" style={{ gap: 8 }}>
                <input type="range" min="0" max="1" step="0.01" value={conf} onChange={e=>setConf(+e.target.value)}/>
                <span className="mono" style={{ minWidth: 36 }}>{conf.toFixed(2)}</span>
              </div>
              <span className="help">Can be retuned per-frame in the player</span>
            </label>
            <label className="field">
              <span className="l">Working resolution cap</span>
              <select className="input" value={maxW} onChange={e=>setMaxW(+e.target.value)}>
                <option value={1920}>1920px (native)</option>
                <option value={1280}>1280px</option>
                <option value={960}>960px (recommended)</option>
                <option value={720}>720px</option>
              </select>
            </label>
            <label className="field">
              <span className="l">FPS cap</span>
              <select className="input" value={maxFps} onChange={e=>setMaxFps(+e.target.value)}>
                <option value={60}>60 fps</option>
                <option value={30}>30 fps</option>
                <option value={20}>20 fps (recommended)</option>
                <option value={10}>10 fps</option>
              </select>
            </label>
            <label className="field">
              <span className="l">Tracker</span>
              <select className="input" value={tracker} onChange={e=>setTracker(e.target.value)}>
                <option value="frc-anchor-hybrid">FRC anchor hybrid (recommended)</option>
                <option value="boxmot-bytetrack">BoxMOT ByteTrack</option>
                <option value="boxmot-botsort">BoxMOT BoT-SORT (experimental)</option>
                <option value="boxmot-ocsort">BoxMOT OC-SORT</option>
                <option value="legacy-custom">Legacy custom tracker</option>
              </select>
              <span className="help">Anchor hybrid keeps long-lost robot IDs reserved and blocks unsafe cross-field jumps</span>
            </label>
            <div className="col" style={{ gap: 8 }}>
              <Checkbox checked={detect} onChange={setDetect}>Detect match start &amp; stop, trim output</Checkbox>
              <Checkbox checked={writeAnnotated} onChange={setWriteAnnotated}>Write annotated mp4 to <code>data/outputs</code></Checkbox>
              <Checkbox checked={saveRaw} onChange={setSaveRaw}>Save raw detections JSON</Checkbox>
            </div>
          </div>
        </div>

        <div className="row" style={{ justifyContent: "flex-end", gap: 8 }}>
          {queueState.error && <span className="muted" style={{ color: "var(--err)", marginRight: "auto" }}>{queueState.error}</span>}
          <button className="btn">Cancel</button>
          <button className="btn primary" onClick={queueJob} disabled={queueState.busy}>
            <Icon name="play" size={11}/> {queueState.busy ? "Queueing…" : "Queue job"}
          </button>
        </div>
      </div>
    </div>
  );
}

// ─── Job detail / processing view ────────────────────────────
function JobDetailView({ id, navigate }) {
  const j = JOBS.find(x => x.id === id);
  if (!j) {
    return (
      <Empty
        title="Job not found"
        sub="The queue entry is probably still syncing. Head back to Jobs and refresh in a moment."
        action={<button className="btn primary" onClick={() => navigate({ view: "jobs" })}>Go to Jobs</button>}
      />
    );
  }
  const m = MATCHES.find(x => x.id === j.match || x.key === j.match);
  const hasTopDown = hasJobCalibration(j);
  const inferenceParams = j.params || {};
  const workingWidth = Number(inferenceParams.max_width || inferenceParams.working_width || 0);
  const fpsCap = Number(inferenceParams.max_fps || inferenceParams.effective_fps || 0);
  const confidenceThreshold = Number(inferenceParams.confidence ?? 0.5);
  const matchBounds = inferenceParams.match_bounds_detection || null;
  const matchStartTs = Number(inferenceParams.match_start_video_ts);
  const matchEndTs = Number(inferenceParams.match_end_video_ts);
  const matchIconConfidence = Number(matchBounds?.confidence);
  const matchTrackTeams = m ? [
    ...m.red.map((num, idx) => ({ num, key: `frc${num}`, label: `R${idx + 1} · ${num}`, alliance: "red" })),
    ...m.blue.map((num, idx) => ({ num, key: `frc${num}`, label: `B${idx + 1} · ${num}`, alliance: "blue" })),
  ] : [];
  const [actionBusy, setActionBusy] = React.useState(null);
  const [runLog, setRunLog] = React.useState([]);
  const [logState, setLogState] = React.useState("loading");
  const [previewError, setPreviewError] = React.useState(false);
  const [tracks, setTracks] = React.useState([]);
  const [tracksLoading, setTracksLoading] = React.useState(false);

  React.useEffect(() => {
    if (!j?.id) return undefined;
    let cancelled = false;
    const loadLogs = async () => {
      try {
        const res = await fetch(`/api/jobs/${encodeURIComponent(j.id)}/logs`);
        if (!res.ok) throw new Error(`logs ${res.status}`);
        const logs = await res.json();
        if (!cancelled) {
          setRunLog(logs);
          setLogState("ready");
        }
      } catch {
        if (!cancelled) setLogState("error");
      }
    };
    loadLogs();
    const interval = isActiveJob(j) ? window.setInterval(loadLogs, 2500) : null;
    return () => {
      cancelled = true;
      if (interval) window.clearInterval(interval);
    };
  }, [j?.id, j?.status]);
  React.useEffect(() => {
    setPreviewError(false);
  }, [j?.id]);

  React.useEffect(() => {
    if (!j?.id || j.status !== "complete") return undefined;
    let cancelled = false;
    const loadTracks = async () => {
      setTracksLoading(true);
      try {
        const res = await fetch(`/api/jobs/${encodeURIComponent(j.id)}/tracks`);
        if (!res.ok) throw new Error(`tracks ${res.status}`);
        const data = await res.json();
        if (!cancelled) setTracks(data.tracks || []);
      } catch {
        if (!cancelled) setTracks([]);
      } finally {
        if (!cancelled) setTracksLoading(false);
      }
    };
    loadTracks();
    return () => { cancelled = true; };
  }, [j?.id, j?.status]);

  const toggleIgnoreTrack = async (trackId) => {
    const track = tracks.find(t => t.track_id === trackId);
    if (!track) return;
    const action = track.ignored ? "unignore" : "ignore";
    const shortId = trackId.replace(`${j.id}_`, "");
    try {
      const res = await fetch(`/api/jobs/${encodeURIComponent(j.id)}/tracks/${encodeURIComponent(shortId)}/${action}`, { method: "POST" });
      if (!res.ok) throw new Error(`${action} failed`);
      setTracks(prev => prev.map(t => t.track_id === trackId ? { ...t, ignored: action === "ignore" ? 1 : 0 } : t));
      toast.success(`Track #${shortId} ${action === "ignore" ? "ignored" : "restored"}`);
    } catch (error) {
      toast.error(`Could not ${action} track`, { description: error.message });
    }
  };

  const assignTrackTeam = async (trackId, teamKey) => {
    const shortId = trackId.replace(`${j.id}_`, "");
    try {
      const body = teamKey ? { team_key: teamKey } : { team_key: null };
      const res = await fetch(`/api/jobs/${encodeURIComponent(j.id)}/tracks/${encodeURIComponent(shortId)}/assignment`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(`assignment failed (${res.status})`);
      const data = await res.json();
      setTracks(prev => prev.map(t => {
        if (t.track_id === trackId) {
          return { ...t, team_key: data.team_key || null, alliance: data.alliance || t.alliance, station: data.station ?? t.station };
        }
        if (teamKey && t.team_key === teamKey) return { ...t, team_key: null };
        return t;
      }));
      const teamNum = teamKey ? teamKey.replace(/^frc/, "") : null;
      toast.success(teamNum ? `Track #${shortId} assigned to ${teamNum}` : `Track #${shortId} unassigned`);
    } catch (error) {
      toast.error("Could not assign team", { description: error.message });
    }
  };

  const getRunLogText = () => {
    const text = runLog.map((l) => `${formatLogTime(l.created_at)} ${String(l.level || "info").toUpperCase()} ${l.message}`).join("\n");
    return text || "No run log entries yet.";
  };

  const runJobAction = async (action, method = "POST") => {
    if (!j) return;
    setActionBusy(action);
    try {
      const res = await fetch(`/api/jobs/${encodeURIComponent(j.id)}/${action}`, { method });
      if (!res.ok) {
        const detail = await res.text();
        throw new Error(detail || `${action} failed (${res.status})`);
      }
      requestBackendSnapshotRefresh();
      setActionBusy(null);
    } catch (error) {
      setActionBusy(null);
      toast.error(`Could not ${action} job`, {
        description: error instanceof Error ? error.message.slice(0, 180) : String(error),
      });
    }
  };

  const deleteJob = async () => {
    if (!j) return;
    setActionBusy("delete");
    try {
      const res = await fetch(`/api/jobs/${encodeURIComponent(j.id)}`, { method: "DELETE" });
      if (!res.ok) {
        const detail = await res.text();
        throw new Error(detail || `delete failed (${res.status})`);
      }
      JOBS = JOBS.filter((job) => job.id !== j.id);
      window.JOBS = JOBS;
      toast.success("Job deleted", { description: j.id });
      requestBackendSnapshotRefresh();
      navigate({ view: "jobs" });
    } catch (error) {
      setActionBusy(null);
      toast.error("Could not delete job", {
        description: error instanceof Error ? error.message.slice(0, 180) : String(error),
      });
    }
  };

  return (
    <>
      <div className="view-head job-detail-head">
        <div className="job-detail-title">
          <CrumbBar crumbs={[
            { label: "Jobs", onClick: ()=>navigate({view:"jobs"}) },
            { label: j.id },
          ]}/>
          <h1 className="job-detail-title-line">
            <span className="mono">{j.id}</span>
            <span className="job-detail-filename" title={j.filename}>{j.filename}</span>
          </h1>
          <div className="lede row" style={{ gap: 8 }}>
            <StatusPill status={j.status}/>
            <span className="muted">Started {j.started ?? "—"} · {j.model}</span>
          </div>
        </div>
        <div className="tail job-detail-actions">
          {j.status === "processing" && <button className="btn"><Icon name="pause_sm" size={12}/> Pause</button>}
          {j.status === "queued"     && <button className="btn" disabled={!!actionBusy} onClick={() => runJobAction("cancel")}><Icon name="x" size={12}/> {actionBusy === "cancel" ? "Canceling..." : "Cancel"}</button>}
          {j.status === "queued"     && <button className="btn primary" disabled={!!actionBusy} onClick={() => runJobAction("retry")}><Icon name="reload" size={12}/> {actionBusy === "retry" ? "Starting..." : "Run now"}</button>}
          {j.status === "complete"   && <button className="btn" onClick={()=>navigate({view:"player", id: j.id, from: { view: "job", id: j.id }})}><Icon name="play" size={12}/> Open player</button>}
          {j.status === "complete" && hasTopDown && <button className="btn" onClick={()=>navigate({view:"tracking", id: j.id})}><Icon name="topdown" size={12}/> Top-down</button>}
          {j.status === "complete" && hasTopDown && <button className="btn" onClick={()=>navigate({view:"heatmap", job: j.id})}><Icon name="heatmap" size={12}/> Heatmap</button>}
          {j.status === "failed"     && <button className="btn" disabled={!!actionBusy} onClick={() => runJobAction("retry")}><Icon name="reload" size={12}/> {actionBusy === "retry" ? "Retrying..." : "Retry"}</button>}
          <button className="btn"><Icon name="download" size={12}/> MP4</button>
          <button className="btn" disabled={!!actionBusy} onClick={deleteJob}><Icon name="trash" size={12}/> {actionBusy === "delete" ? "Deleting..." : "Delete"}</button>
        </div>
      </div>

      <div className="stat-strip" style={{ borderBottom: "1px solid var(--border)" }}>
        <div className="stat"><div className="l">Progress</div><div className="v">{Math.round(j.progress*100)}%</div>
          <div className="d">{formatJobSeconds(j.duration_done)} / {formatJobSeconds(j.duration_in)}</div>
        </div>
        <div className="stat"><div className="l">Throughput</div><div className="v">{j.fps.toFixed(1)}<span style={{fontSize:12, color:"var(--text-3)"}}> fps</span></div></div>
        <div className="stat"><div className="l">ETA</div><div className="v" style={{fontSize: 16}}>{j.status==="processing" && j.duration_in > j.duration_done && j.fps > 0 ? formatJobSeconds((j.duration_in - j.duration_done)/(j.fps/20)) : "—"}</div></div>
        <div className="stat"><div className="l">Detections / frame</div><div className="v">5.9</div><div className="d">avg, all classes</div></div>
        <div className="stat"><div className="l">Frames processed</div><div className="v">{Number(j.frames_processed || Math.round(j.duration_done * j.fps) || 0).toLocaleString()}</div></div>
        <div className="stat"><div className="l">Memory</div><div className="v">1.4<span style={{fontSize:12, color:"var(--text-3)"}}> GB</span></div></div>
      </div>

      <div className="view-body" style={{ padding: 12 }}>
        <div style={{ display: "grid", gridTemplateColumns: "1.4fr 1fr", gap: 12, alignItems: "start" }}>
          {/* Left: live preview */}
          <div className="panel" style={{ display: "flex", flexDirection: "column", alignSelf: "start" }}>
            <div className="hd">
              Live preview frame {Math.round(j.duration_done * j.fps).toLocaleString()}
              <span className="tail">
                <Pill kind={j.status==="processing"?"info":"gray"}>{j.status==="processing"?"live":"snapshot"}</Pill>
              </span>
            </div>
            <div style={{ padding: 10 }}>
              <div className="video-preview">
                {((j.status === "complete") || j.source === "upload" || j.source === "video_path") && !previewError ? (
                  <video
                    key={j.id}
                    src={`/api/jobs/${encodeURIComponent(j.id)}/source-video`}
                    controls
                    preload="metadata"
                    muted
                    onError={() => setPreviewError(true)}
                  />
                ) : (
                  <div className="inference-empty">
                    <Icon name="play" size={22}/>
                    <div>
                      <strong>{previewError ? "Video preview unavailable" : "No local video preview"}</strong>
                      <p>{previewError ? "The video file could not be loaded. It may still be encoding, missing, or using an unsupported codec." : "This job was queued from a remote source. The annotated output will appear here once it is available locally."}</p>
                    </div>
                  </div>
                )}
                <div style={{ position: "absolute", top: 10, left: 10, display: "flex", gap: 8 }}>
                  <span style={{ background: "rgba(0,0,0,0.6)", color: "white", padding: "3px 8px", borderRadius: 4, fontFamily: "Geist Mono", fontSize: 11 }}>
                    t = {(j.duration_done).toFixed(1)}s
                  </span>
                  <MatchClock t={j.duration_done}/>
                </div>
              </div>
              <div style={{ marginTop: 10 }}>
                <div className="row" style={{ gap: 8 }}>
                  <span className="muted" style={{ fontSize: 11 }}>OVERALL</span>
                  <span className="grow"/>
                  <span className="mono" style={{ fontSize: 11 }}>{formatJobSeconds(j.duration_done)} / {formatJobSeconds(j.duration_in)}</span>
                </div>
                <div style={{ height: 6, background: "var(--panel-2)", borderRadius: 3, overflow: "hidden", marginTop: 4 }}>
                  <div style={{ height: "100%", width: `${j.progress*100}%`, background: j.status==="failed"?"var(--err)":"var(--accent)" }}/>
                </div>
              </div>
            </div>
          </div>

          {/* Right: run log & metadata */}
          <div className="col" style={{ gap: 12, minHeight: 0 }}>
            <div className="panel">
              <div className="hd">Metadata</div>
              <div style={{ padding: 12, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, fontSize: 12 }}>
                <KV label="Source" value={j.source}/>
                <KV label="Match" value={j.match}/>
                <KV label="Event" value={getEvent(j.event)?.code || "—"}/>
                <KV label="Model" value={j.model}/>
                <KV label="Calibration" value={hasTopDown ? j.calibration : "No top-down"}/>
                <KV label="Working res" value={`${workingWidth || "native"}px @ ${fpsCap || "source"} fps`}/>
                <KV label="Conf. threshold" value={confidenceThreshold.toFixed(2)}/>
                <KV label="Match detect" value={inferenceParams.detect_match_bounds === true ? "enabled" : "disabled"}/>
                <KV label="Match start" value={Number.isFinite(matchStartTs) ? formatJobSeconds(matchStartTs) : "—"}/>
                <KV label="Match stop" value={Number.isFinite(matchEndTs) ? formatJobSeconds(matchEndTs) : "—"}/>
                <KV label="Icon confidence" value={Number.isFinite(matchIconConfidence) ? matchIconConfidence.toFixed(2) : "—"}/>
              </div>
            </div>

            {j.status === "complete" && (
            <div className="panel">
              <div className="hd">
                Tracks
                <span className="tail mono muted">
                  {tracks.filter(t => !t.ignored).length}/{tracks.length}
                </span>
              </div>
              <div style={{ padding: 0 }}>
                {tracksLoading ? (
                  <div className="muted" style={{ padding: 12, fontSize: 12 }}>Loading tracks...</div>
                ) : tracks.length === 0 ? (
                  <div className="muted" style={{ padding: 12, fontSize: 12 }}>No tracks found for this job.</div>
                ) : (
                  <table className="tbl" style={{ fontSize: 12 }}>
                    <thead><tr>
                      <th style={{ width: 40 }}>ID</th>
                      <th style={{ width: 60 }}>Alliance</th>
                      <th style={{ width: 105 }}>Team</th>
                      <th style={{ width: 60 }}>Frames</th>
                      <th style={{ width: 50 }} title="Total frames this robot was untracked across the whole match">Lost</th>
                      <th style={{ width: 50 }} title="Times this robot was recovered after being lost or coasting">Reacq.</th>
                      <th style={{ width: 40 }}/>
                    </tr></thead>
                    <tbody>
                      {tracks
                        .slice()
                        .sort((a, b) => {
                          const idA = parseInt(a.track_id.split("_").pop(), 10) || 0;
                          const idB = parseInt(b.track_id.split("_").pop(), 10) || 0;
                          return idA - idB;
                        })
                        .map(track => {
                        const shortId = track.track_id.replace(`${j.id}_`, "");
                        const isIgnored = !!track.ignored;
                        const frameSpan = (track.end_frame || 0) - (track.start_frame || 0);
                        const allianceColor = track.alliance === "red" ? "var(--red)" : track.alliance === "blue" ? "var(--blue)" : "var(--text-4)";
                        return (
                          <tr key={track.track_id} style={{ opacity: isIgnored ? 0.4 : 1 }}>
                            <td>
                              <span className="mono" style={{ fontWeight: 600 }}>#{shortId}</span>
                            </td>
                            <td>
                              <span className="row" style={{ gap: 4 }}>
                                <span style={{ display: "inline-block", width: 6, height: 14, borderRadius: 1.5, background: allianceColor }}/>
                                <span>{track.alliance || "—"}</span>
                              </span>
                            </td>
                            <td>
                              <select
                                className="input"
                                value={track.team_key || ""}
                                onChange={(e) => assignTrackTeam(track.track_id, e.target.value)}
                                style={{ height: 24, fontSize: 11, padding: "2px 6px" }}
                              >
                                <option value="">Unassigned</option>
                                {matchTrackTeams.map(team => (
                                  <option key={team.key} value={team.key}>{team.label}</option>
                                ))}
                              </select>
                            </td>
                            <td className="mono">{frameSpan.toLocaleString()}</td>
                            <td className="mono muted">{track.lost_count || 0}</td>
                            <td className="mono muted">{track.reacquired_count || 0}</td>
                            <td>
                              <button
                                className={`btn sm ${isIgnored ? "primary" : "ghost"}`}
                                onClick={() => toggleIgnoreTrack(track.track_id)}
                                title={isIgnored ? "Restore this track" : "Ignore this track"}
                                style={{ padding: "2px 6px" }}
                              >
                                <Icon name={isIgnored ? "reload" : "eyeoff"} size={11}/>
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </div>
            </div>
            )}

            <div className="panel" style={{ minHeight: 280, display: "flex", flexDirection: "column" }}>
              <div className="hd">Run log
                <span className="tail">
                  <CopyButton getText={getRunLogText} title="Copy run log" />
                </span>
              </div>
              <div className="log" style={{ flex: 1, margin: 10, marginTop: 0 }}>
                {runLog.length > 0 ? runLog.map((l,i) => (
                  <div key={`${l.sequence || i}-${l.created_at}`}>
                    <span className="ts">{formatLogTime(l.created_at)}</span>{" "}
                    <span className={`lvl-${normalizeLogLevel(l.level)}`}>{l.message}</span>
                  </div>
                )) : (
                  <div className="muted">
                    {logState === "loading" ? "Loading run log..." : logState === "error" ? "Run log is unavailable for this job." : "No run log entries yet."}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

function normalizeLogLevel(level) {
  const normalized = String(level || "info").toLowerCase();
  if (normalized === "error") return "err";
  if (normalized === "warning") return "warn";
  return ["info", "warn", "err", "ok"].includes(normalized) ? normalized : "info";
}

function formatLogTime(value) {
  if (!value) return "--:--:--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value).slice(11, 19) || String(value);
  return date.toLocaleTimeString([], { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

// ─── Watch bots table ────────────────────────────────────────
function WatchBotsTable({ navigate }) {
  return (
    <>
      <div className="filterbar">
        <span className="muted" style={{ fontSize: 11 }}>Auto-monitors a stream and creates inference jobs when match start is detected.</span>
        <span className="grow"/>
        <button className="btn sm"><Icon name="plus" size={11}/> New watch bot</button>
      </div>
      <div className="view-body">
        <table className="tbl">
          <thead><tr>
            <th>Name</th><th>Source</th><th style={{ width: 110 }}>Event</th>
            <th style={{ width: 110 }}>Status</th>
            <th style={{ width: 160 }}>Last detection</th>
            <th style={{ width: 90 }}>Queue</th>
            <th style={{ width: 110 }}>Auto-track</th>
            <th style={{ width: 40 }}/>
          </tr></thead>
          <tbody>
            {WATCHBOTS.map(b => (
              <tr key={b.id}>
                <td>
                  <strong style={{ fontWeight: 500 }}>{b.name}</strong>
                  <div className="muted mono" style={{ fontSize: 10.5, marginTop: 1 }}>{b.id}</div>
                </td>
                <td className="row" style={{ gap: 6 }}>
                  <Icon name="link" size={11}/><span className="mono" style={{ fontSize: 11.5 }}>{b.url}</span>
                </td>
                <td><span className="mono muted">{getEvent(b.event)?.code}</span></td>
                <td>
                  {b.status === "watching" ? (
                    <Pill kind="ok"><span style={{
                      display: "inline-block", width: 5, height: 5, borderRadius: "50%",
                      background: "var(--ok)", animation: "pulse 1.4s ease-in-out infinite",
                    }}/>watching</Pill>
                  ) : <StatusPill status={b.status}/>}
                </td>
                <td className="muted mono">{b.last_detected}</td>
                <td className="mono">{b.queued}</td>
                <td>{b.auto_track ? <Pill kind="ok">on</Pill> : <Pill kind="gray">off</Pill>}</td>
                <td className="muted"><Icon name="more" size={14}/></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

Object.assign(window, { JobsView, JobDetailView, WatchBotsTable, NewJobForm });


// ===== view-player.jsx =====
// src/view-player.jsx — Detection-driven video player with frontend-rendered overlays

function useDetections(jobId) {
  const [data, setData] = React.useState(null);
  const [loading, setLoading] = React.useState(false);
  React.useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    setLoading(true);
    fetch(`/api/jobs/${encodeURIComponent(jobId)}/detections`)
      .then(r => r.ok ? r.json() : Promise.reject(r.status))
      .then(d => { if (!cancelled) setData(normalizeDetectionTimeline(d)); })
      .catch(() => { if (!cancelled) setData(null); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [jobId]);
  return { data, loading };
}

function normalizeDetectionTimeline(data) {
  if (!data?.frames?.length) return data;
  const repairedFrames = repairTransientAllianceFlips(data.frames);
  const hasMatchTime = repairedFrames.some(frame => Number.isFinite(Number(frame.match_ts)));
  if (!hasMatchTime) return { ...data, frames: repairedFrames };
  return {
    ...data,
    timeline_basis: "match_ts",
    frames: repairedFrames.map(frame => {
      const matchTs = Number(frame.match_ts);
      if (!Number.isFinite(matchTs)) return frame;
      return {
        ...frame,
        source_video_ts: frame.video_ts,
        video_ts: matchTs,
        detections: (frame.detections || []).map(det => ({
          ...det,
          source_video_ts: det.video_ts,
          video_ts: matchTs,
        })),
      };
    }),
  };
}

function normalizeTrackEvents(data) {
  return (data?.events || []).map(event => ({
    ...event,
    frame_index: Number.isFinite(Number(event.frame_index)) ? Number(event.frame_index) : null,
    video_ts: Number.isFinite(Number(event.video_ts)) ? Number(event.video_ts) : null,
    short_track_id: event.short_track_id == null ? null : String(event.short_track_id),
    details: event.details && typeof event.details === "object" ? event.details : {},
  }));
}

function useTrackEvents(jobId) {
  const [events, setEvents] = React.useState([]);
  const [loading, setLoading] = React.useState(false);
  React.useEffect(() => {
    if (!jobId) {
      setEvents([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    fetch(`/api/jobs/${encodeURIComponent(jobId)}/track-events`)
      .then(r => r.ok ? r.json() : Promise.reject(r.status))
      .then(d => { if (!cancelled) setEvents(normalizeTrackEvents(d)); })
      .catch(() => { if (!cancelled) setEvents([]); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [jobId]);
  return { events, loading };
}

function diagnosticEventTone(eventType) {
  if (String(eventType || "").includes("reacquired")) return { bg: "var(--ok-bg)", fg: "var(--ok)" };
  if (String(eventType || "").includes("suppressed") || String(eventType || "").includes("blocked")) return { bg: "var(--warn-bg)", fg: "var(--warn)" };
  if (eventType === "repaired_transient_field_jumps") return { bg: "var(--accent-bg)", fg: "var(--accent)" };
  return { bg: "var(--panel-2)", fg: "var(--text-2)" };
}

function diagnosticEventSeverity(eventType) {
  const type = String(eventType || "");
  if (type.includes("blocked") || type.includes("suppressed")) return 3;
  if (type.includes("repaired") || type.includes("tentative")) return 2;
  if (type.includes("lost") || type.includes("retired")) return 1;
  return 0;
}

function diagnosticEventBucket(eventType) {
  const type = String(eventType || "");
  if (type.includes("blocked") || type.includes("suppressed")) return "blocked";
  if (type.includes("repaired") || type.includes("reacquired")) return "repaired";
  if (type.includes("lost") || type.includes("retired")) return "lifecycle";
  return "other";
}

function diagnosticGroupBucket(group) {
  const event = group?.events?.[0];
  return diagnosticEventBucket(event?.event_type);
}

function scoreDiagnosticGroup(group) {
  const events = group?.events || [];
  const primary = events[0];
  if (!primary) return 0;
  let score = primary.severity * 20;
  if (primary.focus || group.focus) score += 12;
  if (events.some(event => String(event.event_type || "").includes("blocked_long_jump"))) score += 28;
  if (events.some(event => String(event.event_type || "").includes("blocked_overlap_swap"))) score += 24;
  if (events.some(event => String(event.event_type || "").includes("field_conflict"))) score += 22;
  if (events.some(event => String(event.event_type || "").includes("same_alliance"))) score += 18;
  if (events.some(event => String(event.event_type || "").includes("repaired_transient"))) score += 16;
  if (events.some(event => String(event.event_type || "").includes("tentative"))) score -= 18;
  if (events.some(event => String(event.event_type || "").includes("lost_anchor"))) score -= 12;
  score += Math.min(10, Math.max(0, events.length - 1) * 2);
  return score;
}

function diagnosticEventLabel(eventType) {
  const labels = {
    blocked_long_jump: "Reacquire blocked",
    blocked_lost_anchor_assignment: "Anchor assignment blocked",
    blocked_overlap_swap: "Overlap swap blocked",
    suppressed_cross_alliance_overlap: "Cross-alliance duplicate",
    suppressed_cross_alliance_field_conflict: "Cross-alliance field conflict",
    suppressed_same_alliance_output_conflict: "Same-alliance conflict",
    reacquired_near_anchor: "Reacquired",
    repaired_transient_field_jumps: "Field jump repaired",
    tentative_unassigned: "Unassigned detection",
    lost: "Track lost",
    lost_anchor: "Anchor reserved",
    retired: "Track retired",
  };
  return labels[eventType] || String(eventType || "tracking_event").replaceAll("_", " ");
}

function diagnosticEventFocusPoint(event) {
  const details = event?.details || {};
  const candidates = [
    [details.field_x, details.field_y],
    [details.det_field_x, details.det_field_y],
    [details.anchor_field_x, details.anchor_field_y],
  ];
  for (const [x, y] of candidates) {
    const nx = Number(x);
    const ny = Number(y);
    if (Number.isFinite(nx) && Number.isFinite(ny)) {
      return {
        x: Math.min(1, Math.max(0, nx)),
        y: Math.min(1, Math.max(0, ny)),
      };
    }
  }
  return null;
}

function summarizeDiagnosticGroup(events) {
  const sorted = [...events].sort((a, b) => b.severity - a.severity);
  const first = sorted[0] || {};
  const sameLabelCount = sorted.filter(event => event.label === first.label).length;
  const teamNumber = first.teamNumber || sorted.find(event => event.teamNumber)?.teamNumber;
  const trackId = first.short_track_id || sorted.find(event => event.short_track_id)?.short_track_id;
  const teamLabel = teamNumber ? `#${teamNumber}` : trackId ? `track ${trackId}` : "";
  const primary = sameLabelCount > 1 ? `${first.label} x${sameLabelCount}` : first.label;
  const detail = first.summary || sorted.find(event => event.summary)?.summary || (
    events.length > 1 ? `${events.length} tracker decisions in this frame` : "Tracker decision recorded"
  );
  return { primary, detail, teamLabel };
}

function diagnosticEventSummary(event, trackAssignments) {
  const details = event.details || {};
  const bits = [];
  if (details.reason) bits.push(String(details.reason).replaceAll("_", " "));
  if (Number.isFinite(Number(details.field_distance))) bits.push(`field ${Number(details.field_distance).toFixed(3)}`);
  if (Number.isFinite(Number(details.overlap_iou))) bits.push(`IoU ${Number(details.overlap_iou).toFixed(2)}`);
  if (Number.isFinite(Number(details.overlap_containment))) bits.push(`contain ${Number(details.overlap_containment).toFixed(2)}`);
  if (details.protected_source) bits.push(`kept ${String(details.protected_source).replaceAll("_", " ")}`);
  if (Array.isArray(details.repaired_points) && details.repaired_points.length) bits.push(`${details.repaired_points.length} pts`);
  if (Array.isArray(details.reserved_track_ids) && details.reserved_track_ids.length) {
    const labels = details.reserved_track_ids.map(trackId => {
      const assigned = trackAssignments?.get(String(trackId));
      return assigned?.teamNumber ? String(assigned.teamNumber) : `#${trackId}`;
    });
    bits.push(`reserved ${labels.join(", ")}`);
  }
  return bits.join(" · ");
}

function findFrameAtTime(frames, videoTs) {
  if (!frames || frames.length === 0) return null;
  let lo = 0, hi = frames.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (frames[mid].video_ts <= videoTs) lo = mid; else hi = mid - 1;
  }
  return frames[lo];
}

function findFrameRangeAtTime(frames, videoTs) {
  if (!frames || frames.length === 0) return { prev: null, next: null, alpha: 0 };
  let lo = 0, hi = frames.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (frames[mid].video_ts <= videoTs) lo = mid; else hi = mid - 1;
  }
  const prev = frames[lo];
  const next = frames[Math.min(frames.length - 1, lo + 1)] || prev;
  const span = Math.max(1e-6, (next?.video_ts ?? prev.video_ts) - prev.video_ts);
  const alpha = next === prev ? 0 : Math.min(1, Math.max(0, (videoTs - prev.video_ts) / span));
  return { prev, next, alpha };
}

function detCenter(det) {
  const [x1, y1, x2, y2] = det.bbox;
  return { cx: (x1 + x2) / 2, cy: (y1 + y2) / 2 };
}

function bboxIou(a, b) {
  const ix1 = Math.max(a[0], b[0]);
  const iy1 = Math.max(a[1], b[1]);
  const ix2 = Math.min(a[2], b[2]);
  const iy2 = Math.min(a[3], b[3]);
  const iw = Math.max(0, ix2 - ix1);
  const ih = Math.max(0, iy2 - iy1);
  const inter = iw * ih;
  const areaA = Math.max(0, a[2] - a[0]) * Math.max(0, a[3] - a[1]);
  const areaB = Math.max(0, b[2] - b[0]) * Math.max(0, b[3] - b[1]);
  const union = areaA + areaB - inter;
  return union ? inter / union : 0;
}

function bboxArea(box) {
  return Math.max(0, box[2] - box[0]) * Math.max(0, box[3] - box[1]);
}

function bboxIntersectionArea(a, b) {
  const ix1 = Math.max(a[0], b[0]);
  const iy1 = Math.max(a[1], b[1]);
  const ix2 = Math.min(a[2], b[2]);
  const iy2 = Math.min(a[3], b[3]);
  return Math.max(0, ix2 - ix1) * Math.max(0, iy2 - iy1);
}

function suppressOverlappingDetections(dets) {
  if (!dets?.length) return [];
  const kept = [];
  const sorted = [...dets].sort((a, b) => b.confidence - a.confidence);

  for (const det of sorted) {
    const detArea = bboxArea(det.bbox);
    const overlapsKept = kept.some((other) => {
      const intersection = bboxIntersectionArea(det.bbox, other.bbox);
      const smallerArea = Math.max(1, Math.min(detArea, bboxArea(other.bbox)));
      const containedRatio = intersection / smallerArea;
      return bboxIou(det.bbox, other.bbox) >= 0.45 || containedRatio >= 0.72;
    });
    if (!overlapsKept) kept.push(det);
  }

  return kept.sort((a, b) => {
    const ac = detCenter(a);
    const bc = detCenter(b);
    return ac.cx - bc.cx || ac.cy - bc.cy;
  });
}

function allianceOfLabel(label) {
  const value = String(label || "").toLowerCase();
  if (value.includes("red")) return "red";
  if (value.includes("blue")) return "blue";
  return "";
}

function cloneDetectionFrames(frames) {
  return (frames || []).map(frame => ({
    ...frame,
    detections: (frame.detections || []).map(det => ({
      ...det,
      bbox: Array.isArray(det.bbox) ? [...det.bbox] : det.bbox,
      tracking_debug: det.tracking_debug ? { ...det.tracking_debug } : det.tracking_debug,
    })),
  }));
}

function linkTemporalDetectionTracks(frames, options = {}) {
  const maxGapFrames = options.maxGapFrames ?? 6;
  const tracks = [];

  frames.forEach((frame, frameIndex) => {
    const detections = frame.detections || [];
    const candidates = [];

    detections.forEach((det, detIndex) => {
      const detCenterPoint = detCenter(det);
      const detDiag = Math.hypot(
        Math.max(0, det.bbox[2] - det.bbox[0]),
        Math.max(0, det.bbox[3] - det.bbox[1]),
      );
      tracks.forEach((track, trackIndex) => {
        const last = track.entries[track.entries.length - 1];
        const gap = frameIndex - last.frameIndex;
        if (gap < 1 || gap > maxGapFrames) return;
        const lastCenter = detCenter(last.det);
        const lastDiag = Math.hypot(
          Math.max(0, last.det.bbox[2] - last.det.bbox[0]),
          Math.max(0, last.det.bbox[3] - last.det.bbox[1]),
        );
        const centerDistance = Math.hypot(detCenterPoint.cx - lastCenter.cx, detCenterPoint.cy - lastCenter.cy);
        const iou = bboxIou(det.bbox, last.det.bbox);
        const distanceGate = Math.max(28, Math.max(detDiag, lastDiag) * 0.95 + gap * 10);
        if (iou < 0.08 && centerDistance > distanceGate) return;
        const score = iou * 5 - (centerDistance / Math.max(1, distanceGate)) - gap * 0.08;
        if (score <= 0) return;
        candidates.push({ trackIndex, detIndex, score });
      });
    });

    candidates.sort((a, b) => b.score - a.score);
    const usedTracks = new Set();
    const usedDetections = new Set();

    for (const candidate of candidates) {
      if (usedTracks.has(candidate.trackIndex) || usedDetections.has(candidate.detIndex)) continue;
      tracks[candidate.trackIndex].entries.push({
        frameIndex,
        detIndex: candidate.detIndex,
        det: detections[candidate.detIndex],
      });
      usedTracks.add(candidate.trackIndex);
      usedDetections.add(candidate.detIndex);
    }

    detections.forEach((det, detIndex) => {
      if (usedDetections.has(detIndex)) return;
      tracks.push({
        entries: [{ frameIndex, detIndex, det }],
      });
    });
  });

  return tracks;
}

function repairTransientAllianceFlips(frames, options = {}) {
  const repairedFrames = cloneDetectionFrames(frames);
  if (!repairedFrames.length) return repairedFrames;

  const maxFlipFrames = options.maxFlipFrames ?? 8;
  const lowConfidenceThreshold = options.lowConfidenceThreshold ?? 0.72;
  const confidenceMargin = options.confidenceMargin ?? 0.08;
  const minStableFrames = options.minStableFrames ?? 3;
  const tracks = linkTemporalDetectionTracks(repairedFrames, options.trackLinking);

  const averageConfidence = (run) => run.entries.reduce((sum, entry) => sum + Number(entry.det?.confidence || 0), 0) / Math.max(1, run.entries.length);
  const relabelRun = (run, label) => {
    for (const entry of run.entries) {
      entry.det.label = label;
      entry.det._strategyRelabeled = true;
      entry.det.tracking_debug = {
        ...(entry.det.tracking_debug || {}),
        reason: "transient_alliance_flip_repaired",
        repaired_label: label,
      };
    }
  };

  for (const track of tracks) {
    const runs = [];
    for (const entry of track.entries) {
      const label = allianceOfLabel(entry.det?.label);
      if (!label) continue;
      const previous = runs[runs.length - 1];
      if (
        previous
        && previous.label === label
        && entry.frameIndex - previous.entries[previous.entries.length - 1].frameIndex <= 2
      ) {
        previous.entries.push(entry);
      } else {
        runs.push({ label, entries: [entry] });
      }
    }

    for (let index = 0; index < runs.length; index += 1) {
      const run = runs[index];
      if (run.entries.length > maxFlipFrames) continue;
      const runMaxConfidence = Math.max(...run.entries.map(entry => Number(entry.det?.confidence || 0)));
      if (runMaxConfidence > lowConfidenceThreshold) continue;

      const previous = runs[index - 1] || null;
      const next = runs[index + 1] || null;
      const runAvgConfidence = averageConfidence(run);
      let targetLabel = "";

      if (
        previous
        && next
        && previous.label === next.label
        && previous.label !== run.label
        && (previous.entries.length >= minStableFrames || next.entries.length >= minStableFrames)
      ) {
        targetLabel = previous.label;
      } else {
        const candidates = [previous, next]
          .filter(Boolean)
          .filter(candidate => candidate.label !== run.label && candidate.entries.length >= minStableFrames)
          .map(candidate => ({
            run: candidate,
            avgConfidence: averageConfidence(candidate),
          }))
          .sort((a, b) => b.avgConfidence - a.avgConfidence || b.run.entries.length - a.run.entries.length);
        const best = candidates[0];
        if (best && best.avgConfidence >= runAvgConfidence + confidenceMargin) {
          targetLabel = best.run.label;
        }
      }

      if (targetLabel) relabelRun(run, targetLabel);
    }
  }

  return repairedFrames;
}

function smoothStep(t) {
  return t * t * (3 - 2 * t);
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function lerpBox(a, b, t) {
  return [
    lerp(a[0], b[0], t),
    lerp(a[1], b[1], t),
    lerp(a[2], b[2], t),
    lerp(a[3], b[3], t),
  ];
}

function offsetBox(box, vx, vy, dt, vw, vh) {
  const w = box[2] - box[0];
  const h = box[3] - box[1];
  const x1 = Math.min(Math.max(0, box[0] + vx * dt), Math.max(0, vw - w));
  const y1 = Math.min(Math.max(0, box[1] + vy * dt), Math.max(0, vh - h));
  return [x1, y1, x1 + w, y1 + h];
}

function detectionInZones(det, zones = []) {
  if (!zones.length) return false;
  const [bx1, by1, bx2, by2] = det.bbox;
  const cx = (bx1 + bx2) / 2, cy = (by1 + by2) / 2;
  return zones.some(z => cx >= z.x1 && cx <= z.x2 && cy >= z.y1 && cy <= z.y2);
}

function detectionInSection(det, section, vw = 1280, vh = 720) {
  if (!section) return true;
  const [bx1, by1, bx2, by2] = det.bbox;
  const cx = (bx1 + bx2) / 2, cy = (by1 + by2) / 2;
  return cx >= section.x1 * vw && cx <= section.x2 * vw && cy >= section.y1 * vh && cy <= section.y2 * vh;
}

function projectBoxAnchorToField(det, matrix, vw = 1280, vh = 720, edgeMargin = 0.003) {
  if (!matrix || !det?.bbox || vw <= 0 || vh <= 0) return null;
  const h = matrix.matrix || matrix.homography || matrix;
  if (!Array.isArray(h) || h.length !== 3 || !Array.isArray(h[0])) return null;
  const [x1, y1, x2, y2] = det.bbox;
  const px = ((x1 + x2) / 2) / vw;
  for (const anchor of [1, 0.92, 0.84, 0.76, 0.66, 0.56]) {
    const py = (y1 + (y2 - y1) * anchor) / vh;
    const denom = h[2][0] * px + h[2][1] * py + h[2][2];
    if (Math.abs(denom) < 1e-9) continue;
    const fx = (h[0][0] * px + h[0][1] * py + h[0][2]) / denom;
    const fy = (h[1][0] * px + h[1][1] * py + h[1][2]) / denom;
    if (!Number.isFinite(fx) || !Number.isFinite(fy)) continue;
    if (fx > edgeMargin && fx < 1 - edgeMargin && fy > edgeMargin && fy < 1 - edgeMargin) {
      return { field_x: fx, field_y: fy, anchor };
    }
  }
  return null;
}

function normalizeProjectedFieldPoint(det, edgeMargin = 0.003) {
  const x = Number(det?.field_x);
  const y = Number(det?.field_y);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  if (x < -edgeMargin || x > 1 + edgeMargin || y < -edgeMargin || y > 1 + edgeMargin) return null;
  const clampedX = Math.max(edgeMargin, Math.min(1 - edgeMargin, x));
  const clampedY = Math.max(edgeMargin, Math.min(1 - edgeMargin, y));
  return {
    field_x: clampedX,
    field_y: clampedY,
    _heatmapEdgeClamped: Math.abs(clampedX - x) > 1e-6 || Math.abs(clampedY - y) > 1e-6,
  };
}

function isEdgeProjectedFieldPoint(det, edgeMargin = 0.003) {
  const x = Number(det?.field_x);
  const y = Number(det?.field_y);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return true;
  return x <= edgeMargin || x >= 1 - edgeMargin || y <= edgeMargin || y >= 1 - edgeMargin;
}

function rebuildProjectedFieldFrames(frames, calibration, vw = 1280, vh = 720) {
  const homography = calibration?.homography || calibration?.matrix || calibration;
  const repairedFrames = repairTransientAllianceFlips(frames || []);
  if (!repairedFrames.length || !homography) return repairedFrames;
  return repairedFrames.map(frame => ({
    ...frame,
    detections: (frame.detections || []).map(det => {
      if (!det?.bbox || !isEdgeProjectedFieldPoint(det)) return det;
      const projected = projectBoxAnchorToField(det, homography, vw, vh);
      if (!projected) {
        const normalized = normalizeProjectedFieldPoint(det);
        if (!normalized) return { ...det, field_x: null, field_y: null, _invalidFieldProjection: true };
        return { ...det, ...normalized };
      }
      return {
        ...det,
        field_x: projected.field_x,
        field_y: projected.field_y,
        _strategyReprojected: true,
        _fieldAnchor: projected.anchor,
      };
    }),
  }));
}

function fieldDistance(a, b) {
  if (a?.field_x == null || a?.field_y == null || b?.field_x == null || b?.field_y == null) return Infinity;
  return Math.hypot(Number(a.field_x) - Number(b.field_x), Number(a.field_y) - Number(b.field_y));
}

function interpolateFieldPoint(a, b, t) {
  const span = Math.max(1e-3, (b.video_ts ?? 0) - (a.video_ts ?? 0));
  const alpha = Math.min(1, Math.max(0, (t - (a.video_ts ?? 0)) / span));
  return {
    field_x: lerp(Number(a.field_x), Number(b.field_x), alpha),
    field_y: lerp(Number(a.field_y), Number(b.field_y), alpha),
  };
}

function repairAndSmoothFieldTracks(frames, options = {}) {
  const maxSpeedNormPerSecond = options.maxFieldSpeedNormPerSecond ?? 0.42;
  const jumpSlack = options.jumpSlack ?? 0.035;
  const returnWindowSeconds = options.returnWindowSeconds ?? 0.55;
  const blipErrorThreshold = options.blipErrorThreshold ?? 0.065;
  const smoothTauSeconds = options.smoothTauSeconds ?? 0.22;
  const byTrack = new Map();

  frames.forEach((frame, frameIndex) => {
    (frame.detections || []).forEach((det, detIndex) => {
      if (!det.robot_id || det.field_x == null || det.field_y == null) return;
      const key = `${det.label || ""}:${det.robot_id}`;
      const points = byTrack.get(key) || [];
      points.push({ frameIndex, detIndex, video_ts: frame.video_ts ?? 0, field_x: Number(det.field_x), field_y: Number(det.field_y) });
      byTrack.set(key, points);
    });
  });

  for (const points of byTrack.values()) {
    for (let i = 1; i < points.length - 1; i += 1) {
      const prev = points[i - 1];
      const cur = points[i];
      let next = null;
      for (let j = i + 1; j < points.length; j += 1) {
        if ((points[j].video_ts ?? 0) - (cur.video_ts ?? 0) > returnWindowSeconds) break;
        next = points[j];
        if (fieldDistance(prev, points[j]) <= maxSpeedNormPerSecond * Math.max(1e-3, (points[j].video_ts ?? 0) - (prev.video_ts ?? 0)) + jumpSlack) break;
      }
      if (!next) continue;
      const prevDt = Math.max(1e-3, (cur.video_ts ?? 0) - (prev.video_ts ?? 0));
      const nextDt = Math.max(1e-3, (next.video_ts ?? 0) - (cur.video_ts ?? 0));
      const prevJump = fieldDistance(prev, cur);
      const nextJump = fieldDistance(cur, next);
      const expected = interpolateFieldPoint(prev, next, cur.video_ts ?? 0);
      const expectedError = Math.hypot(cur.field_x - expected.field_x, cur.field_y - expected.field_y);
      const jumpedTooFast = prevJump > maxSpeedNormPerSecond * prevDt + jumpSlack;
      const snappedBack = nextJump > maxSpeedNormPerSecond * nextDt + jumpSlack
        && fieldDistance(prev, next) <= maxSpeedNormPerSecond * Math.max(1e-3, (next.video_ts ?? 0) - (prev.video_ts ?? 0)) + jumpSlack;
      if ((jumpedTooFast && snappedBack) || expectedError > blipErrorThreshold) {
        const det = frames[cur.frameIndex]?.detections?.[cur.detIndex];
        if (!det) continue;
        det.field_x = expected.field_x;
        det.field_y = expected.field_y;
        det._repaired = true;
        cur.field_x = expected.field_x;
        cur.field_y = expected.field_y;
      }
    }
  }

  for (const points of byTrack.values()) {
    let sx = null;
    let sy = null;
    let lastT = null;
    for (const point of points) {
      const det = frames[point.frameIndex]?.detections?.[point.detIndex];
      if (!det || det.field_x == null || det.field_y == null) continue;
      const dt = lastT == null ? 0 : Math.max(0, (point.video_ts ?? 0) - lastT);
      if (sx == null || sy == null || dt > returnWindowSeconds) {
        sx = Number(det.field_x);
        sy = Number(det.field_y);
      } else {
        const alpha = 1 - Math.exp(-dt / smoothTauSeconds);
        sx = lerp(sx, Number(det.field_x), alpha);
        sy = lerp(sy, Number(det.field_y), alpha);
        det.field_x = sx;
        det.field_y = sy;
        det._smoothed = true;
      }
      point.field_x = Number(det.field_x);
      point.field_y = Number(det.field_y);
      lastT = point.video_ts ?? 0;
    }
  }

  return frames;
}

function buildMotionTrackedFrames(frames, vw = 1280, vh = 720, ignoreZones = [], sectionOfInterest = null, options = {}) {
  if (!frames?.length) return [];
  const tracks = new Map();
  const visibleCoastSeconds = options.visibleCoastSeconds ?? 0.06;
  const reacquireSeconds = options.reacquireSeconds ?? 0.9;
  const smoothAlpha = options.smoothAlpha ?? 0.7;
  const maxFieldSpeedNormPerSecond = options.maxFieldSpeedNormPerSecond ?? 0.42;
  const fieldJumpSlack = options.fieldJumpSlack ?? 0.035;

  const validRobotIdForLabel = (id, label) => {
    const alliance = allianceOfLabel(label);
    if (alliance === "red") return id >= 1 && id <= 3;
    if (alliance === "blue") return id >= 4 && id <= 6;
    return false;
  };

  const nextRobotIdForLabel = (label) => {
    const alliance = allianceOfLabel(label);
    const ids = alliance === "blue" ? [4, 5, 6] : alliance === "red" ? [1, 2, 3] : [];
    return ids.find(id => !tracks.has(id)) || null;
  };

  const predictedField = (track, dt) => {
    if (track.field_x == null || track.field_y == null) return null;
    return {
      x: Math.min(1, Math.max(0, Number(track.field_x) + (track.field_vx || 0) * dt)),
      y: Math.min(1, Math.max(0, Number(track.field_y) + (track.field_vy || 0) * dt)),
    };
  };

  const fieldMotionDistance = (track, det, dt) => {
    if (det.field_x == null || det.field_y == null) return null;
    const predicted = predictedField(track, dt);
    if (!predicted) return null;
    return Math.hypot(predicted.x - Number(det.field_x), predicted.y - Number(det.field_y));
  };

  const plausibleFieldMotion = (track, det, dt) => {
    const dist = fieldMotionDistance(track, det, dt);
    if (dist == null) return true;
    const gate = fieldJumpSlack + maxFieldSpeedNormPerSecond * Math.max(1 / 30, dt);
    return dist <= gate;
  };

  const nearestReservedTrackForDet = (det, activeTracks) => {
    if (det.field_x == null || det.field_y == null) return null;
    let best = null;
    for (const track of activeTracks) {
      if (allianceOfLabel(track.label) !== allianceOfLabel(det.label)) continue;
      if (track.field_x == null || track.field_y == null) continue;
      const dist = Math.hypot(Number(track.field_x) - Number(det.field_x), Number(track.field_y) - Number(det.field_y));
      if (!best || dist < best.dist) best = { track, dist };
    }
    return best;
  };

  const processedFrames = frames.map((frame) => {
    const dets = (frame.detections || [])
      .filter(det => detectionInSection(det, sectionOfInterest, vw, vh))
      .filter(det => !detectionInZones(det, ignoreZones));
    const frameTime = frame.video_ts ?? 0;
    const activeTracks = [...tracks.values()].filter(track => frameTime - track.lastSeen <= reacquireSeconds);
    const assignments = [];
    const usedDetIdx = new Set();
    const usedTrackIds = new Set();

    for (let detIdx = 0; detIdx < dets.length; detIdx += 1) {
      const det = dets[detIdx];
      const persistedId = Number(det.robot_id || 0);
      const dc = detCenter(det);
      let best = null;
      let bestScore = -Infinity;
      for (const track of activeTracks) {
        if (usedTrackIds.has(track.id) || allianceOfLabel(track.label) !== allianceOfLabel(det.label)) continue;
        if (persistedId && track.id !== persistedId) continue;
        const dt = Math.max(0, frameTime - track.lastFrameTime);
        const fieldDist = fieldMotionDistance(track, det, dt);
        if (!plausibleFieldMotion(track, det, dt)) continue;
        const predicted = offsetBox(track.bbox, track.vx, track.vy, dt, vw, vh);
        const pc = detCenter({ bbox: predicted });
        const dist = Math.hypot(dc.cx - pc.cx, dc.cy - pc.cy);
        const diag = Math.hypot(predicted[2] - predicted[0], predicted[3] - predicted[1]);
        const missingFor = Math.max(0, frameTime - track.lastSeen);
        const gate = Math.max(45, diag * (0.75 + missingFor * 0.08));
        const iou = bboxIou(predicted, det.bbox);
        if (missingFor > 0.001 && iou < 0.32) continue;
        if (dist > gate && iou < 0.22) continue;
        const fieldScore = fieldDist == null ? 0 : fieldDist * 900;
        const score = iou * 1000 - dist - fieldScore - missingFor * 260 + (persistedId ? 5000 : 0);
        if (score > bestScore) {
          bestScore = score;
          best = { track, predicted };
        }
      }
      if (best) assignments.push({ detIdx, ...best, score: bestScore });
    }

    assignments
      .sort((a, b) => b.score - a.score)
      .forEach(({ detIdx, track, predicted }) => {
        if (usedDetIdx.has(detIdx) || usedTrackIds.has(track.id)) return;
        const det = dets[detIdx];
        const dt = Math.max(1e-3, frameTime - track.lastFrameTime);
        const blendedBox = lerpBox(predicted, det.bbox, smoothAlpha);
        const prevCenter = detCenter({ bbox: track.bbox });
        const nextCenter = detCenter({ bbox: blendedBox });
        track.vx = lerp(track.vx, (nextCenter.cx - prevCenter.cx) / dt, 0.45);
        track.vy = lerp(track.vy, (nextCenter.cy - prevCenter.cy) / dt, 0.45);
        if (det.field_x != null && det.field_y != null && track.field_x != null && track.field_y != null) {
          track.field_vx = lerp(track.field_vx || 0, (Number(det.field_x) - track.field_x) / dt, 0.35);
          track.field_vy = lerp(track.field_vy || 0, (Number(det.field_y) - track.field_y) / dt, 0.35);
        }
        track.bbox = blendedBox;
        track.field_x = det.field_x != null ? Number(det.field_x) : track.field_x;
        track.field_y = det.field_y != null ? Number(det.field_y) : track.field_y;
        track.confidence = det.confidence;
        track.lastFrameTime = frameTime;
        track.lastSeen = frameTime;
        usedDetIdx.add(detIdx);
        usedTrackIds.add(track.id);
      });

    dets.forEach((det, detIdx) => {
      if (usedDetIdx.has(detIdx)) return;
      const persistedId = Number(det.robot_id || 0);
      const reserved = nearestReservedTrackForDet(det, activeTracks);
      if (reserved && reserved.track.id !== persistedId && reserved.dist < 0.08) return;
      const id = validRobotIdForLabel(persistedId, det.label)
        ? persistedId
        : nextRobotIdForLabel(det.label);
      if (!id) return;
      const existingTrack = tracks.get(id);
      if (existingTrack && !plausibleFieldMotion(existingTrack, det, Math.max(0, frameTime - existingTrack.lastFrameTime))) return;
      tracks.set(id, {
        id,
        label: det.label,
        bbox: det.bbox,
        confidence: det.confidence,
        field_x: det.field_x,
        field_y: det.field_y,
        field_vx: 0,
        field_vy: 0,
        vx: 0,
        vy: 0,
        lastFrameTime: frameTime,
        lastSeen: frameTime,
      });
    });

    const detections = suppressOverlappingDetections([...tracks.values()]
      .filter(track => frameTime - track.lastSeen <= visibleCoastSeconds)
      .map(track => {
        const missingFor = Math.max(0, frameTime - track.lastSeen);
        const predicted = missingFor > 0
          ? offsetBox(track.bbox, track.vx, track.vy, missingFor, vw, vh)
          : track.bbox;
        const predictedFieldX = track.field_x == null
          ? track.field_x
          : Math.min(1, Math.max(0, track.field_x + (track.field_vx || 0) * missingFor));
        const predictedFieldY = track.field_y == null
          ? track.field_y
          : Math.min(1, Math.max(0, track.field_y + (track.field_vy || 0) * missingFor));
        return {
          bbox: predicted,
          confidence: Math.max(0, track.confidence * (1 - missingFor / (visibleCoastSeconds * 1.25))),
          label: track.label,
          robot_id: track.id,
          _trackId: track.id,
          _predicted: missingFor > 0,
          field_x: predictedFieldX,
          field_y: predictedFieldY,
          tracking_debug: missingFor > 0 ? { reason: "coasted_motion_prediction" } : undefined,
        };
      }));

    for (const [trackId, track] of tracks) {
      if (frameTime - track.lastSeen > reacquireSeconds) tracks.delete(trackId);
    }

    return { ...frame, detections };
  });
  return repairAndSmoothFieldTracks(processedFrames, options);
}

function interpolateDetections(prevDets, nextDets, alpha) {
  if (!prevDets?.length) return nextDets || [];
  if (!nextDets?.length) return prevDets || [];
  const t = smoothStep(alpha);
  const prevUsed = new Set();
  const nextUsed = new Set();
  const blended = [];

  const prevSorted = prevDets
    .map((det, idx) => ({ det, idx, ...detCenter(det) }))
    .sort((a, b) => a.cx - b.cx || a.cy - b.cy);
  const nextSorted = nextDets
    .map((det, idx) => ({ det, idx, ...detCenter(det) }))
    .sort((a, b) => a.cx - b.cx || a.cy - b.cy);

  for (const p of prevSorted) {
    let best = null;
    let bestScore = Infinity;
    for (const n of nextSorted) {
      if (nextUsed.has(n.idx)) continue;
      if (p.det._trackId && n.det._trackId && p.det._trackId !== n.det._trackId) continue;
      const prevAlliance = String(p.det.label || "").toLowerCase().includes("red") ? "red" : String(p.det.label || "").toLowerCase().includes("blue") ? "blue" : p.det.label;
      const nextAlliance = String(n.det.label || "").toLowerCase().includes("red") ? "red" : String(n.det.label || "").toLowerCase().includes("blue") ? "blue" : n.det.label;
      if (prevAlliance !== nextAlliance) continue;
      const dx = p.cx - n.cx;
      const dy = p.cy - n.cy;
      const score = dx * dx + dy * dy;
      if (score < bestScore) {
        bestScore = score;
        best = n;
      }
    }
    if (best) {
      prevUsed.add(p.idx);
      nextUsed.add(best.idx);
      const [px1, py1, px2, py2] = p.det.bbox;
      const [nx1, ny1, nx2, ny2] = best.det.bbox;
      blended.push({
        ...p.det,
        _predicted: p.det._predicted && best.det._predicted,
        bbox: [
          lerp(px1, nx1, t),
          lerp(py1, ny1, t),
          lerp(px2, nx2, t),
          lerp(py2, ny2, t),
        ],
        confidence: lerp(p.det.confidence, best.det.confidence, t),
        field_x: p.det.field_x != null && best.det.field_x != null ? lerp(p.det.field_x, best.det.field_x, t) : p.det.field_x ?? best.det.field_x,
        field_y: p.det.field_y != null && best.det.field_y != null ? lerp(p.det.field_y, best.det.field_y, t) : p.det.field_y ?? best.det.field_y,
      });
    }
  }

  for (const p of prevSorted) {
    if (!prevUsed.has(p.idx)) blended.push(p.det);
  }
  for (const n of nextSorted) {
    if (!nextUsed.has(n.idx)) blended.push(n.det);
  }

  return blended;
}

function PlayerView({ id, route, navigate }) {
  const routeJobId = route?.from?.view === "job" ? route.from.id : null;
  const routeMatchId = route?.from?.view === "match" ? route.from.id : null;
  const job = JOBS.find(x => x.id === id) || (routeJobId ? JOBS.find(x => x.id === routeJobId) : null);
  const m = (job
    ? MATCHES.find(x => x.id === job.match || x.key === job.match)
    : (routeMatchId ? MATCHES.find(x => x.id === routeMatchId || x.key === routeMatchId) : getMatch(id))) || MATCHES.find(x => x.tracked);
  const hasTopDown = job ? hasJobCalibration(job) : hasTopDownForMatch(m);
  const videoSrc = job?.status === "complete" ? `/api/jobs/${encodeURIComponent(job.id)}/source-video` : null;
  const { data: detData, loading: detLoading } = useDetections(job?.status === "complete" ? job.id : null);

  const videoRef = React.useRef(null);
  const [videoTime, setVideoTime] = React.useState(0);
  const [videoDuration, setVideoDuration] = React.useState(REBUILT_TIMING.total);
  const [playing, setPlaying] = React.useState(false);
  const [conf, setConf] = React.useState(0.3);
  const [overlays, setOverlays] = React.useState({
    boxes: true, labels: true, conf: true, alliance: true,
  });
  const [ignoredDets, setIgnoredDets] = React.useState(new Set());
  const [selectedDet, setSelectedDet] = React.useState(null);
  const [calibrationDetails, setCalibrationDetails] = React.useState(null);
  const [tracks, setTracks] = React.useState([]);
  const [tracksLoading, setTracksLoading] = React.useState(false);

  const stageRef = React.useRef(null);
  const vw = detData?.video_width || 1280;
  const vh = detData?.video_height || 720;
  const sectionOfInterest = calibrationDetails?.section_of_interest || null;
  const projectedFrames = React.useMemo(
    () => detData ? rebuildProjectedFieldFrames(detData.frames, calibrationDetails, vw, vh) : [],
    [detData, calibrationDetails, vw, vh],
  );
  const trackedFrames = React.useMemo(
    () => projectedFrames.length ? buildMotionTrackedFrames(projectedFrames, vw, vh, [], sectionOfInterest) : [],
    [projectedFrames, vw, vh, sectionOfInterest],
  );
  const trackAssignments = React.useMemo(() => {
    const byId = new Map();
    for (const track of tracks) {
      const shortId = String(track.track_id || "").replace(`${job?.id || ""}_`, "");
      const team = TEAMS.find(t => t.key === track.team_key);
      byId.set(shortId, { ...track, shortId, teamNumber: team?.num || (track.team_key ? String(track.team_key).replace(/^frc/, "") : null) });
    }
    return byId;
  }, [tracks, job?.id]);
  const assignableTeams = React.useMemo(() => {
    if (m && (m.red.length || m.blue.length)) {
      return [
        ...m.red.map((num, idx) => ({ num, key: `frc${num}`, label: `R${idx + 1} · ${num}`, alliance: "red" })),
        ...m.blue.map((num, idx) => ({ num, key: `frc${num}`, label: `B${idx + 1} · ${num}`, alliance: "blue" })),
      ];
    }
    return TEAMS
      .slice()
      .sort((a, b) => a.num - b.num)
      .map(team => ({ num: team.num, key: team.key || `frc${team.num}`, label: `${team.num} · ${team.name}`, alliance: "" }));
  }, [m?.id]);

  const seekVideoTime = React.useCallback((nextTime) => {
    const value = typeof nextTime === "function" ? nextTime(videoRef.current?.currentTime ?? videoTime) : nextTime;
    const maxTime = Number.isFinite(videoDuration) && videoDuration > 0 ? videoDuration : REBUILT_TIMING.total;
    const clamped = Math.min(maxTime, Math.max(0, value));
    setVideoTime(clamped);
    if (videoRef.current && Number.isFinite(clamped)) {
      videoRef.current.currentTime = clamped;
    }
  }, [videoDuration, videoTime]);

  const setVideoPlaying = React.useCallback((nextPlaying) => {
    setPlaying((current) => {
      const value = typeof nextPlaying === "function" ? nextPlaying(current) : nextPlaying;
      const v = videoRef.current;
      if (v) {
        if (value) {
          v.play().catch(() => setPlaying(false));
        } else {
          v.pause();
        }
      }
      return value;
    });
  }, []);

  React.useEffect(() => {
    const calibrationId = job?.calibration_id || job?.calibration;
    if (!calibrationId || calibrationId === "none") {
      setCalibrationDetails(null);
      return;
    }
    let cancelled = false;
    fetch(`/api/calibrations/${encodeURIComponent(calibrationId)}`)
      .then(res => res.ok ? res.json() : Promise.reject(res.status))
      .then(data => {
        if (!cancelled) setCalibrationDetails(normalizeBackendCalibration(data));
      })
      .catch(() => {
        if (!cancelled) setCalibrationDetails(null);
      });
    return () => { cancelled = true; };
  }, [job?.calibration_id, job?.calibration]);

  React.useEffect(() => {
    if (!job?.id || job.status !== "complete") return undefined;
    let cancelled = false;
    const loadTracks = async () => {
      setTracksLoading(true);
      try {
        const res = await fetch(`/api/jobs/${encodeURIComponent(job.id)}/tracks`);
        if (!res.ok) throw new Error(`tracks ${res.status}`);
        const data = await res.json();
        if (!cancelled) setTracks(data.tracks || []);
      } catch {
        if (!cancelled) setTracks([]);
      } finally {
        if (!cancelled) setTracksLoading(false);
      }
    };
    loadTracks();
    return () => { cancelled = true; };
  }, [job?.id, job?.status]);

  const assignDetectionTeam = async (robotId, teamKey) => {
    if (!job?.id || !robotId) return;
    const shortId = String(robotId);
    try {
      const body = teamKey ? { team_key: teamKey } : { team_key: null };
      const res = await fetch(`/api/jobs/${encodeURIComponent(job.id)}/tracks/${encodeURIComponent(shortId)}/assignment`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(`assignment failed (${res.status})`);
      const data = await res.json();
      setTracks(prev => prev.map(t => {
        if (t.track_id === data.track_id) {
          return { ...t, team_key: data.team_key || null, alliance: data.alliance || t.alliance, station: data.station ?? t.station };
        }
        if (teamKey && t.team_key === teamKey) return { ...t, team_key: null };
        return t;
      }));
      const teamNum = teamKey ? teamKey.replace(/^frc/, "") : null;
      toast.success(teamNum ? `Detection #${shortId} assigned to ${teamNum}` : `Detection #${shortId} unassigned`);
    } catch (error) {
      toast.error("Could not assign team", { description: error.message });
    }
  };

  React.useEffect(() => {
    const v = videoRef.current;
    if (!v) return;
    let rafId = 0;
    const syncTime = () => {
      setVideoTime(v.currentTime);
      if (!v.paused && !v.ended) {
        rafId = requestAnimationFrame(syncTime);
      }
    };
    const onPlay = () => setPlaying(true);
    const onPause = () => {
      setPlaying(false);
      cancelAnimationFrame(rafId);
      rafId = 0;
      setVideoTime(v.currentTime);
    };
    const onLoadedMetadata = () => {
      if (Number.isFinite(v.duration) && v.duration > 0) {
        setVideoDuration(v.duration);
      }
    };
    v.addEventListener("timeupdate", syncTime);
    v.addEventListener("play", onPlay);
    v.addEventListener("pause", onPause);
    v.addEventListener("loadedmetadata", onLoadedMetadata);
    onLoadedMetadata();
    if (!v.paused) {
      rafId = requestAnimationFrame(syncTime);
    }
    return () => {
      cancelAnimationFrame(rafId);
      v.removeEventListener("timeupdate", syncTime);
      v.removeEventListener("play", onPlay);
      v.removeEventListener("pause", onPause);
      v.removeEventListener("loadedmetadata", onLoadedMetadata);
    };
  }, [videoSrc]);

  const { prev: currentFrame, next: nextFrame, alpha: frameAlpha } = trackedFrames.length
    ? findFrameRangeAtTime(trackedFrames, videoTime)
    : { prev: null, next: null, alpha: 0 };
  const currentDets = interpolateDetections(currentFrame?.detections || [], nextFrame?.detections || [], frameAlpha);
  const inFrameDets = currentDets;
  const activeDets = inFrameDets.filter(d => !ignoredDets.has(detKey(d)));
  const visibleDets = activeDets.filter(d => d.confidence >= conf);
  const ev = getEvent(m?.event_id);
  const from = route?.from;
  const fromJob = from?.view === "job" ? JOBS.find(x => x.id === from.id) : null;
  const fromMatch = from?.view === "match" ? MATCHES.find(x => x.id === from.id || x.key === from.id) : null;
  const crumbMatch = fromMatch || (fromJob ? MATCHES.find(x => x.id === fromJob.match || x.key === fromJob.match) : m);
  const crumbEvent = getEvent(crumbMatch?.event_id);

  const toggleIgnore = (det) => {
    const key = detKey(det);
    setIgnoredDets(prev => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key); else next.add(key);
      return next;
    });
  };

  return (
    <>
      <div className="view-head">
        <div>
          {from?.view === "job" ? (
            <CrumbBar crumbs={[
              { label: "Jobs", onClick: ()=>navigate({view:"jobs"}) },
              { label: fromJob?.id || from.id, onClick: ()=>fromJob && navigate({view:"job", id: fromJob.id}) },
              { label: crumbEvent?.code, onClick: ()=>crumbEvent && navigate({view:"event", id: crumbEvent.id}) },
              { label: crumbMatch?.label, onClick: ()=>crumbMatch && navigate({view:"match", id: crumbMatch.id}) },
              { label: "Player" },
            ]}/>
          ) : (
          <CrumbBar crumbs={[
            { label: ev?.code, onClick: ()=>navigate({view:"event", id: ev?.id}) },
            { label: m?.label, onClick: ()=>navigate({view:"match", id: m?.id}) },
            { label: "Player" },
          ]}/>
          )}
          <h1 style={{ marginTop: 4 }}>{m?.label || job?.id} · detection player</h1>
        </div>
        <div className="tail">
          {detData && <span className="muted" style={{ fontSize: 12 }}>{detData.total_detections.toLocaleString()} detections across {detData.frames_processed} frames</span>}
          <button className="btn" disabled={!hasTopDown} onClick={()=>hasTopDown && navigate({view:"tracking", id: job?.id || m?.id})}>
            <Icon name="topdown" size={12}/> Top-down only
          </button>
          <button className="btn" onClick={()=>navigate({view:"heatmap", match: m?.id})}>
            <Icon name="heatmap" size={12}/> Heatmap
          </button>
        </div>
      </div>

      <div className="view-body" style={{ padding: 0, display: "grid", gridTemplateColumns: "1fr 320px", gap: 0, minHeight: 0 }}>
        {/* Stage */}
        <div style={{ padding: 12, display: "flex", flexDirection: "column", gap: 10, minHeight: 0 }}>
          <div ref={stageRef} style={{
            position: "relative", background: "#000", borderRadius: 8, overflow: "hidden",
            border: "1px solid var(--border)", flex: 1, minHeight: 360,
            cursor: "default",
          }}>
            {videoSrc ? (
              <video
                ref={videoRef}
                key={videoSrc}
                src={videoSrc}
                preload="metadata"
                muted
                playsInline
                onClick={() => setVideoPlaying(p => !p)}
                style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain", background: "#000" }}
              />
            ) : (
              <div className="inference-empty" style={{ position: "absolute", inset: 0, borderRadius: 0 }}>
                <Icon name="play" size={22}/>
                <div>
                  <strong>{detLoading ? "Loading detections..." : "Video unavailable"}</strong>
                  <p>{job ? "Open a completed job to view detections." : "No job selected."}</p>
                </div>
              </div>
            )}
            {/* SVG overlay for bounding boxes */}
            {overlays.boxes && activeDets.length > 0 && (
              <svg viewBox={`0 0 ${vw} ${vh}`} preserveAspectRatio="xMidYMid meet"
                   style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}>
                {visibleDets.map((det, i) => {
                  const [x1, y1, x2, y2] = det.bbox;
                  const isSelected = selectedDet === detKey(det);
                  const color = overlays.alliance
                    ? (det.label === "red" ? "rgba(255,70,70,0.9)" : det.label === "blue" ? "rgba(50,130,255,0.9)" : "rgba(255,180,40,0.9)")
                    : "rgba(42,181,255,0.9)";
                  return (
                    <g key={det._trackId || `${det.label}-${i}`} style={{ pointerEvents: "all", cursor: "pointer" }}>
                      <rect x={x1} y={y1} width={x2-x1} height={y2-y1}
                            fill="none" stroke={color} strokeWidth={isSelected ? 3 : 2}
                            strokeOpacity={det._predicted ? 0.62 : 1}/>
                      {(overlays.labels || overlays.conf) && (
                        <>
                          <rect x={x1} y={Math.max(0, y1 - 22)} width={overlays.conf ? 110 : 50} height="22"
                                fill={color} rx="2"/>
                          {overlays.labels && (
                            <text x={x1 + 4} y={Math.max(0, y1 - 22) + 15}
                                  fontFamily="Geist Mono, monospace" fontSize="13" fontWeight="600" fill="white">{labelForDetection(det, trackAssignments)}</text>
                          )}
                          {overlays.conf && (
                            <text x={x1 + (overlays.labels ? 50 : 4)} y={Math.max(0, y1 - 22) + 15}
                                  fontFamily="Geist Mono, monospace" fontSize="11" fill="white" opacity="0.9">{det.confidence.toFixed(2)}</text>
                          )}
                        </>
                      )}
                    </g>
                  );
                })}
              </svg>
            )}
            {/* Calibration section overlay */}
            <svg className="zone-overlay" viewBox={`0 0 ${vw} ${vh}`} preserveAspectRatio="xMidYMid meet"
                 style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}>
              {sectionOfInterest && (
                <g pointerEvents="none">
                  <path
                    d={`M0 0H${vw}V${vh}H0Z M${sectionOfInterest.x1*vw} ${sectionOfInterest.y1*vh}H${sectionOfInterest.x2*vw}V${sectionOfInterest.y2*vh}H${sectionOfInterest.x1*vw}Z`}
                    fill="rgba(0,0,0,0.24)"
                    fillRule="evenodd"
                  />
                  <rect
                    x={sectionOfInterest.x1 * vw}
                    y={sectionOfInterest.y1 * vh}
                    width={(sectionOfInterest.x2 - sectionOfInterest.x1) * vw}
                    height={(sectionOfInterest.y2 - sectionOfInterest.y1) * vh}
                    fill="rgba(42,181,255,0.08)"
                    stroke="rgba(42,181,255,0.75)"
                    strokeWidth="2"
                    strokeDasharray="8 5"
                  />
                </g>
              )}
            </svg>
            {hasTopDown && projectedDetsToRobots(visibleDets).length > 0 && (
              <div style={{
                position: "absolute", right: 12, bottom: 12, width: 240,
                background: "oklch(0 0 0 / 0.72)", borderRadius: 8, padding: 8, border: "1px solid oklch(1 0 0 / 0.12)",
              }}>
                <div className="row" style={{ marginBottom: 4, color: "white", fontSize: 11 }}>
                  <Icon name="topdown" size={11}/> <span>Top-down</span>
                  <span className="grow"/>
                  <span className="mono" style={{ opacity: 0.7 }}>{job?.calibration || "calibrated"}</span>
                </div>
                <FieldSchematic showLabels={false}>
                  {projectedDetsToRobots(visibleDets).map((r, idx) => (
                    <RobotPip key={`${r.team}-${idx}`} x={r.x} y={r.y} team={r.team} alliance={r.alliance} size={110} showLabel={false}/>
                  ))}
                </FieldSchematic>
              </div>
            )}
          </div>

          {/* Timestamp */}
          <div className="row" style={{ gap: 8, fontSize: 12, color: "var(--text-3)" }}>
            <span className="mono">t = {fmtTime(videoTime)}</span>
            <span className="grow"/>
            <span className="mono">{activeDets.length} detections in frame</span>
            {ignoredDets.size > 0 && <span className="muted">({ignoredDets.size} filters)</span>}
          </div>

          <PhaseTimeline
            t={videoTime}
            setT={seekVideoTime}
            m={m}
            playing={playing}
            setPlaying={setVideoPlaying}
            duration={videoDuration}
            step={5}
            variant="player"
          />
        </div>

        {/* Side panel */}
        <div style={{ borderLeft: "1px solid var(--border)", background: "var(--bg-2)", overflow: "auto", display: "flex", flexDirection: "column" }}>
          {/* Confidence */}
          <div className="panel" style={{ margin: 12, marginBottom: 0 }}>
            <div className="hd">Detection</div>
            <div style={{ padding: 12, display: "flex", flexDirection: "column", gap: 10 }}>
              {sectionOfInterest && (
                <div className="row" style={{ fontSize: 11, color: "var(--text-3)" }}>
                  <Icon name="zone" size={11}/>
                  <span>Calibration section of interest</span>
                  <span className="grow"/>
                  <span className="mono">{Math.round((sectionOfInterest.x2 - sectionOfInterest.x1) * 100)}% x {Math.round((sectionOfInterest.y2 - sectionOfInterest.y1) * 100)}%</span>
                </div>
              )}
              <label className="field">
                <div className="row">
                  <span className="l">Confidence threshold</span>
                  <span className="grow"/>
                  <span className="mono">{conf.toFixed(2)}</span>
                </div>
                <input type="range" min="0" max="1" step="0.01" value={conf} onChange={e=>setConf(+e.target.value)}/>
                <div className="row" style={{ fontSize: 10.5, color: "var(--text-4)" }}>
                  <span>0.00</span><span className="grow"/><span>{visibleDets.length} of {activeDets.length} visible</span><span className="grow"/><span>1.00</span>
                </div>
              </label>
            </div>
          </div>

          {/* Overlay toggles */}
          <div className="panel" style={{ margin: 12, marginBottom: 0 }}>
            <div className="hd">Overlays</div>
            <div style={{ padding: 10, display: "flex", flexDirection: "column", gap: 8 }}>
              <OverlayRow color="var(--accent)" label="Bounding boxes" k="boxes" overlays={overlays} setOverlays={setOverlays}/>
              <OverlayRow color="var(--accent)" label="Labels"         k="labels" overlays={overlays} setOverlays={setOverlays}/>
              <OverlayRow color="var(--accent)" label="Confidence %"   k="conf"   overlays={overlays} setOverlays={setOverlays}/>
              <OverlayRow color="var(--red)"    label="Alliance color" k="alliance" overlays={overlays} setOverlays={setOverlays}/>
            </div>
          </div>

          {/* In-frame detections list */}
          <div className="panel" style={{ margin: 12, marginBottom: 0, flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
            <div className="hd">
              In frame
              <span className="tail mono muted">{tracksLoading ? "loading tracks" : `${activeDets.length}`}</span>
            </div>
            <div style={{ overflow: "auto" }}>
              {inFrameDets.length === 0 ? (
                <div className="muted" style={{ padding: 12, fontSize: 12 }}>{detLoading ? "Loading..." : "No detections at this timestamp."}</div>
              ) : (
              <table className="tbl" style={{ fontSize: 12 }}>
                <thead><tr>
                  <th style={{ width: 30 }}/>
                  <th>Label</th>
                  <th style={{ width: 112 }}>Team</th>
                  <th style={{ width: 55 }}>Conf.</th>
                  <th style={{ width: 35 }}/>
                </tr></thead>
                <tbody>
                  {inFrameDets.map((det, i) => {
                    const key = detKey(det);
                    const isIgnored = ignoredDets.has(key);
                    const belowConf = det.confidence < conf;
                    const color = det.label === "red" ? "var(--red)" : det.label === "blue" ? "var(--blue)" : "var(--text-4)";
                    const robotId = det.robot_id || det._trackId;
                    const assigned = robotId ? trackAssignments.get(String(robotId)) : null;
                    return (
                      <tr key={key}
                          className={selectedDet === key ? "selected" : ""}
                          onClick={() => setSelectedDet(selectedDet === key ? null : key)}
                          style={{ opacity: isIgnored || belowConf ? 0.35 : 1 }}>
                        <td><span style={{
                          display: "inline-block", width: 6, height: 14, borderRadius: 1.5, background: color,
                        }}/></td>
                        <td>
                          <span style={{ fontWeight: 500 }}>{labelForDetection(det, trackAssignments)}</span>
                          {robotId && <span className="muted" style={{ marginLeft: 6 }}>{det.label}</span>}
                          <div className="muted mono" style={{ fontSize: 10 }}>
                            {det.bbox.map(v => Math.round(v)).join(", ")}
                          </div>
                        </td>
                        <td>
                          {robotId ? (
                            <select
                              className="input"
                              value={assigned?.team_key || ""}
                              onClick={(e) => e.stopPropagation()}
                              onChange={(e) => assignDetectionTeam(robotId, e.target.value)}
                              style={{ height: 24, fontSize: 11, padding: "2px 6px" }}
                            >
                              <option value="">Unassigned</option>
                              {assignableTeams.map(team => (
                                <option key={team.key} value={team.key}>{team.label}</option>
                              ))}
                            </select>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                        <td><span className="mono">{det.confidence.toFixed(2)}</span></td>
                        <td>
                          <button
                            className={`btn sm ${isIgnored ? "primary" : "ghost"}`}
                            onClick={(e) => { e.stopPropagation(); toggleIgnore(det); }}
                            title={isIgnored ? "Restore" : "Ignore"}
                            style={{ padding: "2px 5px" }}
                          >
                            <Icon name={isIgnored ? "reload" : "eyeoff"} size={10}/>
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              )}
            </div>
          </div>

          {/* Ignored list summary */}
          {ignoredDets.size > 0 && (
            <div className="panel" style={{ margin: 12 }}>
              <div className="hd">
                Ignored patterns
                <span className="tail">
                  <button className="btn sm ghost" onClick={() => setIgnoredDets(new Set())}>Clear all</button>
                </span>
              </div>
              <div style={{ padding: 10, fontSize: 11, color: "var(--text-3)" }}>
                {ignoredDets.size} detection pattern{ignoredDets.size !== 1 ? "s" : ""} hidden.
                Ignored detections are hidden from bounding box overlays across all frames.
              </div>
            </div>
          )}
        </div>
      </div>
    </>
  );
}

function detKey(det) {
  if (det._trackId) return `${det.label}_track_${det._trackId}`;
  return `${det.label}_${det.bbox.map(v => Math.round(v)).join("_")}`;
}

function labelForDetection(det, trackAssignments) {
  const robotId = det.robot_id || det._trackId;
  if (!robotId) return det.label;
  const assigned = trackAssignments?.get(String(robotId));
  return assigned?.teamNumber ? `${assigned.teamNumber}` : `#${robotId}`;
}

function projectedDetsToRobots(dets) {
  return (dets || [])
    .filter(det => det.field_x != null && det.field_y != null)
    .map((det, i) => ({
      team: det.robot_id ? `#${det.robot_id}` : String(i + 1),
      alliance: det.label === "blue" ? "blue" : det.label === "red" ? "red" : "",
      x: Number(det.field_x),
      y: Number(det.field_y),
      confidence: det.confidence,
    }));
}

function buildTopDownRobotsFromFrames(frames, t, trailSeconds = 6, minConfidence = 0, trackAssignments = null) {
  if (!frames?.length) return [];
  const lastTs = frames[frames.length - 1]?.video_ts ?? t;
  const effectiveT = Math.min(Math.max(0, t), lastTs);
  const byRobot = new Map();
  for (const frame of frames) {
    if ((frame.video_ts ?? 0) > effectiveT) break;
    if ((frame.video_ts ?? 0) < effectiveT - trailSeconds) continue;
    for (const det of frame.detections || []) {
      if (det.field_x == null || det.field_y == null) continue;
      if ((det.confidence ?? 0) < minConfidence) continue;
      const key = Number(det.robot_id || det.track_id || 0);
      if (!key) continue;
      const assigned = trackAssignments?.get(String(key));
      const robot = byRobot.get(key) || {
        team: assigned?.teamNumber ? String(assigned.teamNumber) : `#${key}`,
        alliance: det.label === "blue" ? "blue" : det.label === "red" ? "red" : "",
        path: [],
      };
      robot.path.push({
        x: Number(det.field_x),
        y: Number(det.field_y),
        conf: det.confidence,
        video_ts: frame.video_ts ?? 0,
        predicted: !!det._predicted,
      });
      byRobot.set(key, robot);
    }
  }
  return [...byRobot.values()]
    .filter(robot => robot.path.length > 0)
    .map(robot => {
      const path = robot.path
        .filter((point, idx, arr) => {
          if (idx === 0) return true;
          const prev = arr[idx - 1];
          return Math.hypot(point.x - prev.x, point.y - prev.y) > 0.001 || Math.abs((point.video_ts ?? 0) - (prev.video_ts ?? 0)) > 0.18;
        });
      return { ...robot, path };
    });
}

function OverlayRow({ color, label, k, overlays, setOverlays }) {
  const on = overlays[k];
  return (
    <div className="row" style={{ justifyContent: "space-between" }} onClick={()=>setOverlays(o=>({...o, [k]:!o[k]}))}>
      <span className="row" style={{ gap: 8 }}>
        <span style={{ width: 4, height: 14, background: color, borderRadius: 1 }}/>
        <span style={{ fontSize: 12 }}>{label}</span>
      </span>
      <Toggle on={on}/>
    </div>
  );
}

function Toggle({ on }) {
  return (
    <span style={{
      width: 26, height: 14, borderRadius: 10, background: on ? "var(--accent)" : "var(--border-2)",
      position: "relative", transition: "background 100ms",
    }}>
      <span style={{
        position: "absolute", top: 1.5, left: on ? 13 : 1.5,
        width: 11, height: 11, borderRadius: "50%", background: "white",
        transition: "left 120ms",
      }}/>
    </span>
  );
}

function PhaseTimeline({ t, setT, m, playing, setPlaying, duration = REBUILT_TIMING.total, step = 5, variant = "default" }) {
  const total = Number.isFinite(duration) && duration > 0 ? duration : REBUILT_TIMING.total;
  const segments = React.useMemo(() => clippedTimingSegments(total), [total]);
  const phase = rebuiltPhaseAt(t, m, total);
  const railRef = React.useRef(null);
  const [scrubbing, setScrubbing] = React.useState(false);
  const seekFromClient = (clientX) => {
    const r = railRef.current.getBoundingClientRect();
    setT(Math.min(total, Math.max(0, ((clientX - r.left) / r.width) * total)));
  };
  const onPointerDown = (e) => {
    e.preventDefault();
    railRef.current.setPointerCapture(e.pointerId);
    setScrubbing(true);
    seekFromClient(e.clientX);
  };
  const onPointerMove = (e) => {
    if (!scrubbing) return;
    seekFromClient(e.clientX);
  };
  const onPointerUp = (e) => {
    if (railRef.current?.hasPointerCapture(e.pointerId)) {
      railRef.current.releasePointerCapture(e.pointerId);
    }
    setScrubbing(false);
  };
  const stop = (fn) => (e) => {
    e.stopPropagation();
    fn();
  };
  const redState = phase.redActive ? "active" : phase.id === "switch" ? "set" : "inactive";
  const blueState = phase.blueActive ? "active" : phase.id === "switch" ? "set" : "inactive";
  return (
    <div className={`match-time-system ${variant === "player" ? "player-time-system" : ""}`}>
      <div className="match-time-top">
        <div className={`alliance-status red ${phase.redActive ? "is-active" : ""}`}>
          <span className={`live-dot ${phase.redActive ? "on" : ""}`}/>
          <span className="alliance-name">Red</span>
          <span className="state">{redState}</span>
        </div>
        <div className="time-core">
          <span className={`phase-chip ${phase.id}`}>{phase.name}</span>
          <span className="clock-main">{fmtTime(phase.remaining)}</span>
          <span className="divider"/>
          <span className="clock-secondary">{fmtTime(t)}</span>
        </div>
        <div className={`alliance-status blue ${phase.blueActive ? "is-active" : ""}`}>
          <span className={`live-dot ${phase.blueActive ? "on" : ""}`}/>
          <span className="alliance-name">Blue</span>
          <span className="state">{blueState}</span>
        </div>
      </div>
      <div className="match-subline">
        <span>{phase.id === "switch" ? `${phase.nextActive.toUpperCase()} opens Shift 1` : `${phase.matchRemaining.toFixed(0)}s match left`}</span>
        <span>{phase.seed.toUpperCase()} auto seed</span>
      </div>
      <div
        ref={railRef}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        className={`match-phase-rail ${scrubbing ? "scrubbing" : ""}`}
        role="slider"
        aria-label="Match timeline"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={Math.round(t)}
      >
        {segments.map(seg => (
          <div
            key={seg.id}
            className={`phase-seg ${seg.id} ${phase.id === seg.id ? "current" : ""}`}
            style={{ width: `${(seg.visibleDuration/total)*100}%` }}
          >
            <span>{seg.label}</span>
          </div>
        ))}
        <div className="match-playhead" style={{ left: `calc(${(Math.min(t, total)/total)*100}% - 1px)` }}/>
      </div>
      <div className="match-controls">
        <button className="hud-btn" onClick={stop(() => setT(Math.max(0, t-step)))} aria-label={`Back ${step} seconds`}>
          <Icon name="rewind" size={12}/>
        </button>
        <button className="hud-btn play" onClick={stop(() => setPlaying(p=>!p))} aria-label={playing ? "Pause" : "Play"}>
          <Icon name={playing?"pause":"play"} size={13}/>
        </button>
        <button className="hud-btn" onClick={stop(() => setT(Math.min(total, t+step)))} aria-label={`Forward ${step} seconds`}>
          <Icon name="ff" size={12}/>
        </button>
        <span className="hud-time mono">{fmtTime(t)} <span>/ {fmtTime(total)}</span></span>
      </div>
    </div>
  );
}

// ─── Video stage with overlays ───────────────────────────────
function VideoStage({ m, job, videoSrc, hasTopDown, t, frame, robots, overlays, selectedRobot, setSelectedRobot }) {
  return (
    <div style={{ position: "absolute", inset: 0 }}>
      {videoSrc ? (
        <video
          key={videoSrc}
          src={videoSrc}
          controls
          preload="metadata"
          style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain", background: "#000" }}
        />
      ) : (
        <div className="inference-empty" style={{ position: "absolute", inset: 0, borderRadius: 0 }}>
          <Icon name="play" size={22}/>
          <div>
            <strong>Annotated video unavailable</strong>
            <p>{job ? "The annotated video will appear here when the job completes." : "Open a completed job to view its annotated video."}</p>
          </div>
        </div>
      )}
      <svg viewBox="0 0 1280 720" preserveAspectRatio="xMidYMid meet" style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}>
        <defs>
          <radialGradient id="vig" cx="50%" cy="50%" r="60%">
            <stop offset="0%" stopColor="oklch(0.28 0.04 95)" stopOpacity="1"/>
            <stop offset="100%" stopColor="oklch(0.14 0.02 95)" stopOpacity="1"/>
          </radialGradient>
        </defs>
        {!videoSrc && <rect width="1280" height="720" fill="url(#vig)"/>}
        {/* field viewed in perspective */}
        {!videoSrc && <g opacity="0.9">
          <polygon points="100,560 1180,560 980,220 300,220" fill="oklch(0.30 0.04 95)" stroke="oklch(0.78 0.04 95)" strokeOpacity="0.5" strokeWidth="2"/>
          {/* red zone */}
          <polygon points="100,560 320,560 380,220 300,220" fill="var(--red)" opacity="0.13"/>
          {/* blue zone */}
          <polygon points="1180,560 960,560 900,220 980,220" fill="var(--blue)" opacity="0.13"/>
          {/* center hex */}
          <polygon points="640,300 720,330 720,470 640,500 560,470 560,330" fill="oklch(0.34 0.04 95)" stroke="oklch(0.78 0.04 95)" strokeOpacity="0.5"/>
          {/* center line */}
          <line x1="640" y1="220" x2="640" y2="560" stroke="oklch(0.78 0.04 95)" strokeOpacity="0.4" strokeDasharray="6 6"/>
          {/* lane markers */}
          <line x1="380" y1="220" x2="320" y2="560" stroke="var(--red)" strokeOpacity="0.55" strokeWidth="1.5"/>
          <line x1="900" y1="220" x2="960" y2="560" stroke="var(--blue)" strokeOpacity="0.55" strokeWidth="1.5"/>
        </g>}

        {/* robots — projected into perspective using normalized field coords */}
        {robots.map(r => {
          const proj = projectField(r.current.x, r.current.y);
          const w = 80, h = 70;
          const color = overlays.alliance
            ? (r.alliance==="red" ? "var(--red)" : "var(--blue)")
            : "var(--accent)";
          // 4s trail
          const startIdx = Math.max(0, frame - 80);
          const trail = r.path.slice(startIdx, frame + 1);
          const isSel = selectedRobot === r.team;
          return (
            <g key={r.team} onClick={()=>setSelectedRobot(isSel?null:r.team)}>
              {/* shadow blob on ground */}
              <ellipse cx={proj.x} cy={proj.y + h*0.55} rx={w*0.55} ry={h*0.18}
                       fill="black" opacity="0.4"/>
              {/* trail */}
              {overlays.trails && trail.length > 1 && (
                <polyline
                  points={trail.map(p => { const q = projectField(p.x, p.y); return `${q.x},${q.y+h*0.4}`; }).join(" ")}
                  fill="none" stroke={color} strokeWidth="2" strokeOpacity="0.55"
                  strokeLinecap="round" strokeLinejoin="round" strokeDasharray="0"/>
              )}
              {/* bounding box */}
              {overlays.boxes && (
                <g>
                  <rect x={proj.x - w/2} y={proj.y - h*0.7} width={w} height={h}
                        fill="none" stroke={color} strokeWidth={isSel ? 3 : 2}/>
                  {(overlays.labels || overlays.conf) && (
                    <>
                      <rect x={proj.x - w/2} y={proj.y - h*0.7 - 22} width={overlays.conf?100:60} height="22"
                            fill={color} opacity="0.92"/>
                      {overlays.labels && (
                        <text x={proj.x - w/2 + 5} y={proj.y - h*0.7 - 6}
                              fontFamily="Geist Mono" fontSize="13" fontWeight="600" fill="white">{r.team}</text>
                      )}
                      {overlays.conf && (
                        <text x={proj.x - w/2 + 56} y={proj.y - h*0.7 - 6}
                              fontFamily="Geist Mono" fontSize="11" fill="white" opacity="0.9">{r.current.conf.toFixed(2)}</text>
                      )}
                    </>
                  )}
                </g>
              )}
            </g>
          );
        })}

        {/* HUD: top-left clock */}
        {overlays.clock && (
          <g transform="translate(20 20)">
            <rect width="190" height="36" rx="6" fill="oklch(0 0 0 / 0.6)"/>
            <text x="14" y="22" fontFamily="Geist Mono" fontSize="13" fill="white">t = {fmtTime(t)}</text>
            <text x="100" y="22" fontFamily="Geist Mono" fontSize="13" fill="white">{phaseOf(t)}</text>
          </g>
        )}
        {/* HUD: top-right job */}
        <g transform="translate(1080 20)">
          <rect width="180" height="36" rx="6" fill="oklch(0 0 0 / 0.55)"/>
          <text x="14" y="15" fontFamily="Geist Mono" fontSize="10" fill="white" opacity="0.6">JOB</text>
              <text x="14" y="29" fontFamily="Geist Mono" fontSize="12" fill="white">{job?.id || "match"} · {job?.status || "ready"}</text>
        </g>
      </svg>

      {/* mini minimap top-down */}
      {hasTopDown && overlays.minimap && (
        <div style={{
          position: "absolute", right: 12, bottom: 12, width: 240,
          background: "oklch(0 0 0 / 0.7)", borderRadius: 8, padding: 8, border: "1px solid oklch(1 0 0 / 0.1)",
        }}>
          <div className="row" style={{ marginBottom: 4, color: "white", fontSize: 11 }}>
            <Icon name="topdown" size={11}/> <span>Top-down</span>
            <span className="grow"/>
            <span className="mono" style={{ opacity: 0.7 }}>{job?.calibration || "calibrated"}</span>
          </div>
          <FieldSchematic showLabels={false}>
            {robots.map(r => (
              <RobotPip key={r.team}
                        x={r.current.x} y={r.current.y}
                        team={r.team} alliance={r.alliance}
                        size={110} showLabel={false}
                        faded={selectedRobot && selectedRobot !== r.team}/>
            ))}
          </FieldSchematic>
        </div>
      )}
    </div>
  );
}

// Project normalized (0..1, 0..1) field coords into perspective view coords
// for the video stage SVG (1280x720).
function projectField(nx, ny) {
  // top of field in view: (300,220) to (980,220); bottom: (100,560) to (1180,560)
  const topL = 300, topR = 980, bottomL = 100, bottomR = 1180;
  const topY = 220, bottomY = 560;
  const y = topY + ny * (bottomY - topY);
  const leftX  = topL + ny * (bottomL - topL);
  const rightX = topR + ny * (bottomR - topR);
  const x = leftX + nx * (rightX - leftX);
  return { x, y };
}

function fmtTime(s) {
  const sec = Math.max(0, s);
  const mm = Math.floor(sec / 60);
  const ss = (sec - mm*60).toFixed(1).padStart(4, "0");
  return `${mm}:${ss}`;
}

function phaseOf(t) {
  return rebuiltPhaseAt(t).name;
}

const KEY_EVENTS = [
  { t: 0.0,   lvl: "info", msg: "Match start · auto begins" },
  { t: 4.2,   lvl: "info", msg: "Red 254 leaves starting line" },
  { t: 7.8,   lvl: "ok",   msg: "Blue 118 scored auto coral L4" },
  { t: 11.6,  lvl: "ok",   msg: "Red 1678 scored auto coral L3" },
  { t: 20.0,  lvl: "info", msg: "Auto ends · switch delay" },
  { t: 23.0,  lvl: "info", msg: "Transition shift begins" },
  { t: 32.4,  lvl: "info", msg: "Blue 971 picked up algae" },
  { t: 41.8,  lvl: "warn", msg: "Lost track of red 3015 for 12 frames" },
  { t: 42.6,  lvl: "ok",   msg: "Re-acquired red 3015" },
  { t: 58.0,  lvl: "ok",   msg: "Red 254 scored algae processor" },
  { t: 71.4,  lvl: "info", msg: "Defense: blue 118 vs red 1678" },
  { t: 84.0,  lvl: "ok",   msg: "Blue 6328 scored coral L4" },
  { t: 102.5, lvl: "info", msg: "Red alliance pushed past center" },
  { t: 118.0, lvl: "ok",   msg: "Red 254 scored coral L4" },
  { t: 133.0, lvl: "info", msg: "Shift 4 ends · endgame begins" },
  { t: 141.2, lvl: "ok",   msg: "Red 1678 climbed (cage)" },
  { t: 148.6, lvl: "ok",   msg: "Blue 118 climbed (deep)" },
  { t: 163.0, lvl: "info", msg: "Match end" },
];

window.PlayerView = PlayerView;
window.fmtTime = fmtTime;
window.phaseOf = phaseOf;
window.Toggle = Toggle;
window.PhaseTimeline = PhaseTimeline;

function InferenceRequiredState({ title, detail }) {
  return (
    <div className="inference-empty">
      <Icon name="bot" size={18}/>
      <div>
        <strong>{title}</strong>
        <p>{detail}</p>
      </div>
    </div>
  );
}

function ZoneShareTable() {
  return (
    <table className="tbl">
      <tbody>
        <tr><td>Zone share</td><td className="muted">Generated after inference</td><td className="muted">—</td></tr>
        <tr><td>Loading</td><td className="muted">Generated after inference</td><td className="muted">—</td></tr>
        <tr><td>Scoring</td><td className="muted">Generated after inference</td><td className="muted">—</td></tr>
        <tr><td>Defense</td><td className="muted">Generated after inference</td><td className="muted">—</td></tr>
      </tbody>
    </table>
  );
}


// ===== view-tracking.jsx =====
// src/view-tracking.jsx — Top-down field tracker (large)

function TrackingView({ id, navigate }) {
  const target = getTrackingTarget(id);
  const routeJob = target.job || target.trackingJob;
  const trackingJob = target.trackingJob;
  const sourceJob = routeJob || trackingJob;
  const m = target.match || MATCHES.find(x => x.id === sourceJob?.match || x.key === sourceJob?.match) || MATCHES.find(x => x.tracked);
  const hasTopDown = !!trackingJob || hasTopDownForMatch(m);
  const { data: trackingDetData, loading: trackingLoading } = useDetections(trackingJob?.id);
  const [t, setT] = React.useState(72);
  const [playing, setPlaying] = React.useState(false);
  const [trailSeconds, setTrailSeconds] = React.useState(6);
  const [showTrails, setShowTrails] = React.useState(true);
  const [showLabels, setShowLabels] = React.useState(true);
  const [showZones, setShowZones] = React.useState(true);
  const [calibrationDetails, setCalibrationDetails] = React.useState(null);
  const [tracks, setTracks] = React.useState([]);
  const topDownConfidence = 0.3;
  const vw = trackingDetData?.video_width || 1280;
  const vh = trackingDetData?.video_height || 720;
  const sectionOfInterest = calibrationDetails?.section_of_interest || null;
  const zoneStorageKey = trackingJob ? `ignoreZones_${trackingJob.id}` : null;
  const [ignoreZones, setIgnoreZones] = React.useState(() => {
    if (!zoneStorageKey) return [];
    try { return JSON.parse(localStorage.getItem(zoneStorageKey)) || []; }
    catch { return []; }
  });
  const projectedFrames = React.useMemo(
    () => trackingDetData ? rebuildProjectedFieldFrames(trackingDetData.frames, calibrationDetails, vw, vh) : [],
    [trackingDetData, calibrationDetails, vw, vh]
  );
  const persistentFrames = React.useMemo(
    () => projectedFrames.length
      ? buildMotionTrackedFrames(projectedFrames, vw, vh, ignoreZones, sectionOfInterest)
      : [],
    [projectedFrames, vw, vh, ignoreZones, sectionOfInterest]
  );
  const trackAssignments = React.useMemo(() => {
    const byId = new Map();
    for (const track of tracks) {
      if (!track?.track_id || track.ignored) continue;
      const shortId = String(track.track_id).replace(`${trackingJob?.id || ""}_`, "");
      const team = TEAMS.find(t => t.key === track.team_key);
      byId.set(shortId, {
        ...track,
        shortId,
        teamNumber: team?.num || (track.team_key ? String(track.team_key).replace(/^frc/, "") : null),
      });
    }
    return byId;
  }, [tracks, trackingJob?.id]);
  const availableDuration = React.useMemo(() => {
    const lastFrameTs = trackingDetData?.frames?.at(-1)?.video_ts;
    if (Number.isFinite(lastFrameTs) && lastFrameTs > 0) return lastFrameTs;
    const lastPersistentTs = persistentFrames.at(-1)?.video_ts;
    if (Number.isFinite(lastPersistentTs) && lastPersistentTs > 0) return lastPersistentTs;
    return REBUILT_TIMING.total;
  }, [trackingDetData, persistentFrames]);
  const dets = React.useMemo(() => {
    const projected = buildTopDownRobotsFromFrames(persistentFrames, t, trailSeconds, topDownConfidence, trackAssignments);
    if (trackingJob || trackingDetData) return projected;
    return projected.length ? projected : (DETECTIONS[m?.id] || []);
  }, [persistentFrames, t, trailSeconds, trackingJob, trackingDetData, m?.id, trackAssignments]);
  const detTeamSignature = dets.map(r => r.team).join("|");
  const [selectedTeams, setSelectedTeams] = React.useState(new Set());

  React.useEffect(() => {
    if (!zoneStorageKey) {
      setIgnoreZones([]);
      return;
    }
    try { setIgnoreZones(JSON.parse(localStorage.getItem(zoneStorageKey)) || []); }
    catch { setIgnoreZones([]); }
  }, [zoneStorageKey]);

  React.useEffect(() => {
    const calibrationId = trackingJob?.calibration_id || trackingJob?.calibration;
    if (!calibrationId || calibrationId === "none") {
      setCalibrationDetails(null);
      return;
    }
    let cancelled = false;
    fetch(`/api/calibrations/${encodeURIComponent(calibrationId)}`)
      .then(res => res.ok ? res.json() : Promise.reject(res.status))
      .then(data => {
        if (!cancelled) setCalibrationDetails(normalizeBackendCalibration(data));
      })
      .catch(() => {
        if (!cancelled) setCalibrationDetails(null);
      });
    return () => { cancelled = true; };
  }, [trackingJob?.calibration_id, trackingJob?.calibration]);

  React.useEffect(() => {
    setSelectedTeams(new Set(dets.map(r => r.team)));
  }, [trackingJob?.id, detTeamSignature]);

  React.useEffect(() => {
    if (!trackingJob?.id) {
      setTracks([]);
      return undefined;
    }
    let cancelled = false;
    fetch(`/api/jobs/${encodeURIComponent(trackingJob.id)}/tracks`)
      .then(res => res.ok ? res.json() : Promise.reject(res.status))
      .then(data => {
        if (!cancelled) setTracks(data.tracks || []);
      })
      .catch(() => {
        if (!cancelled) setTracks([]);
      });
    return () => { cancelled = true; };
  }, [trackingJob?.id]);

  React.useEffect(() => {
    const lastTs = trackingDetData?.frames?.at(-1)?.video_ts;
    if (Number.isFinite(lastTs) && t > lastTs) setT(lastTs);
  }, [trackingDetData, t]);

  React.useEffect(() => {
    if (Number.isFinite(availableDuration) && availableDuration > 0 && t > availableDuration) {
      setT(availableDuration);
    }
  }, [availableDuration, t]);

  React.useEffect(() => {
    if (!playing) return;
    const iv = setInterval(() => setT(x => x >= availableDuration ? 0 : x + 0.1), 100);
    return () => clearInterval(iv);
  }, [playing, availableDuration]);

  const frame = Math.floor(t);
  const ev = getEvent(m?.event_id);
  const title = m?.label || sourceJob?.id || "Job";

  return (
    <>
      <div className="view-head">
        <div>
          <CrumbBar crumbs={[
            sourceJob ? { label: "Jobs", onClick: ()=>navigate({view:"jobs"}) } : { label: ev?.code, onClick: ()=>navigate({view:"event", id: ev?.id}) },
            sourceJob ? { label: sourceJob.id, onClick: ()=>navigate({view:"job", id: sourceJob.id}) } : { label: m?.label, onClick: ()=>navigate({view:"match", id: m?.id}) },
            { label: "Top-down" },
          ]}/>
          <h1 style={{ marginTop: 4 }}>{title} · top-down tracker</h1>
        </div>
        <div className="tail">
          <button className="btn" onClick={()=>navigate({view:"player", id: sourceJob?.id || m?.id, from: sourceJob ? { view: "job", id: sourceJob.id } : { view: "match", id: m?.id }})}>
            <Icon name="play" size={12}/> Video player
          </button>
          <button className="btn" onClick={()=>navigate({view:"heatmap", match: m?.id})}>
            <Icon name="heatmap" size={12}/> Heatmap
          </button>
        </div>
      </div>
      {!hasTopDown ? (
        <div className="view-body" style={{ padding: 12 }}>
          <InferenceRequiredState title="Top-down unavailable" detail="This job was run without a calibration, so field projection and top-down outputs are not available."/>
        </div>
      ) : (
      <>

      <div className="track-wrap">
        {/* left rail */}
        <div className="track-side">
          <div className="panel" style={{ margin: 10, marginBottom: 0 }}>
            <div className="hd">Robots <span className="tail mono muted">{trackingLoading ? "..." : dets.length}</span></div>
            <table className="tbl">
              <tbody>
                {dets.map(r => {
                  const on = selectedTeams.has(r.team);
                  const cur = r.path[r.path.length - 1];
                  const conf = Number.isFinite(cur?.conf) ? cur.conf : 0;
                  return (
                    <tr key={r.team} onClick={() => {
                      const n = new Set(selectedTeams);
                      n.has(r.team) ? n.delete(r.team) : n.add(r.team);
                      setSelectedTeams(n);
                    }} className={on?"":""} style={{opacity: on ? 1 : 0.4}}>
                      <td style={{ width: 20 }}>
                        <span style={{
                          display: "inline-block", width: 6, height: 18, borderRadius: 1.5,
                          background: r.alliance==="red"?"var(--red)":"var(--blue)",
                        }}/>
                      </td>
                      <td><span className="mono" style={{ fontWeight: 600 }}>{r.team}</span></td>
                      <td className="muted">{r.alliance.charAt(0).toUpperCase()}{r.station}</td>
                      <td className="mono">{conf.toFixed(2)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="panel" style={{ margin: 10 }}>
            <div className="hd">Display</div>
            <div style={{ padding: 10, display: "flex", flexDirection: "column", gap: 10 }}>
              <div className="row" style={{ justifyContent: "space-between" }} onClick={()=>setShowTrails(s=>!s)}>
                <span style={{ fontSize: 12 }}>Robot trails</span><Toggle on={showTrails}/>
              </div>
              <div className="row" style={{ justifyContent: "space-between" }} onClick={()=>setShowLabels(s=>!s)}>
                <span style={{ fontSize: 12 }}>Team labels</span><Toggle on={showLabels}/>
              </div>
              <div className="row" style={{ justifyContent: "space-between" }} onClick={()=>setShowZones(s=>!s)}>
                <span style={{ fontSize: 12 }}>Field zones</span><Toggle on={showZones}/>
              </div>
              <label className="field">
                <div className="row">
                  <span className="l">Trail length</span><span className="grow"/>
                  <span className="mono" style={{ fontSize: 11 }}>{trailSeconds.toFixed(1)}s</span>
                </div>
                <input type="range" min="1" max="20" step="0.5" value={trailSeconds} onChange={e=>setTrailSeconds(+e.target.value)}/>
              </label>
            </div>
          </div>
        </div>

        {/* main stage */}
        <div className="track-main">
          <div className="track-stage topdown-stage">
            <FieldSchematic showLabels={showZones}>
              {dets.filter(r=>selectedTeams.has(r.team)).map(r => {
                const cur = r.path[r.path.length - 1];
                const trail = showTrails ? r.path.filter(p => (cur.video_ts ?? t) - (p.video_ts ?? 0) <= trailSeconds) : [];
                return (
                  <RobotPip key={r.team}
                    x={cur.x} y={cur.y} team={r.team} alliance={r.alliance}
                    size={140} showLabel={showLabels} trail={trail}/>
                );
              })}
            </FieldSchematic>
          </div>

          {/* Transport */}
          <div className="track-transport">
          <PhaseTimeline
            t={t} setT={setT} m={m}
            playing={playing} setPlaying={setPlaying}
            step={5}
            duration={availableDuration}
          />
        </div>
        </div>

        {/* right rail */}
        <div className="track-side right">
          <div className="panel" style={{ margin: 10, marginBottom: 0 }}>
            <div className="hd">Stats at t={fmtTime(t)}</div>
            <table className="tbl">
              <tbody>
                <tr><td>Phase</td><td><PhaseBadge phase={rebuiltPhaseAt(t, m).id}/></td></tr>
                <tr><td>Robots in frame</td><td className="mono">{dets.length}</td></tr>
                <tr><td>Mean conf.</td><td className="mono">—</td></tr>
                <tr><td>Red avg X</td><td className="mono">—</td></tr>
                <tr><td>Blue avg X</td><td className="mono">—</td></tr>
              </tbody>
            </table>
          </div>

          <div className="panel" style={{ margin: 10, marginBottom: 0 }}>
            <div className="hd">Distances</div>
            <table className="tbl">
              <thead><tr><th>Robots</th><th>Gap</th></tr></thead>
              <tbody>
                {dets.length >= 2 && (() => {
                  const rows = [];
                  for (let i = 0; i < dets.length; i++) {
                    for (let j = i+1; j < dets.length; j++) {
                      if (rows.length >= 6) break;
                      if (dets[i].alliance === dets[j].alliance) continue;
                      const a = dets[i].path[dets[i].path.length - 1];
                      const b = dets[j].path[dets[j].path.length - 1];
                      if (!a || !b) continue;
                      const d = Math.hypot(a.x - b.x, a.y - b.y);
                      rows.push(
                        <tr key={`${dets[i].team}-${dets[j].team}`}>
                          <td><span className="mono">{dets[i].team}</span> <span className="muted">×</span> <span className="mono">{dets[j].team}</span></td>
                          <td className="mono">{(d * 54).toFixed(1)} ft</td>
                        </tr>
                      );
                    }
                  }
                  return rows;
                })()}
              </tbody>
            </table>
          </div>

        </div>
      </div>
      </>)}
    </>
  );
}

window.TrackingView = TrackingView;


// ===== view-strategy.jsx =====
// Match auto planner. V1 is intentionally frontend-only: selections reset on reload.

const STRATEGY_AUTO_DURATION = 20;
const STRATEGY_MERGE_AVG_THRESHOLD = 0.04;
const STRATEGY_MERGE_MAX_THRESHOLD = 0.10;
const STRATEGY_COLLISION_THRESHOLD = 0.055;
const STRATEGY_SAMPLE_TIMES = Array.from({ length: 21 }, (_, i) => i);
const STRATEGY_TRANSFORMS = [
  { id: "original", label: "Original", short: "O" },
  { id: "mirror-x", label: "Horizontal", short: "H" },
  { id: "mirror-y", label: "Vertical", short: "V" },
  { id: "mirror-both", label: "Both", short: "B" },
];

function normalizeStrategyCoord(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return null;
  return Math.max(0, Math.min(1, n));
}

function transformStrategyPoint(point, transform = "original") {
  const x = normalizeStrategyCoord(point?.x);
  const y = normalizeStrategyCoord(point?.y);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  return {
    ...point,
    x: transform === "mirror-y" || transform === "mirror-both" ? 1 - x : x,
    y: transform === "mirror-x" || transform === "mirror-both" ? 1 - y : y,
  };
}

function interpolateStrategyPath(path, t, transform = "original") {
  if (!path?.length) return null;
  const sorted = path;
  const clamped = Math.max(0, Math.min(STRATEGY_AUTO_DURATION, t));
  if (clamped <= sorted[0].t) return transformStrategyPoint(sorted[0], transform);
  const last = sorted[sorted.length - 1];
  if (clamped >= last.t) return transformStrategyPoint(last, transform);
  let lo = 0;
  let hi = sorted.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (sorted[mid].t <= clamped) lo = mid; else hi = mid - 1;
  }
  const a = sorted[lo];
  const b = sorted[Math.min(sorted.length - 1, lo + 1)] || a;
  const span = Math.max(1e-6, b.t - a.t);
  const alpha = Math.min(1, Math.max(0, (clamped - a.t) / span));
  return transformStrategyPoint({
    t: clamped,
    x: lerp(a.x, b.x, alpha),
    y: lerp(a.y, b.y, alpha),
    confidence: lerp(a.confidence ?? 0, b.confidence ?? a.confidence ?? 0, alpha),
  }, transform);
}

function transformedStrategyPath(path, transform = "original") {
  return (path || []).map(point => transformStrategyPoint(point, transform)).filter(Boolean);
}

function compareStrategyPaths(aPath, bPath, transform = "original") {
  let total = 0;
  let max = 0;
  let count = 0;
  for (const t of STRATEGY_SAMPLE_TIMES) {
    const a = interpolateStrategyPath(aPath, t, "original");
    const b = interpolateStrategyPath(bPath, t, transform);
    if (!a || !b) continue;
    const dist = Math.hypot(a.x - b.x, a.y - b.y);
    total += dist;
    max = Math.max(max, dist);
    count += 1;
  }
  return { avg: count ? total / count : Infinity, max: count ? max : Infinity };
}

function bestStrategyPathMatch(aPath, bPath) {
  return STRATEGY_TRANSFORMS.reduce((best, transform) => {
    const score = compareStrategyPaths(aPath, bPath, transform.id);
    return score.avg < best.avg ? { ...score, transform: transform.id } : best;
  }, { avg: Infinity, max: Infinity, transform: "original" });
}

function mergeStrategyAutoCandidates(rawCandidates) {
  const groups = [];
  for (const candidate of rawCandidates.filter(c => c.path?.length >= 2)) {
    let target = null;
    let match = null;
    for (const group of groups) {
      const result = bestStrategyPathMatch(group.path, candidate.path);
      if (result.avg <= STRATEGY_MERGE_AVG_THRESHOLD && result.max <= STRATEGY_MERGE_MAX_THRESHOLD) {
        target = group;
        match = result;
        break;
      }
    }
    if (!target) {
      groups.push({
        ...candidate,
        id: `auto_${candidate.team}_${groups.length + 1}`,
        sources: [{ ...candidate, mergeTransform: "original" }],
        mergeTransforms: new Set(["original"]),
      });
    } else {
      target.sources.push({ ...candidate, mergeTransform: match.transform });
      target.mergeTransforms.add(match.transform);
      if ((candidate.confidenceAvg || 0) > (target.confidenceAvg || 0)) {
        target.path = candidate.path;
        target.sourceLabel = candidate.sourceLabel;
        target.confidenceAvg = candidate.confidenceAvg;
      }
    }
  }
  return groups.map(group => {
    const mirrored = [...group.mergeTransforms].some(id => id !== "original");
    const runs = group.sources.length;
    return {
      ...group,
      mergeTransforms: [...group.mergeTransforms],
      label: runs > 1
        ? `${runs} runs${mirrored ? " · mirrored variants" : ""}`
        : group.sourceLabel,
      detail: runs > 1
        ? group.sources.map(s => s.sourceLabel).join(" · ")
        : `${group.samples} samples · avg ${(group.confidenceAvg || 0).toFixed(2)}`,
    };
  });
}

function buildStrategyAutoCandidatesForTeam(teamNum, loadedJobs) {
  const teamKey = `frc${teamNum}`;
  const raw = [];
  for (const loaded of loadedJobs) {
    const job = loaded.job;
    const tracks = loaded.tracks || [];
    const frames = loaded.frames || [];
    if (!frames.length) continue;
    if (!tracks.some(track => track.team_key === teamKey && !track.ignored)) continue;

    const trackAssignments = new Map();
    for (const track of tracks) {
      if (!track?.track_id || track.ignored) continue;
      const shortId = String(track.track_id).replace(`${job.id}_`, "");
      const team = TEAMS.find(t => t.key === track.team_key);
      trackAssignments.set(shortId, {
        ...track,
        shortId,
        teamNumber: team?.num || (track.team_key ? String(track.team_key).replace(/^frc/, "") : null),
      });
    }

    const robot = buildTopDownRobotsFromFrames(
      frames,
      STRATEGY_AUTO_DURATION,
      STRATEGY_AUTO_DURATION,
      0,
      trackAssignments
    ).find(item => String(item.team) === String(teamNum));

    if (robot?.path?.length >= 2) {
      const points = robot.path
        .filter(point => Number.isFinite(point.video_ts) && point.video_ts <= STRATEGY_AUTO_DURATION)
        .map(point => ({
          t: Number(point.video_ts),
          x: normalizeStrategyCoord(point.x),
          y: normalizeStrategyCoord(point.y),
          confidence: Number(point.conf || 0),
          jobId: job.id,
          matchId: job.match,
        }))
        .filter(point => Number.isFinite(point.t) && Number.isFinite(point.x) && Number.isFinite(point.y));
      if (points.length < 2) continue;
      const match = getMatch(job.match);
      const confidenceAvg = points.reduce((sum, point) => sum + (point.confidence || 0), 0) / points.length;
      raw.push({
        id: `${job.id}_${teamNum}`,
        team: teamNum,
        jobId: job.id,
        matchId: job.match,
        sourceLabel: `${match?.label || job.match || "Job"} · ${job.id}`,
        samples: points.length,
        confidenceAvg,
        path: points,
      });
    }
  }
  return mergeStrategyAutoCandidates(raw);
}

function StrategyAutoPath({ candidate, transform, alliance, active = true }) {
  const points = transformedStrategyPath(candidate?.path || [], transform);
  if (!points.length) return null;
  const coords = points.map(point => {
    const c = fcoord(point.x, point.y);
    return `${c.cx},${c.cy}`;
  }).join(" ");
  const color = alliance === "red" ? "var(--red)" : alliance === "blue" ? "var(--blue)" : "var(--accent)";
  return (
    <g opacity={active ? 0.78 : 0.22}>
      <polyline
        points={coords}
        fill="none"
        stroke={color}
        strokeWidth="24"
        strokeOpacity="0.18"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <polyline
        points={coords}
        fill="none"
        stroke={color}
        strokeWidth="8"
        strokeOpacity="0.82"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </g>
  );
}

function StrategyTeamCard({ entry, team, candidates, selection, loading, onSelect, onTransform, onVisible, onClear, selected }) {
  const teamInfo = getTeam(team.num);
  const selectedCandidate = candidates.find(c => c.id === selection?.candidateId);
  return (
    <div className={`strategy-team-card ${selected ? "selected" : ""}`}>
      <div className="strategy-team-head">
        <span className={`strategy-alliance-mark ${team.alliance}`}/>
        <div className="truncate">
          <div className="row" style={{ gap: 6 }}>
            <span className="mono strong">{team.num}</span>
            <span className="muted truncate">{teamInfo?.name || "Team"}</span>
          </div>
          <div className="muted mono" style={{ fontSize: 10.5 }}>{team.alliance.toUpperCase()} {team.station}</div>
        </div>
        <button className="btn sm ghost" title={selection?.visible === false ? "Show auto" : "Hide auto"} onClick={() => onVisible(entry.id)}>
          <Icon name={selection?.visible === false ? "eyeoff" : "eye"} size={11}/>
        </button>
      </div>
      <label className="field">
        <span className="l">Auto</span>
        <select
          className="input"
          value={selection?.candidateId || ""}
          disabled={loading || candidates.length === 0}
          onChange={e => onSelect(entry.id, e.target.value)}
        >
          <option value="">{loading ? "Loading autos..." : candidates.length ? "Choose auto" : "No assigned autos"}</option>
          {candidates.map(candidate => (
            <option key={candidate.id} value={candidate.id}>{candidate.label}</option>
          ))}
        </select>
      </label>
      <Segmented
        value={selection?.transform || "original"}
        onChange={value => onTransform(entry.id, value)}
        items={STRATEGY_TRANSFORMS.map(t => ({ id: t.id, label: t.short }))}
      />
      {(selectedCandidate?.detail || selection?.candidateId) && (
        <div className="strategy-card-foot">
          <span className="muted truncate">{selectedCandidate?.detail || "Auto path selected"}</span>
          {selection?.candidateId && (
            <button className="btn sm ghost" onClick={() => onClear(entry.id)}><Icon name="x" size={10}/> Clear</button>
          )}
        </div>
      )}
    </div>
  );
}

function buildStrategyTeams(match) {
  if (!match) return [];
  return [
    ...match.red.map((num, index) => ({ id: `red-${index + 1}`, num, alliance: "red", station: index + 1 })),
    ...match.blue.map((num, index) => ({ id: `blue-${index + 1}`, num, alliance: "blue", station: index + 1 })),
  ];
}

function computeStrategyPositions(teams, candidatesByTeam, selections, t) {
  return teams.map(team => {
    const selection = selections[team.id];
    if (!selection?.candidateId || selection.visible === false) return null;
    const candidate = (candidatesByTeam[team.num] || []).find(item => item.id === selection.candidateId);
    const point = interpolateStrategyPath(candidate?.path || [], t, selection.transform || "original");
    if (!candidate || !point) return null;
    return { team, candidate, selection, point };
  }).filter(Boolean);
}

function computeStrategyCollisionReport(teams, candidatesByTeam, selections, t) {
  const current = computeStrategyPositions(teams, candidatesByTeam, selections, t);
  const currentPairs = [];
  for (let i = 0; i < current.length; i += 1) {
    for (let j = i + 1; j < current.length; j += 1) {
      const a = current[i];
      const b = current[j];
      const distance = Math.hypot(a.point.x - b.point.x, a.point.y - b.point.y);
      if (distance <= STRATEGY_COLLISION_THRESHOLD) {
        currentPairs.push({ a, b, distance, t });
      }
    }
  }

  let closest = null;
  for (let sample = 0; sample <= STRATEGY_AUTO_DURATION * 2; sample += 1) {
    const sampleT = sample / 2;
    const positions = computeStrategyPositions(teams, candidatesByTeam, selections, sampleT);
    for (let i = 0; i < positions.length; i += 1) {
      for (let j = i + 1; j < positions.length; j += 1) {
        const a = positions[i];
        const b = positions[j];
        const distance = Math.hypot(a.point.x - b.point.x, a.point.y - b.point.y);
        if (!closest || distance < closest.distance) closest = { a, b, distance, t: sampleT };
      }
    }
  }
  return { currentPairs, closest };
}

function StrategyView({ id, navigate, dataVersion = 0 }) {
  const initialMatch = getMatch(id) || MATCHES.find(isQualificationMatch) || MATCHES[0];
  const [matchId, setMatchId] = React.useState(initialMatch?.id || "");
  const [eventId, setEventId] = React.useState(initialMatch?.event_id || EVENTS[0]?.id || "");
  const [eventQuery, setEventQuery] = React.useState("");
  const [matchQuery, setMatchQuery] = React.useState("");
  const [loadedJobs, setLoadedJobs] = React.useState([]);
  const [loadState, setLoadState] = React.useState("idle");
  const [selections, setSelections] = React.useState({});
  const [t, setT] = React.useState(0);
  const [playing, setPlaying] = React.useState(false);
  const [eventSearchOpen, setEventSearchOpen] = React.useState(false);
  const [matchSearchOpen, setMatchSearchOpen] = React.useState(false);
  const lastSyncedEventId = React.useRef("");
  const lastSyncedMatchId = React.useRef("");
  const completedJobSignature = React.useMemo(() => (
    JOBS
      .filter(job => job.status === "complete")
      .map(job => `${job.id}:${job.match || ""}:${job.calibration_id || job.calibration || ""}`)
      .sort()
      .join("|")
  ), [dataVersion]);

  React.useEffect(() => {
    const routedMatch = getMatch(id);
    if (id && id !== matchId && routedMatch) {
      setMatchId(id);
      setEventId(routedMatch.event_id);
    }
  }, [id, matchId]);

  const match = getMatch(matchId) || MATCHES[0];
  const event = getEvent(eventId) || getEvent(match?.event_id);
  const eventMatches = React.useMemo(() => (
    MATCHES
      .filter(item => item.event_id === event?.id)
      .sort((a, b) => (
        (isQualificationMatch(a) ? 0 : a.level === "sf" ? 1 : a.level === "f" ? 2 : 3)
        - (isQualificationMatch(b) ? 0 : b.level === "sf" ? 1 : b.level === "f" ? 2 : 3)
        || Number(a.set_number || 0) - Number(b.set_number || 0)
        || Number(a.number || a.match_number || 0) - Number(b.number || b.match_number || 0)
      ))
  ), [event?.id, dataVersion]);
  const teams = React.useMemo(() => buildStrategyTeams(match), [match]);
  const eventSearchLabel = React.useCallback((item) => `${item.code || item.id} · ${item.name || item.id}`, []);
  const matchSearchLabel = React.useCallback((item) => `${item.label} · ${(item.red || []).join(",")} vs ${(item.blue || []).join(",")}`, []);
  const eventOptions = React.useMemo(() => {
    const query = normalizeSearchToken(eventQuery);
    if (!query || eventSearchLabel(event) === eventQuery) return EVENTS.slice(0, 8);
    return EVENTS
      .filter(item => (
        eventSearchTokens(item).some(token => token.includes(query))
        || eventSearchLabel(item).toLowerCase().includes(eventQuery.trim().toLowerCase())
      ))
      .slice(0, 8);
  }, [event, eventQuery, eventSearchLabel]);
  const matchOptions = React.useMemo(() => {
    const query = normalizeSearchToken(matchQuery);
    if (!query || matchSearchLabel(match) === matchQuery) return eventMatches.slice(0, 12);
    return eventMatches
      .filter(item => (
        matchSearchTokens(item).some(token => token.includes(query))
        || matchSearchLabel(item).toLowerCase().includes(matchQuery.trim().toLowerCase())
      ))
      .slice(0, 12);
  }, [eventMatches, match, matchQuery, matchSearchLabel]);

  React.useEffect(() => {
    if (!event || lastSyncedEventId.current === event.id) return;
    lastSyncedEventId.current = event.id;
    setEventQuery(eventSearchLabel(event));
  }, [event?.id, event, eventSearchLabel]);

  React.useEffect(() => {
    if (!match || lastSyncedMatchId.current === match.id) return;
    lastSyncedMatchId.current = match.id;
    setMatchQuery(matchSearchLabel(match));
  }, [match?.id, match, matchSearchLabel]);

  React.useEffect(() => {
    setSelections({});
    setT(0);
    setPlaying(false);
  }, [match?.id]);

  React.useEffect(() => {
    let cancelled = false;
    const jobs = JOBS.filter(job => job.status === "complete");
    if (!jobs.length) {
      setLoadedJobs(prev => prev.length ? prev : []);
      setLoadState("ready");
      return undefined;
    }
    setLoadState(prev => prev === "ready" ? "refreshing" : "loading");
    Promise.all(jobs.map(job => Promise.all([
      fetch(`/api/jobs/${encodeURIComponent(job.id)}/tracks`).then(r => r.ok ? r.json() : { tracks: [] }).catch(() => ({ tracks: [] })),
      fetch(`/api/jobs/${encodeURIComponent(job.id)}/detections`).then(r => r.ok ? r.json() : null).catch(() => null),
      (job.calibration_id && job.calibration_id !== "none"
        ? fetch(`/api/calibrations/${encodeURIComponent(job.calibration_id)}`).then(r => r.ok ? r.json() : null).catch(() => null)
        : Promise.resolve(null)),
    ]).then(([tracksData, detections, calibration]) => {
      const normalizedCalibration = calibration ? normalizeBackendCalibration(calibration) : null;
      const frames = detections?.frames?.length
        ? (() => {
          const vw = detections.video_width || 1280;
          const vh = detections.video_height || 720;
          const projectedFrames = rebuildProjectedFieldFrames(detections.frames, normalizedCalibration, vw, vh);
          return buildMotionTrackedFrames(projectedFrames, vw, vh, [], normalizedCalibration?.section_of_interest || null);
        })()
        : [];
      return { job, tracks: tracksData.tracks || [], detections, calibration: normalizedCalibration, frames };
    })))
      .then(results => {
        if (cancelled) return;
        setLoadedJobs(results.filter(item => item.frames?.length));
        setLoadState("ready");
      })
      .catch(() => {
        if (!cancelled) {
          setLoadedJobs(prev => prev);
          setLoadState("error");
        }
      });
    return () => { cancelled = true; };
  }, [completedJobSignature]);

  React.useEffect(() => {
    if (!playing) return undefined;
    const iv = window.setInterval(() => setT(value => value >= STRATEGY_AUTO_DURATION ? 0 : Math.min(STRATEGY_AUTO_DURATION, value + 0.1)), 100);
    return () => window.clearInterval(iv);
  }, [playing]);

  const candidatesByTeam = React.useMemo(() => {
    const next = {};
    for (const team of teams) next[team.num] = buildStrategyAutoCandidatesForTeam(team.num, loadedJobs);
    return next;
  }, [teams, loadedJobs]);

  const positions = React.useMemo(() => computeStrategyPositions(teams, candidatesByTeam, selections, t), [teams, candidatesByTeam, selections, t]);
  const collisionReport = React.useMemo(() => computeStrategyCollisionReport(teams, candidatesByTeam, selections, t), [teams, candidatesByTeam, selections, t]);
  const selectedCount = positions.length;

  const updateMatch = (value) => {
    setMatchId(value);
    navigate({ view: "strategy", id: value });
  };
  const updateEvent = (value) => {
    setEventId(value);
    const nextMatch = MATCHES.find(item => item.event_id === value && isQualificationMatch(item)) || MATCHES.find(item => item.event_id === value);
    if (nextMatch) updateMatch(nextMatch.id);
  };
  const commitEventSearch = (picked = eventOptions[0]) => {
    if (picked && picked.id !== eventId) updateEvent(picked.id);
    else if (event) setEventQuery(eventSearchLabel(event));
    setEventSearchOpen(false);
  };
  const commitMatchSearch = (picked = matchOptions[0]) => {
    if (picked && picked.id !== matchId) updateMatch(picked.id);
    else if (match) setMatchQuery(matchSearchLabel(match));
    setMatchSearchOpen(false);
  };
  const selectAuto = (teamId, candidateId) => setSelections(prev => ({
    ...prev,
    [teamId]: { ...(prev[teamId] || { transform: "original", visible: true }), candidateId },
  }));
  const setTransform = (teamId, transform) => setSelections(prev => ({
    ...prev,
    [teamId]: { ...(prev[teamId] || { candidateId: "", visible: true }), transform },
  }));
  const toggleVisible = (teamId) => setSelections(prev => ({
    ...prev,
    [teamId]: { ...(prev[teamId] || { candidateId: "", transform: "original" }), visible: prev[teamId]?.visible === false },
  }));
  const clearTeam = (teamId) => setSelections(prev => ({ ...prev, [teamId]: { candidateId: "", transform: "original", visible: true } }));

  if (!match) return <Empty title="No matches loaded" sub="Sync an event before opening strategy planning."/>;

  return (
    <>
      <div className="view-head">
        <div>
          <CrumbBar crumbs={[
            { label: "Matches", onClick: ()=>navigate({ view: "matches" }) },
            { label: match.label, onClick: ()=>navigate({ view: "match", id: match.id }) },
            { label: "Strategy" },
          ]}/>
          <h1 style={{ marginTop: 4 }}>Strategy · {match.label}</h1>
          <div className="lede">{event?.code || match.event_id} · choose autos, mirror paths, scrub the first 20 seconds</div>
        </div>
        <div className="tail">
          <div className="strategy-search-select">
            <Icon name="events" size={12}/>
            <input
              className="input"
              value={eventQuery}
              onFocus={() => setEventSearchOpen(true)}
              onChange={e => {
                setEventQuery(e.target.value);
                setEventSearchOpen(true);
              }}
              onKeyDown={e => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  commitEventSearch();
                } else if (e.key === "Escape") {
                  setEventSearchOpen(false);
                  if (event) setEventQuery(eventSearchLabel(event));
                }
              }}
              onBlur={() => {
                setEventSearchOpen(false);
                if (event) setEventQuery(eventSearchLabel(event));
              }}
              placeholder="Event code or name"
              aria-label="Search events"
            />
            {eventSearchOpen && (
              <div className="strategy-search-menu">
                {eventOptions.length ? eventOptions.map(item => (
                  <button
                    key={item.id}
                    type="button"
                    onMouseDown={e => e.preventDefault()}
                    onClick={() => commitEventSearch(item)}
                  >
                    <span>{eventSearchLabel(item)}</span>
                    <span className="mono muted">{item.id}</span>
                  </button>
                )) : <div className="strategy-search-empty">No events</div>}
              </div>
            )}
          </div>
          <div className="strategy-search-select match">
            <Icon name="match" size={12}/>
            <input
              className="input"
              value={matchQuery}
              onFocus={() => setMatchSearchOpen(true)}
              onChange={e => {
                setMatchQuery(e.target.value);
                setMatchSearchOpen(true);
              }}
              onKeyDown={e => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  commitMatchSearch();
                } else if (e.key === "Escape") {
                  setMatchSearchOpen(false);
                  if (match) setMatchQuery(matchSearchLabel(match));
                }
              }}
              onBlur={() => {
                setMatchSearchOpen(false);
                if (match) setMatchQuery(matchSearchLabel(match));
              }}
              placeholder="q1, sf, f"
              aria-label="Search matches"
            />
            {matchSearchOpen && (
              <div className="strategy-search-menu">
                {matchOptions.length ? matchOptions.map(item => (
                  <button
                    key={item.id}
                    type="button"
                    onMouseDown={e => e.preventDefault()}
                    onClick={() => commitMatchSearch(item)}
                  >
                    <span>{matchSearchLabel(item)}</span>
                    <span className="mono muted">{item.key || item.id}</span>
                  </button>
                )) : <div className="strategy-search-empty">No matches</div>}
              </div>
            )}
          </div>
          {!eventMatches.length && (
            <select className="input" value={match.id} onChange={e => updateMatch(e.target.value)} style={{ width: 180 }}>
              {matchesOf(event?.id).map(item => (
                <option key={item.id} value={item.id}>{item.label}</option>
              ))}
            </select>
          )}
          <button className="btn" onClick={() => { setSelections({}); setT(0); }}>
            <Icon name="reload" size={12}/> Reset
          </button>
        </div>
      </div>

      <div className="strategy-wrap">
        <div className="strategy-side">
          <div className="strategy-side-title">
            <span>Teams</span>
            <span className="mono muted">{selectedCount}/6 selected</span>
          </div>
          {["red", "blue"].map(alliance => (
            <div key={alliance} className="strategy-alliance-group">
              <div className={`strategy-group-label ${alliance}`}>{alliance} alliance</div>
              {teams.filter(team => team.alliance === alliance).map(team => (
                <StrategyTeamCard
                  key={team.id}
                  entry={team}
                  team={team}
                  candidates={candidatesByTeam[team.num] || []}
                  selection={selections[team.id] || { candidateId: "", transform: "original", visible: true }}
                  loading={loadState === "loading"}
                  selected={positions.some(item => item.team.id === team.id)}
                  onSelect={selectAuto}
                  onTransform={setTransform}
                  onVisible={toggleVisible}
                  onClear={clearTeam}
                />
              ))}
            </div>
          ))}
        </div>

        <div className="strategy-main">
          <div className="strategy-field-stage">
            <FieldSchematic>
              {teams.map(team => {
                const selection = selections[team.id];
                const candidate = (candidatesByTeam[team.num] || []).find(item => item.id === selection?.candidateId);
                if (!candidate) return null;
                return (
                  <StrategyAutoPath
                    key={`${team.id}-path`}
                    candidate={candidate}
                    transform={selection?.transform || "original"}
                    alliance={team.alliance}
                    active={selection?.visible !== false}
                  />
                );
              })}
              {positions.map(item => (
                <RobotPip
                  key={item.team.id}
                  x={item.point.x}
                  y={item.point.y}
                  team={item.team.num}
                  alliance={item.team.alliance}
                  size={132}
                  showLabel={true}
                />
              ))}
              {collisionReport.currentPairs.map((pair, index) => {
                const a = fcoord(pair.a.point.x, pair.a.point.y);
                const b = fcoord(pair.b.point.x, pair.b.point.y);
                return (
                  <g key={index}>
                    <line x1={a.cx} y1={a.cy} x2={b.cx} y2={b.cy} stroke="var(--warn)" strokeWidth="18" strokeOpacity="0.45" strokeLinecap="round"/>
                    <circle cx={(a.cx + b.cx) / 2} cy={(a.cy + b.cy) / 2} r="58" fill="none" stroke="var(--warn)" strokeWidth="12" strokeOpacity="0.8"/>
                  </g>
                );
              })}
            </FieldSchematic>
          </div>
          <div className="strategy-transport">
            <PhaseTimeline
              t={t}
              setT={setT}
              m={match}
              playing={playing}
              setPlaying={setPlaying}
              duration={STRATEGY_AUTO_DURATION}
              step={1}
            />
          </div>
        </div>

        <div className="strategy-side right">
          <div className="panel">
            <div className="hd">
              Strategy state
              <span className="tail"><Pill kind={loadState === "loading" ? "info" : loadState === "error" ? "err" : "gray"}>{loadState}</Pill></span>
            </div>
            <div className="strategy-summary">
              <KV label="Selected autos" value={`${selectedCount}/6`}/>
              <KV label="Time" value={fmtTime(t)}/>
              <KV label="Collision gate" value={`${(STRATEGY_COLLISION_THRESHOLD * 54).toFixed(1)} ft`}/>
              <KV label="Candidate jobs" value={loadedJobs.length}/>
            </div>
          </div>

          <div className="panel">
            <div className="hd">Collision check</div>
            <table className="tbl">
              <tbody>
                {collisionReport.currentPairs.length ? collisionReport.currentPairs.map((pair, index) => (
                  <tr key={index}>
                    <td><span className="mono">{pair.a.team.num}</span> <span className="muted">x</span> <span className="mono">{pair.b.team.num}</span></td>
                    <td className="mono" style={{ color: "var(--warn)" }}>{(pair.distance * 54).toFixed(1)} ft</td>
                  </tr>
                )) : (
                  <tr><td className="muted">No current conflicts at {fmtTime(t)}</td><td/></tr>
                )}
                {collisionReport.closest && (
                  <tr>
                    <td className="muted">Closest overall</td>
                    <td className="mono">{collisionReport.closest.a.team.num}/{collisionReport.closest.b.team.num} · {(collisionReport.closest.distance * 54).toFixed(1)} ft @ {fmtTime(collisionReport.closest.t)}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="panel" style={{ minHeight: 0 }}>
            <div className="hd">Selected autos</div>
            <table className="tbl">
              <tbody>
                {teams.map(team => {
                  const selection = selections[team.id];
                  const candidate = (candidatesByTeam[team.num] || []).find(item => item.id === selection?.candidateId);
                  return (
                    <tr key={team.id} style={{ opacity: candidate ? 1 : 0.48 }}>
                      <td><TeamChip num={team.num} alliance={team.alliance}/></td>
                      <td className="truncate">{candidate?.label || "Unselected"}</td>
                      <td className="mono muted">{STRATEGY_TRANSFORMS.find(item => item.id === (selection?.transform || "original"))?.short}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </>
  );
}

window.StrategyView = StrategyView;


// ===== view-heatmap.jsx =====
// src/view-heatmap.jsx — Heatmap viewer with 4 modes

function HeatmapView({ navigate, route }) {
  const [mode, setMode] = React.useState(route.mode || (route.job ? "job" : route.team ? "team-event" : route.match ? "team-match" : "team-event"));
  const [team, setTeam] = React.useState(route.team || 254);
  const [team2, setTeam2] = React.useState(route.team2 || 1678);
  const [matchId, setMatchId] = React.useState(route.match || MATCHES.filter(m=>m.tracked)[0]?.id);
  const [phaseFilter, setPhaseFilter] = React.useState(route.phase || "all"); // all | auto | teleop | endgame
  const [jobTracks, setJobTracks] = React.useState([]);
  const [jobDetections, setJobDetections] = React.useState(null);
  const [jobCalibration, setJobCalibration] = React.useState(null);
  const [jobSubject, setJobSubject] = React.useState("");
  const [jobState, setJobState] = React.useState("idle");
  const routeJob = route.job ? JOBS.find(j => j.id === route.job) : null;
  const routeCalibrationId = routeJob?.calibration_id || routeJob?.calibration;
  React.useEffect(() => {
    setMode(route.mode || (route.job ? "job" : route.team ? "team-event" : route.match ? "team-match" : "team-event"));
    if (route.team) setTeam(route.team);
    if (route.team2) setTeam2(route.team2);
    if (route.match) setMatchId(route.match);
    setPhaseFilter(route.phase || "all");
    if (route.subject) setJobSubject(route.subject);
  }, [route.mode, route.job, route.team, route.team2, route.match, route.phase, route.subject]);
  const updateHeatmapRoute = React.useCallback((edits) => {
    const next = {
      view: "heatmap",
      mode,
      team,
      team2,
      match: matchId,
      job: route.job,
      phase: phaseFilter,
      subject: jobSubject,
      ...edits,
    };
    navigate(next, { replace: true });
  }, [mode, team, team2, matchId, route.job, phaseFilter, jobSubject, navigate]);
  const setModeAndRoute = (value) => {
    setMode(value);
    updateHeatmapRoute({ mode: value });
  };
  const setTeamAndRoute = (value) => {
    setTeam(value);
    updateHeatmapRoute({ team: value });
  };
  const setTeam2AndRoute = (value) => {
    setTeam2(value);
    updateHeatmapRoute({ team2: value });
  };
  const setMatchAndRoute = (value) => {
    setMatchId(value);
    updateHeatmapRoute({ match: value });
  };
  const setPhaseAndRoute = (value) => {
    setPhaseFilter(value);
    updateHeatmapRoute({ phase: value === "all" ? undefined : value });
  };
  const setJobSubjectAndRoute = (value) => {
    setJobSubject(value);
    updateHeatmapRoute({ subject: value });
  };

  React.useEffect(() => {
    if (!route.job) return undefined;
    let cancelled = false;
    setJobState("loading");
    setJobDetections(null);
    setJobCalibration(null);
    Promise.all([
      fetch(`/api/jobs/${encodeURIComponent(route.job)}/tracks`).then(r => r.ok ? r.json() : { tracks: [] }).catch(() => ({ tracks: [] })),
      fetch(`/api/jobs/${encodeURIComponent(route.job)}/detections`).then(r => {
        if (!r.ok) throw new Error(`detections ${r.status}`);
        return r.json();
      }),
      routeCalibrationId && routeCalibrationId !== "none"
        ? fetch(`/api/calibrations/${encodeURIComponent(routeCalibrationId)}`).then(r => r.ok ? r.json() : null).catch(() => null)
        : Promise.resolve(null),
    ]).then(([tracksData, detectionsData, calibrationData]) => {
      if (cancelled) return;
      const tracks = tracksData.tracks || [];
      setJobTracks(tracks);
      setJobDetections(detectionsData);
      setJobCalibration(calibrationData ? normalizeBackendCalibration(calibrationData) : null);
      const assigned = tracks.find(t => t.team_key && !t.ignored);
      const firstTrack = tracks.find(t => !t.ignored) || tracks[0];
      setJobSubject(route.subject || assigned?.team_key || (firstTrack?.track_id ? `id:${String(firstTrack.track_id).replace(`${route.job}_`, "")}` : "id:1"));
      setJobState("ready");
    }).catch(() => {
      if (!cancelled) setJobState("error");
    });
    return () => { cancelled = true; };
  }, [route.job, routeCalibrationId, route.subject]);

  // pull points based on mode
  function pathsFor(teamNum, opts = {}) {
    if (opts.singleMatch) {
      const m = getMatch(opts.singleMatch);
      const robot = DETECTIONS[m?.id]?.find(r => r.team === teamNum);
      return robot ? robot.path : [];
    }
    return MATCHES.filter(m => m.tracked && (m.red.includes(teamNum) || m.blue.includes(teamNum)))
      .flatMap(m => DETECTIONS[m.id]?.find(r => r.team === teamNum)?.path || []);
  }

  const filterPhase = (pts) => phaseFilter === "all" ? pts : pts.filter(p => p.phase === phaseFilter);

  const jobHeatmapFrames = React.useMemo(() => {
    if (!jobDetections?.frames?.length) return [];
    if (routeCalibrationId && routeCalibrationId !== "none" && !jobCalibration) return [];
    const vw = jobDetections.video_width || 1280;
    const vh = jobDetections.video_height || 720;
    const sectionOfInterest = jobCalibration?.section_of_interest || null;
    const projectedFrames = rebuildProjectedFieldFrames(jobDetections.frames, jobCalibration, vw, vh);
    return buildMotionTrackedFrames(projectedFrames, vw, vh, [], sectionOfInterest);
  }, [jobDetections, jobCalibration, routeCalibrationId]);

  const jobSubjectStats = React.useMemo(() => {
    if (!route.job || !jobDetections?.frames?.length) return new Map();
    const stats = new Map();
    const ensure = (id) => {
      const key = String(id);
      const current = stats.get(key) || { raw: 0, valid: 0 };
      stats.set(key, current);
      return current;
    };
    for (const frame of jobDetections.frames || []) {
      for (const det of frame.detections || []) {
        const id = det.robot_id || String(det.track_id || "").replace(`${route.job}_`, "");
        if (!id) continue;
        ensure(id).raw += 1;
      }
    }
    for (const frame of jobHeatmapFrames) {
      for (const det of frame.detections || []) {
        const id = det.robot_id || String(det.track_id || "").replace(`${route.job}_`, "");
        if (!id) continue;
        ensure(id).valid += 1;
      }
    }
    return stats;
  }, [jobDetections, jobHeatmapFrames, route.job]);

  const jobSubjects = React.useMemo(() => {
    if (!route.job) return [];
    const labelWithStats = (label, trackIds) => {
      const totals = trackIds.reduce((acc, id) => {
        const stat = jobSubjectStats.get(String(id));
        return {
          raw: acc.raw + (stat?.raw || 0),
          valid: acc.valid + (stat?.valid || 0),
        };
      }, { raw: 0, valid: 0 });
      if (!totals.raw) return label;
      if (!totals.valid) return `${label} · no valid projection`;
      return `${label} · ${totals.valid}/${totals.raw} valid`;
    };
    const activeTracks = jobTracks.filter(t => !t.ignored);
    const assigned = activeTracks
      .filter(t => t.team_key)
      .map(t => {
        const shortId = String(t.track_id).replace(`${route.job}_`, "");
        const teamNum = Number(String(t.team_key).replace(/^frc/, ""));
        const teamInfo = getTeam(teamNum);
        const label = `${teamNum}${teamInfo?.name ? ` — ${teamInfo.name}` : ""}`;
        return { value: t.team_key, label: labelWithStats(label, [shortId]), trackIds: [shortId] };
      });
    if (assigned.length) return assigned;
    return [1, 2, 3, 4, 5, 6].map(id => ({ value: `id:${id}`, label: labelWithStats(`Detection ID ${id}`, [String(id)]), trackIds: [String(id)] }));
  }, [jobTracks, jobSubjectStats, route.job]);

  function pathsForJobSubject(subject) {
    if (!jobHeatmapFrames.length || !route.job) return [];
    const selected = jobSubjects.find(s => s.value === subject) || jobSubjects[0];
    const ids = new Set((selected?.trackIds || []).map(String));
    const points = [];
    for (const frame of jobHeatmapFrames) {
      const phase = rebuiltPhaseAt(frame.video_ts ?? 0, getMatch(routeJob?.match)).id;
      for (const det of frame.detections || []) {
        const id = String(det.robot_id || "").replace(`${route.job}_`, "");
        if (!ids.has(id)) continue;
        points.push({ x: Number(det.field_x), y: Number(det.field_y), phase, conf: det.confidence, t: frame.video_ts ?? 0 });
      }
    }
    return points;
  }

  let panels = [];
  if (mode === "job") {
    const pts = filterPhase(pathsForJobSubject(jobSubject));
    const subject = jobSubjects.find(s => s.value === jobSubject);
    const totals = (subject?.trackIds || []).reduce((acc, id) => {
      const stat = jobSubjectStats.get(String(id));
      return { raw: acc.raw + (stat?.raw || 0), valid: acc.valid + (stat?.valid || 0) };
    }, { raw: 0, valid: 0 });
    panels = [{
      title: subject?.label?.replace(/ · .+$/, "") || "Job heatmap",
      points: pts,
      sub: `${routeJob?.id || route.job} · ${pts.length} samples`,
      team: Number(String(jobSubject).replace(/\D/g, "")),
      rawSamples: totals.raw,
      validSamples: totals.valid,
    }];
  } else if (mode === "team-match") {
    const m = getMatch(matchId);
    const pts = filterPhase(pathsFor(team, { singleMatch: matchId }));
    panels = [{ title: `Team ${team} · ${m?.label}`, points: pts, sub: `${getEvent(m?.event_id)?.code} · ${pts.length} samples`, team }];
  } else if (mode === "team-event") {
    const pts = filterPhase(pathsFor(team));
    const ms = MATCHES.filter(m => m.tracked && (m.red.includes(team)||m.blue.includes(team)));
    panels = [{ title: `Team ${team}`, points: pts, sub: `${ms.length} matches · ${pts.length} samples`, team }];
  } else if (mode === "compare") {
    const a = filterPhase(pathsFor(team));
    const b = filterPhase(pathsFor(team2));
    panels = [
      { title: `Team ${team}`,  points: a, sub: `${a.length} samples`, team: team },
      { title: `Team ${team2}`, points: b, sub: `${b.length} samples`, team: team2 },
    ];
  }

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Heatmap</h1>
          <div className="lede">Where robots spend their time on the field</div>
        </div>
        <div className="tail">
          <button className="btn"><Icon name="download" size={12}/> PNG</button>
          <CopyButton
            className="btn"
            iconSize={12}
            getText={() => window.location.href}
            title="Copy heatmap link"
          />
        </div>
      </div>

      {/* Mode strip */}
      <div className="filterbar">
        <Segmented value={mode} onChange={setModeAndRoute} items={[
          ...(route.job ? [{ id: "job", label: "Job metadata" }] : []),
          { id: "team-event", label: "Single team — full event" },
          { id: "team-match", label: "Single team — one match" },
          { id: "compare",    label: "Compare two teams" },
        ]}/>
        <span style={{ width: 1, height: 16, background: "var(--border)" }}/>
        <span className="muted" style={{ fontSize: 11 }}>PHASE</span>
        <Segmented value={phaseFilter} onChange={setPhaseAndRoute} items={[
          { id: "all",    label: "All" },
          { id: "auto",   label: "Auto" },
          { id: "teleop", label: "Teleop" },
          { id: "endgame", label: "Endgame" },
        ]}/>
        <span className="grow"/>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "240px 1fr", height: "100%", minHeight: 0 }}>
        {/* Left: subject pickers + matches included */}
        <div style={{ borderRight: "1px solid var(--border)", background: "var(--bg-2)", overflow: "auto" }}>
          <div className="panel" style={{ margin: 10, marginBottom: 0 }}>
            <div className="hd">Subject</div>
            <div style={{ padding: 10, display: "flex", flexDirection: "column", gap: 10 }}>
              <label className="field">
                <span className="l">{mode === "compare" ? "Team A" : "Team"}</span>
                <select className="input" value={mode === "job" ? jobSubject : team} onChange={e=>mode === "job" ? setJobSubjectAndRoute(e.target.value) : setTeamAndRoute(+e.target.value)}>
                  {mode === "job" ? jobSubjects.map(s => <option key={s.value} value={s.value}>{s.label}</option>) : TEAMS.map(t => <option key={t.num} value={t.num}>{t.num} — {t.name}</option>)}
                </select>
              </label>
              {mode === "compare" && (
                <label className="field">
                  <span className="l">Team B</span>
                  <select className="input" value={team2} onChange={e=>setTeam2AndRoute(+e.target.value)}>
                    {TEAMS.map(t => <option key={t.num} value={t.num}>{t.num} — {t.name}</option>)}
                  </select>
                </label>
              )}
              {mode === "team-match" && (
                <label className="field">
                  <span className="l">Match</span>
                  <select className="input" value={matchId} onChange={e=>setMatchAndRoute(e.target.value)}>
                    {MATCHES.filter(m=>m.tracked && (m.red.includes(team)||m.blue.includes(team))).map(m =>
                      <option key={m.id} value={m.id}>{getEvent(m.event_id)?.code} · {m.label}</option>
                    )}
                  </select>
                </label>
              )}
            </div>
          </div>

          <div className="panel" style={{ margin: 10, marginBottom: 0 }}>
            <div className="hd">Matches included</div>
            <table className="tbl">
              <tbody>
                {(mode === "job" && routeJob ? [getMatch(routeJob.match)].filter(Boolean) : MATCHES.filter(m => m.tracked && (m.red.includes(team) || m.blue.includes(team))).slice(0, 14)).map(m => {
                  const onRed = m.red.includes(team);
                  return (
                    <tr key={m.id} onClick={()=>navigate({view:"match", id:m.id})}>
                      <td style={{ width: 18 }}>
                        <span style={{ width: 4, height: 14, display: "inline-block", borderRadius: 1.5,
                                       background: onRed ? "var(--red)" : "var(--blue)" }}/>
                      </td>
                      <td><span className="mono">{m.label}</span></td>
                      <td className="muted mono">{getEvent(m.event_id)?.code}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="panel" style={{ margin: 10 }}>
            <div className="hd">Color scale</div>
            <div style={{ padding: 10 }}>
              <div style={{
                height: 12, borderRadius: 4, marginBottom: 4,
                background: "linear-gradient(to right, transparent, oklch(0.82 0.12 95) 25%, oklch(0.78 0.18 70) 58%, oklch(0.72 0.22 35))",
              }}/>
              <div className="row mono" style={{ justifyContent: "space-between", fontSize: 10.5, color: "var(--text-3)" }}>
                <span>0</span><span>median</span><span>peak</span>
              </div>
            </div>
          </div>
        </div>

        {/* Right: heatmap canvas */}
        <div style={{ overflow: "auto", padding: 12 }}>
          {mode === "job" && jobState === "error" && (
            <InferenceRequiredState title="No heatmap data" detail="This job does not have readable detections yet."/>
          )}
          <div style={{ display: "grid", gridTemplateColumns: mode==="compare"?"1fr 1fr":"1fr", gap: 12 }}>
            {panels.map((p, i) => {
              const team = p.team;
              const tt = getTeam(team);
              return (
                <div key={i} className="panel">
                  <div className="hd">
                    <span style={{ fontWeight: 600 }}>{p.title}</span>
                    <span className="muted">— {tt?.name}</span>
                    <span className="tail muted">{p.sub}</span>
                  </div>
                  <div style={{ padding: 10 }}>
                    {mode === "job" && p.rawSamples > 0 && p.validSamples === 0 ? (
                      <InferenceRequiredState
                        title="No valid field projection"
                        detail="This ID has detections, but they project outside the calibrated field area. Recalibrate with this robot visible in the section of interest, or use a calibration from the same camera framing."
                      />
                    ) : (
                      <FieldSchematic showLabels={true}>
                        <HeatmapLayer points={p.points}/>
                      </FieldSchematic>
                    )}
                  </div>
                  <div className="stat-strip" style={{ borderTop: "1px solid var(--border)" }}>
                    <div className="stat"><div className="l">Samples</div><div className="v" style={{fontSize:16}}>{p.points.length.toLocaleString()}</div></div>
                    <div className="stat"><div className="l">Coverage</div><div className="v" style={{fontSize:16}}>{p.points.length ? "computed" : "—"}</div></div>
                    <div className="stat"><div className="l">Top zone</div><div className="v" style={{fontSize:13}}>Mid-field</div></div>
                    <div className="stat"><div className="l">Time on opp. side</div><div className="v" style={{fontSize:16}}>{p.points.length ? "computed" : "—"}</div></div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </>
  );
}

window.HeatmapView = HeatmapView;


// ===== view-calibration.jsx =====
// src/view-calibration.jsx — Calibrations list + editor

function CalibrationsView({ navigate }) {
  const [deletingId, setDeletingId] = React.useState("");

  const deleteCalibration = async (calibration, event) => {
    event?.stopPropagation();
    if (!calibration?.id || deletingId) return;
    if (!window.confirm(`Delete calibration ${calibration.id}?`)) return;
    setDeletingId(calibration.id);
    try {
      const res = await fetch(`/api/calibrations/${encodeURIComponent(calibration.id)}`, { method: "DELETE" });
      if (!res.ok) {
        const detail = await res.text();
        throw new Error(detail || `delete failed (${res.status})`);
      }
      CALIBRATIONS = CALIBRATIONS.filter(c => c.id !== calibration.id);
      window.CALIBRATIONS = CALIBRATIONS;
      toast.success("Calibration deleted", { description: calibration.id });
    } catch (error) {
      toast.error("Could not delete calibration", {
        description: error instanceof Error ? error.message.slice(0, 180) : String(error),
      });
    } finally {
      setDeletingId("");
    }
  };

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Calibrations</h1>
          <div className="lede">Per-venue, per-camera homographies · reused across matches</div>
        </div>
        <div className="tail">
          <button className="btn primary" onClick={()=>navigate({view:"calibration", id: "new"})}>
            <Icon name="plus" size={12}/> New calibration
          </button>
        </div>
      </div>

      <div className="filterbar">
        <Segmented value="all" onChange={()=>{}} items={[
          { id: "all", label: "All", count: CALIBRATIONS.length },
          { id: "verified", label: "Verified", count: CALIBRATIONS.filter(c=>c.verified).length },
          { id: "draft", label: "Draft", count: CALIBRATIONS.filter(c=>c.draft).length },
        ]}/>
        <span className="grow"/>
        <input className="input" placeholder="Search by venue or camera" style={{ width: 240 }}/>
      </div>

      <div className="view-body">
        <table className="tbl">
          <thead><tr>
            <th style={{ width: 180 }}>ID</th>
            <th>Venue</th>
            <th>Camera</th>
            <th style={{ width: 90 }}>Event</th>
            <th style={{ width: 80 }}>Points</th>
            <th style={{ width: 90 }}>RMS</th>
            <th style={{ width: 80 }}>Used by</th>
            <th style={{ width: 140 }}>Created</th>
            <th style={{ width: 110 }}>Status</th>
            <th style={{ width: 40 }}/>
          </tr></thead>
          <tbody>
            {CALIBRATIONS.map(c => (
              <tr key={c.id} onClick={()=>navigate({view:"calibration", id: c.id})}>
                <td><span className="mono">{c.id}</span></td>
                <td>{c.venue}</td>
                <td className="muted">{c.camera}</td>
                <td><span className="mono muted">{getEvent(c.event_id)?.code}</span></td>
                <td className="mono">{c.points || "—"}</td>
                <td>
                  {c.rms != null ? (
                    <span className="mono" style={{
                      color: c.rms < 1 ? "var(--ok)" : c.rms < 2 ? "var(--warn)" : "var(--err)",
                    }}>{c.rms.toFixed(2)} px</span>
                  ) : <span className="dash">—</span>}
                </td>
                <td className="mono">{c.used_by}</td>
                <td className="muted mono">{c.created}</td>
                <td>{c.draft ? <Pill kind="warn">draft</Pill> : c.verified ? <Pill kind="ok">verified</Pill> : <Pill kind="gray">unverified</Pill>}</td>
                <td>
                  <button className="icon-btn" disabled={deletingId === c.id} onClick={(e)=>deleteCalibration(c, e)} title="Delete calibration">
                    <Icon name="trash" size={11}/>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

// ─── Calibration editor ──────────────────────────────────────
function solveLinearSystem(a, b) {
  const n = b.length;
  const m = a.map((row, i) => [...row, b[i]]);
  for (let col = 0; col < n; col += 1) {
    let pivot = col;
    for (let r = col + 1; r < n; r += 1) {
      if (Math.abs(m[r][col]) > Math.abs(m[pivot][col])) pivot = r;
    }
    if (Math.abs(m[pivot][col]) < 1e-12) return null;
    [m[col], m[pivot]] = [m[pivot], m[col]];
    const div = m[col][col];
    for (let c = col; c <= n; c += 1) m[col][c] /= div;
    for (let r = 0; r < n; r += 1) {
      if (r === col) continue;
      const factor = m[r][col];
      for (let c = col; c <= n; c += 1) m[r][c] -= factor * m[col][c];
    }
  }
  return m.map(row => row[n]);
}

function computeHomography(points) {
  if (points.length < 4) return { matrix: null, rms: null, errors: [] };
  const ata = Array.from({ length: 8 }, () => Array(8).fill(0));
  const atb = Array(8).fill(0);
  for (const p of points) {
    const x = p.img.x;
    const y = p.img.y;
    const u = p.field.x;
    const v = p.field.y;
    const rows = [
      { a: [x, y, 1, 0, 0, 0, -u * x, -u * y], b: u },
      { a: [0, 0, 0, x, y, 1, -v * x, -v * y], b: v },
    ];
    for (const row of rows) {
      for (let i = 0; i < 8; i += 1) {
        atb[i] += row.a[i] * row.b;
        for (let j = 0; j < 8; j += 1) ata[i][j] += row.a[i] * row.a[j];
      }
    }
  }
  const h = solveLinearSystem(ata, atb);
  if (!h) return { matrix: null, rms: null, errors: [] };
  const matrix = [[h[0], h[1], h[2]], [h[3], h[4], h[5]], [h[6], h[7], 1]];
  const projected = points.map((p) => projectPoint(matrix, p.img));
  const errors = projected.map((q, i) => Math.hypot(q.x - points[i].field.x, q.y - points[i].field.y));
  const rms = Math.sqrt(errors.reduce((sum, e) => sum + e * e, 0) / errors.length);
  return { matrix, rms, errors, projected };
}

function projectPoint(h, p) {
  const z = h[2][0] * p.x + h[2][1] * p.y + h[2][2];
  return {
    x: (h[0][0] * p.x + h[0][1] * p.y + h[0][2]) / z,
    y: (h[1][0] * p.x + h[1][1] * p.y + h[1][2]) / z,
  };
}

function normalizeBackendCalibration(cal) {
  if (!cal) return null;
  const imagePoints = cal.image_points || cal.raw_image_points || [];
  const fieldPoints = cal.field_points || cal.raw_field_points || [];
  return {
    id: cal.calibration_id || cal.id,
    venue: cal.event_key || cal.venue || "Unassigned event",
    camera: cal.camera_label || cal.camera || "default",
    event_id: cal.event_key || cal.event_id || "",
    points: imagePoints.length,
    raw_image_points: imagePoints,
    raw_field_points: fieldPoints,
    section_of_interest: cal.section_of_interest || cal.sectionOfInterest || null,
    homography: cal.homography,
    rms: cal.rms_error ?? cal.rms ?? null,
    created: cal.created_at || cal.created || "local",
    updated: cal.updated_at || cal.updated || cal.created_at || cal.created || "local",
    snapshot: "backend",
    verified: !!cal.verified,
    used_by: cal.used_by || 0,
    draft: imagePoints.length < 4,
  };
}

function CalibrationEditorView({ id, navigate }) {
  const isNew = id === "new";
  const [loadedCal, setLoadedCal] = React.useState(() => isNew ? null : CALIBRATIONS.find(c => c.id === id) || null);
  const cal = loadedCal;
  const [points, setPoints] = React.useState(() => {
    if (isNew) return [];
    const initial = CALIBRATIONS.find(c => c.id === id);
    return (initial?.raw_image_points || []).map((img, i) => ({
      img: { x: img[0], y: img[1] },
      field: { x: initial.raw_field_points?.[i]?.[0] ?? 0.5, y: initial.raw_field_points?.[i]?.[1] ?? 0.5 },
      label: `Point ${i + 1}`,
    }));
  });
  const [activeIdx, setActiveIdx] = React.useState(0);
  const [mode, setMode] = React.useState("pick"); // pick | preview
  const [cameraLabel, setCameraLabel] = React.useState(cal?.camera || "default");
  const [eventKey, setEventKey] = React.useState(cal?.event_id || EVENTS[0]?.id || "");
  const [eventQuery, setEventQuery] = React.useState("");
  const [eventSearchOpen, setEventSearchOpen] = React.useState(false);
  const [videoSrc, setVideoSrc] = React.useState("");
  const [videoPath, setVideoPath] = React.useState("");
  const [videoTime, setVideoTime] = React.useState(0);
  const [sectionOfInterest, setSectionOfInterest] = React.useState(cal?.section_of_interest || null);
  const [drawingSection, setDrawingSection] = React.useState(false);
  const [pending, setPending] = React.useState({ img: null, field: null });
  const [saving, setSaving] = React.useState(false);
  const [deleting, setDeleting] = React.useState(false);
  const solve = React.useMemo(() => computeHomography(points), [points]);
  const rms = solve.rms;
  const selectedEvent = getEvent(eventKey) || null;
  const formatCalibrationEventSearchLabel = (event) => {
    if (!event?.id) return "Unassigned event";
    return formatEventSearchLabel(event);
  };
  const calibrationEventOptions = React.useMemo(() => {
    const query = normalizeSearchToken(eventQuery);
    const unassigned = { id: "", code: "", name: "Unassigned event" };
    if (!query || eventQuery === formatCalibrationEventSearchLabel(selectedEvent)) return [unassigned, ...EVENTS.slice(0, 8)];
    return [
      ...[unassigned].filter(item => formatCalibrationEventSearchLabel(item).toLowerCase().includes(eventQuery.trim().toLowerCase())),
      ...EVENTS
        .filter(item => (
          eventSearchTokens(item).some(token => token.includes(query))
          || formatCalibrationEventSearchLabel(item).toLowerCase().includes(eventQuery.trim().toLowerCase())
        ))
        .slice(0, 8),
    ];
  }, [eventQuery, selectedEvent]);
  const commitCalibrationEventSearch = (picked) => {
    const next = picked || (eventQuery !== formatCalibrationEventSearchLabel(selectedEvent) ? calibrationEventOptions[0] : selectedEvent);
    setEventKey(next?.id || "");
    setEventSearchOpen(false);
  };

  React.useEffect(() => {
    if (isNew) return;
    let cancelled = false;
    fetch(`/api/calibrations/${encodeURIComponent(id)}`)
      .then(res => res.ok ? res.json() : Promise.reject(res.status))
      .then((data) => {
        if (cancelled) return;
        const nextCal = normalizeBackendCalibration(data);
        setLoadedCal(nextCal);
        setCameraLabel(nextCal.camera || "default");
        setEventKey(nextCal.event_id || "");
        setSectionOfInterest(nextCal.section_of_interest || null);
        setPoints((nextCal.raw_image_points || []).map((img, i) => ({
          img: { x: img[0], y: img[1] },
          field: { x: nextCal.raw_field_points?.[i]?.[0] ?? 0.5, y: nextCal.raw_field_points?.[i]?.[1] ?? 0.5 },
          label: `Point ${i + 1}`,
        })));
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [id, isNew]);

  React.useEffect(() => {
    setEventQuery(formatCalibrationEventSearchLabel(selectedEvent));
  }, [selectedEvent?.id, eventKey]);

  function addOrUpdatePoint(nextPending = pending) {
    if (!nextPending.img || !nextPending.field) return;
    const point = { img: nextPending.img, field: nextPending.field, label: `Point ${points.length + 1}` };
    setPoints(prev => [...prev, point]);
    setActiveIdx(points.length);
    setPending({ img: null, field: null });
  }

  function getPointPairsJson() {
    return JSON.stringify({
      image_points: points.map((p) => [p.img.x, p.img.y]),
      field_points: points.map((p) => [p.field.x, p.field.y]),
    }, null, 2);
  }

  async function handleVideoFile(file) {
    if (!file) return;
    setVideoSrc(URL.createObjectURL(file));
    const form = new FormData();
    form.append("file", file);
    try {
      const res = await fetch("/api/uploads", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || data.message || `upload ${res.status}`);
      setVideoPath(data.path);
      toast.success("Video ready for calibration", { description: data.filename });
    } catch (error) {
      toast.error("Could not upload calibration video", { description: String(error.message || error) });
    }
  }

  async function saveCalibration() {
    if (points.length < 4 || !solve.matrix) {
      toast.error("Need at least four usable point pairs");
      return;
    }
    setSaving(true);
    try {
      const res = await fetch("/api/calibrations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          calibration_id: isNew ? undefined : id,
          event_key: eventKey || null,
          camera_label: cameraLabel || "default",
          image_points: points.map(p => [p.img.x, p.img.y]),
          field_points: points.map(p => [p.field.x, p.field.y]),
          section_of_interest: sectionOfInterest,
          source_video_path: videoPath || null,
          source_video_time: videoTime || 0,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || data.message || `save ${res.status}`);
      toast.success("Calibration saved", { description: `${data.calibration_id} · RMS ${Number(data.rms_error ?? 0).toFixed(4)}` });
      navigate({ view: "calibration", id: data.calibration_id });
    } catch (error) {
      toast.error("Could not save calibration", { description: String(error.message || error) });
    } finally {
      setSaving(false);
    }
  }

  async function deleteCalibration() {
    if (isNew || !id || deleting) {
      navigate({ view: "calibrations" });
      return;
    }
    if (!window.confirm(`Delete calibration ${id}?`)) return;
    setDeleting(true);
    try {
      const res = await fetch(`/api/calibrations/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (!res.ok) {
        const detail = await res.text();
        throw new Error(detail || `delete failed (${res.status})`);
      }
      CALIBRATIONS = CALIBRATIONS.filter(c => c.id !== id);
      window.CALIBRATIONS = CALIBRATIONS;
      toast.success("Calibration deleted", { description: id });
      navigate({ view: "calibrations" });
    } catch (error) {
      toast.error("Could not delete calibration", {
        description: error instanceof Error ? error.message.slice(0, 180) : String(error),
      });
    } finally {
      setDeleting(false);
    }
  }

  return (
    <>
      <div className="view-head">
        <div>
          <CrumbBar crumbs={[
            { label: "Calibrations", onClick: ()=>navigate({view:"calibrations"}) },
            { label: isNew ? "New calibration" : cal?.id },
          ]}/>
          <h1 style={{ marginTop: 4 }}>{isNew ? "New calibration" : cal?.id}</h1>
          <div className="lede">
            {cal ? `${cal.venue} · ${cal.camera}` : "Pair points between a video snapshot and the top-down field"}
          </div>
        </div>
        <div className="tail">
          <Segmented value={mode} onChange={setMode} items={[
            { id: "pick", label: "Pick points" },
            { id: "preview", label: "Residuals" },
          ]}/>
          <button className="btn" onClick={deleteCalibration} disabled={deleting || saving}>
            <Icon name="trash" size={12}/> {isNew ? "Discard" : deleting ? "Deleting..." : "Delete"}
          </button>
          <button className="btn primary" onClick={saveCalibration} disabled={saving || points.length < 4 || !solve.matrix}>
            <Icon name="check" size={12}/> {saving ? "Saving..." : "Save calibration"}
          </button>
        </div>
      </div>

      {/* Toolbar */}
      <div className="filterbar">
        <span className="row" style={{ gap: 6 }}>
          <span className="muted" style={{ fontSize: 11 }}>VIDEO</span>
          <label className="btn sm ghost">
            <Icon name="upload" size={11}/> Choose file
            <input type="file" accept="video/*" hidden onChange={(e)=>handleVideoFile(e.target.files?.[0])}/>
          </label>
        </span>
        <span style={{ width: 1, height: 16, background: "var(--border)" }}/>
        <span className="row" style={{ gap: 6 }}>
          <span className="muted" style={{ fontSize: 11 }}>POINTS</span>
          <span className="mono">{points.length}</span>
          <span className="muted">/ min 4</span>
        </span>
        <span style={{ width: 1, height: 16, background: "var(--border)" }}/>
        <span className="row" style={{ gap: 6 }}>
          <span className="muted" style={{ fontSize: 11 }}>RMS</span>
          <span className="mono" style={{ color: rms == null ? "var(--text-3)" : rms < 0.01 ? "var(--ok)" : rms < 0.03 ? "var(--warn)" : "var(--err)" }}>
            {rms != null ? `${(rms * 100).toFixed(2)}% field` : "—"}
          </span>
        </span>
        <span style={{ width: 1, height: 16, background: "var(--border)" }}/>
        <span className="row" style={{ gap: 6 }}>
          <span className="muted" style={{ fontSize: 11 }}>HOMOGRAPHY</span>
          {solve.matrix ? <Pill kind="ok">valid</Pill> : <Pill kind="warn">needs at least 4 points</Pill>}
        </span>
        <span style={{ width: 1, height: 16, background: "var(--border)" }}/>
        <span className="row" style={{ gap: 6 }}>
          <span className="muted" style={{ fontSize: 11 }}>SECTION</span>
          {sectionOfInterest ? <Pill kind="ok">set</Pill> : <Pill kind="gray">full frame</Pill>}
        </span>
        <span className="grow"/>
        <span className="muted" style={{ fontSize: 11 }}>
          Click one point on the video and the matching point on the field. Shift-click an existing point to delete it.
        </span>
      </div>

      <div className="filterbar" style={{ borderTop: 0 }}>
        <div className="job-search-select calibration-event-search">
          <Icon name="events" size={12}/>
          <input
            className="input"
            value={eventQuery}
            onFocus={() => setEventSearchOpen(true)}
            onChange={e => {
              setEventQuery(e.target.value);
              setEventSearchOpen(true);
            }}
            onKeyDown={e => {
              if (e.key === "Enter") {
                e.preventDefault();
                commitCalibrationEventSearch();
              } else if (e.key === "Escape") {
                setEventSearchOpen(false);
                setEventQuery(formatCalibrationEventSearchLabel(selectedEvent));
              }
            }}
            onBlur={() => {
              setEventSearchOpen(false);
              setEventQuery(formatCalibrationEventSearchLabel(selectedEvent));
            }}
            placeholder="Event code or name"
            aria-label="Search calibration event"
          />
          {eventSearchOpen && (
            <div className="job-search-menu">
              {calibrationEventOptions.length ? calibrationEventOptions.map(item => (
                <button
                  key={item.id || "none"}
                  type="button"
                  onMouseDown={e => e.preventDefault()}
                  onClick={() => commitCalibrationEventSearch(item)}
                >
                  <span>{formatCalibrationEventSearchLabel(item)}</span>
                  <span className="mono muted">{item.id || "none"}</span>
                </button>
              )) : <div className="job-search-empty">No events</div>}
            </div>
          )}
        </div>
        <input className="input" value={cameraLabel} onChange={(e)=>setCameraLabel(e.target.value)} placeholder="Camera label" style={{ width: 240 }}/>
        <span className="grow"/>
        <span className="muted mono">pending: video {pending.img ? "set" : "empty"} · field {pending.field ? "set" : "empty"}</span>
        <button className="btn sm" disabled={!pending.img || !pending.field} onClick={()=>addOrUpdatePoint()}>
          <Icon name="plus" size={11}/> Add pair
        </button>
      </div>

      <div className="view-body">
        <div className="cal-grid">
          {/* Snapshot pane */}
          <div className="cal-pane">
            <div className="hd">
              <Icon name="play" size={12}/>
              <span>Video frame</span>
              <span className="tail row" style={{ gap: 6 }}>
                <span className="muted mono">t = {fmtTime(videoTime)}</span>
                {sectionOfInterest && (
                  <button className="btn sm ghost" onClick={()=>setSectionOfInterest(null)} title="Clear section of interest">
                    <Icon name="trash" size={10}/>
                  </button>
                )}
                <button className={`btn sm ${drawingSection ? "primary" : "ghost"}`} onClick={()=>setDrawingSection(v => !v)}>
                  <Icon name="zone" size={10}/> {drawingSection ? "Cancel" : "Set section"}
                </button>
              </span>
            </div>
            <div className="cal-canvas">
              <SnapshotCanvas
                src={videoSrc}
                points={points}
                pending={pending.img}
                sectionOfInterest={sectionOfInterest}
                drawingSection={drawingSection}
                activeIdx={activeIdx}
                onPick={(img) => {
                  const next = { ...pending, img };
                  setPending(next);
                  addOrUpdatePoint(next);
                }}
                onSetSection={setSectionOfInterest}
                onDrawingSectionChange={setDrawingSection}
                onSelect={setActiveIdx}
                onDelete={(idx)=>setPoints(prev => prev.filter((_, i) => i !== idx))}
                onTime={setVideoTime}
              />
            </div>
          </div>

          {/* Field pane */}
          <div className="cal-pane">
            <div className="hd">
              <Icon name="topdown" size={12}/>
              <span>Top-down reference</span>
              <span className="tail muted mono">2026 field schematic</span>
            </div>
            <div className="cal-canvas" style={{ background: "var(--bg)" }}>
              <FieldPickSurface
                points={points}
                pending={pending.field}
                activeIdx={activeIdx}
                projected={solve.projected || []}
                preview={mode === "preview"}
                onPick={(field) => {
                  const next = { ...pending, field };
                  setPending(next);
                  addOrUpdatePoint(next);
                }}
                onSelect={setActiveIdx}
                onDelete={(idx)=>setPoints(prev => prev.filter((_, i) => i !== idx))}
              />
            </div>
          </div>
        </div>

        {/* Bottom: points table */}
        <div style={{ padding: 12, paddingTop: 0 }}>
          <div className="panel">
            <div className="hd">
              Point pairs
              <span className="tail">
                <CopyButton getText={getPointPairsJson} title="Copy point pairs as JSON" />
                <button className="btn sm"><Icon name="plus" size={11}/> Add pair</button>
              </span>
            </div>
            <table className="tbl">
              <thead><tr>
                <th style={{ width: 30 }}>#</th>
                <th>Landmark</th>
                <th style={{ width: 130 }}>Image (px)</th>
                <th style={{ width: 130 }}>Field (norm)</th>
                <th style={{ width: 100 }}>Reproj err</th>
                <th style={{ width: 70 }}/>
              </tr></thead>
              <tbody>
                {points.map((p, i) => {
                  const err = solve.errors[i];
                  return (
                    <tr key={i} className={i===activeIdx?"selected":""} onClick={()=>setActiveIdx(i)}>
                      <td className="mono">{i+1}</td>
                      <td>{p.label}</td>
                      <td className="mono muted">{p.img.x.toFixed(4)}, {p.img.y.toFixed(4)}</td>
                      <td className="mono muted">{p.field.x.toFixed(2)}, {p.field.y.toFixed(2)}</td>
                      <td>
                        <span className="mono" style={{ color: err == null ? "var(--text-3)" : err < 0.01 ? "var(--ok)" : err < 0.03 ? "var(--warn)" : "var(--err)" }}>
                          {err != null ? `${(err * 100).toFixed(2)}%` : "—"}
                        </span>
                      </td>
                      <td><button className="icon-btn" onClick={(e)=>{ e.stopPropagation(); setPoints(prev => prev.filter((_, idx) => idx !== i)); }}><Icon name="trash" size={11}/></button></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </>
  );
}

function svgPointFromEvent(svg, event) {
  const pt = svg.createSVGPoint();
  pt.x = event.clientX;
  pt.y = event.clientY;
  return pt.matrixTransform(svg.getScreenCTM().inverse());
}

function SnapshotCanvas({ src, points, pending, sectionOfInterest, drawingSection, activeIdx, onPick, onSetSection, onDrawingSectionChange, onSelect, onDelete, onTime }) {
  const videoRef = React.useRef(null);
  const [sectionDraft, setSectionDraft] = React.useState(null);

  const sectionPointFromEvent = (svg, event) => {
    const p = svgPointFromEvent(svg, event);
    return {
      x: Math.min(1, Math.max(0, p.x / 1280)),
      y: Math.min(1, Math.max(0, p.y / 720)),
    };
  };
  const normalizeSection = (z) => ({
    x1: Math.min(z.x1, z.x2),
    y1: Math.min(z.y1, z.y2),
    x2: Math.max(z.x1, z.x2),
    y2: Math.max(z.y1, z.y2),
  });
  const sectionRect = sectionDraft ? normalizeSection(sectionDraft) : sectionOfInterest;

  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <svg viewBox="0 0 1280 720" preserveAspectRatio="xMidYMid meet"
           onClick={(e)=>{
             if (drawingSection) return;
             if (e.target.closest("[data-point]")) return;
             const p = svgPointFromEvent(e.currentTarget, e);
             onPick({ x: Math.min(1, Math.max(0, p.x / 1280)), y: Math.min(1, Math.max(0, p.y / 720)) });
           }}
           onPointerDown={(e) => {
             if (!drawingSection) return;
             const p = sectionPointFromEvent(e.currentTarget, e);
             e.preventDefault();
             e.stopPropagation();
             setSectionDraft({ x1: p.x, y1: p.y, x2: p.x, y2: p.y });
           }}
           onPointerMove={(e) => {
             if (!drawingSection || !sectionDraft) return;
             const p = sectionPointFromEvent(e.currentTarget, e);
             e.preventDefault();
             setSectionDraft(prev => ({ ...prev, x2: p.x, y2: p.y }));
           }}
           onPointerUp={(e) => {
             if (!drawingSection || !sectionDraft) return;
             const p = sectionPointFromEvent(e.currentTarget, e);
             e.preventDefault();
             const next = normalizeSection({ ...sectionDraft, x2: p.x, y2: p.y });
             if ((next.x2 - next.x1) > 0.01 && (next.y2 - next.y1) > 0.01) onSetSection(next);
             setSectionDraft(null);
             onDrawingSectionChange(false);
           }}
           style={{ position: "absolute", inset: 0, width: "100%", height: "100%", cursor: "crosshair" }}>
        <defs>
          <radialGradient id="vig2" cx="50%" cy="50%" r="60%">
            <stop offset="0%" stopColor="oklch(0.30 0.04 95)" stopOpacity="1"/>
            <stop offset="100%" stopColor="oklch(0.15 0.02 95)" stopOpacity="1"/>
          </radialGradient>
        </defs>
        <rect width="1280" height="720" fill="url(#vig2)"/>
        {src ? (
          <foreignObject x="0" y="0" width="1280" height="720">
            <video
              ref={videoRef}
              src={src}
              controls
              onTimeUpdate={(e)=>onTime(e.currentTarget.currentTime)}
              style={{ width: "100%", height: "100%", objectFit: "contain", background: "#000" }}
            />
          </foreignObject>
        ) : (
          <g>
            <rect x="0" y="0" width="1280" height="720" fill="oklch(0.12 0.01 240)"/>
            <text x="640" y="348" textAnchor="middle" fontFamily="Geist, system-ui" fontSize="24" fill="white" opacity="0.86">Choose a video to calibrate</text>
            <text x="640" y="384" textAnchor="middle" fontFamily="Geist Mono, monospace" fontSize="14" fill="white" opacity="0.48">saved point pairs still load without the source video</text>
          </g>
        )}

        {sectionRect && (
          <g pointerEvents="none">
            <path
              d={`M0 0H1280V720H0Z M${sectionRect.x1*1280} ${sectionRect.y1*720}H${sectionRect.x2*1280}V${sectionRect.y2*720}H${sectionRect.x1*1280}Z`}
              fill="rgba(0,0,0,0.38)"
              fillRule="evenodd"
            />
            <rect
              x={sectionRect.x1*1280}
              y={sectionRect.y1*720}
              width={(sectionRect.x2 - sectionRect.x1)*1280}
              height={(sectionRect.y2 - sectionRect.y1)*720}
              fill="rgba(42,181,255,0.10)"
              stroke="var(--accent)"
              strokeWidth="3"
              strokeDasharray="10 6"
            />
            <text x={sectionRect.x1*1280 + 12} y={sectionRect.y1*720 + 24} fontFamily="Geist Mono" fontSize="13" fill="white">section of interest</text>
          </g>
        )}

        {/* points */}
        {points.map((p, i) => (
          <g key={i} data-point="true" onClick={(e)=>{ e.stopPropagation(); e.shiftKey ? onDelete(i) : onSelect(i); }}>
            <line x1={p.img.x*1280-10} y1={p.img.y*720} x2={p.img.x*1280+10} y2={p.img.y*720} stroke="var(--accent)" strokeWidth="1" opacity="0.6"/>
            <line x1={p.img.x*1280} y1={p.img.y*720-10} x2={p.img.x*1280} y2={p.img.y*720+10} stroke="var(--accent)" strokeWidth="1" opacity="0.6"/>
            <circle cx={p.img.x*1280} cy={p.img.y*720} r={i===activeIdx?14:12}
                    fill="oklch(0.5 0 0 / 0.2)"
                    stroke={i===activeIdx?"var(--accent)":"var(--warn)"}
                    strokeWidth={i===activeIdx?2.5:1.5}/>
            <text x={p.img.x*1280} y={p.img.y*720+3} textAnchor="middle"
                  fontFamily="Geist Mono" fontSize="10" fontWeight="600" fill="white">{i+1}</text>
          </g>
        ))}

        {pending && (
          <g>
            <circle cx={pending.x*1280} cy={pending.y*720} r="13" fill="none" stroke="var(--ok)" strokeWidth="2" strokeDasharray="4 4"/>
            <text x={pending.x*1280} y={pending.y*720-18} textAnchor="middle" fontFamily="Geist Mono" fontSize="11" fill="white">next</text>
          </g>
        )}

        {/* corner crosshairs at edges (visual cue) */}
        <g stroke="var(--accent)" strokeWidth="1" opacity="0.4">
          <path d="M40 40 h20 M40 40 v20"/>
          <path d="M1240 40 h-20 M1240 40 v20"/>
          <path d="M40 680 h20 M40 680 v-20"/>
          <path d="M1240 680 h-20 M1240 680 v-20"/>
        </g>
      </svg>
      {/* hud */}
      <div style={{ position: "absolute", top: 10, left: 10, background: "rgba(0,0,0,0.55)", padding: "4px 8px", borderRadius: 4, fontFamily: "Geist Mono", fontSize: 11, color: "white" }}>
        {drawingSection ? "drag to set section of interest" : "normalized image space"}
      </div>
    </div>
  );
}

function FieldPickSurface({ points, pending, activeIdx, projected, preview, onPick, onSelect, onDelete }) {
  return (
    <FieldSchematic showLabels={true}>
      <rect
        x={FIELD_BOUNDS.x0}
        y={FIELD_BOUNDS.y0}
        width={FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0}
        height={FIELD_BOUNDS.y1 - FIELD_BOUNDS.y0}
        fill="transparent"
        style={{ cursor: "crosshair" }}
        onClick={(e) => {
          const p = svgPointFromEvent(e.currentTarget.ownerSVGElement, e);
          onPick(fieldNormFromSvg(p.x, p.y));
        }}
      />
      {points.map((p, i) => {
        const c = fcoord(p.field.x, p.field.y);
        const proj = projected[i] ? fcoord(projected[i].x, projected[i].y) : null;
        return (
          <g key={i}>
            {preview && proj && <line x1={c.cx} y1={c.cy} x2={proj.cx} y2={proj.cy} stroke="var(--warn)" strokeWidth="8" strokeOpacity="0.6"/>}
            {preview && proj && <circle cx={proj.cx} cy={proj.cy} r={38} fill="var(--ok)" fillOpacity="0.7"/>}
            <g onClick={(e)=>{ e.stopPropagation(); e.shiftKey ? onDelete(i) : onSelect(i); }} style={{ cursor: "pointer" }}>
              <circle cx={c.cx} cy={c.cy} r={80}
                      fill="oklch(0.5 0 0 / 0.2)"
                      stroke={i===activeIdx?"var(--accent)":"var(--warn)"}
                      strokeWidth={i===activeIdx?14:9}/>
              <text x={c.cx} y={c.cy+22} textAnchor="middle"
                    fontFamily="Geist Mono" fontSize="62" fontWeight="600" fill="white">{i+1}</text>
            </g>
          </g>
        );
      })}
      {pending && (() => {
        const c = fcoord(pending.x, pending.y);
        return <circle cx={c.cx} cy={c.cy} r={70} fill="none" stroke="var(--ok)" strokeWidth="10" strokeDasharray="22 16"/>;
      })()}
    </FieldSchematic>
  );
}

Object.assign(window, { CalibrationsView, CalibrationEditorView });


// ===== view-settings.jsx =====
// src/view-settings.jsx — Settings page

function SettingsView() {
  const [tbaKey, setTbaKey] = React.useState("");
  const [storageRows, setStorageRows] = React.useState([]);
  const [loadingStorage, setLoadingStorage] = React.useState(true);
  const [storageBusy, setStorageBusy] = React.useState(null);
  const [savingSettings, setSavingSettings] = React.useState(false);
  const [tbaOptions, setTbaOptions] = React.useState({
    auto_create_match_slots: true,
    pull_youtube_urls: true,
    pull_rankings_opr_dpr: false,
  });
  const [tbaEventKeys, setTbaEventKeys] = React.useState("");
  const [inferenceDefaults, setInferenceDefaults] = React.useState({
    confidence: 0.5,
    iou_threshold: 0.55,
    max_width: 960,
    max_fps: 20,
    tracker: "frc-anchor-hybrid",
    default_model_id: LOCAL_RF_DETR_LARGE_ID,
  });
  const [modelInfo, setModelInfo] = React.useState({ model_path: "data/cache/models/model.onnx", model_exists: false });
  const [tbaState, setTbaState] = React.useState({
    configured: false,
    testing: false,
    syncing: false,
    lastTest: null,
    lastSync: null,
  });

  const normalizeStorageRows = (storage) => {
    if (Array.isArray(storage)) return storage;
    return Object.entries(storage || {}).map(([key, row]) => ({ key, ...row }));
  };

  const applySettings = (data) => {
    setTbaState((prev) => ({
      ...prev,
      configured: !!(data.tba?.tba_key_configured || data.tba?.auth_key),
      lastTest: data.tba?.last_test || null,
      lastSync: data.tba?.last_sync || null,
    }));
    setTbaOptions((prev) => ({ ...prev, ...(data.tba?.options || {}) }));
    setTbaEventKeys((data.tba?.configured_event_keys || []).join("\n"));
    setInferenceDefaults((prev) => ({ ...prev, ...(data.inference || data.inference_defaults || {}) }));
    setStorageRows(normalizeStorageRows(data.storage));
    setLoadingStorage(false);
    setModelInfo((prev) => ({ ...prev, ...(data.model || {}) }));
  };

  const reloadSettings = async () => {
    const res = await fetch("/api/settings");
    if (!res.ok) throw new Error(`settings ${res.status}`);
    const data = await res.json();
    applySettings(data);
    return data;
  };

  React.useEffect(() => {
    let cancelled = false;
    reloadSettings()
      .then((data) => {
        if (cancelled) return;
      })
      .catch((error) => {
        setLoadingStorage(false);
        toast.error("Could not load settings", { description: String(error.message || error) });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const saveTbaKey = async () => {
    const key = tbaKey.trim();
    if (!key) {
      toast.error("Enter a TBA key first");
      return false;
    }
    const res = await fetch("/api/settings/tba", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ auth_key: key }),
    });
    if (!res.ok) {
      const text = await res.text();
      toast.error("Could not save TBA key", { description: text });
      return false;
    }
    const data = await res.json();
    setTbaState((prev) => ({ ...prev, configured: data.ok ? true : prev.configured, lastTest: data }));
    setTbaKey("");
    toast.success("TBA key saved locally");
    return true;
  };

  const testTba = async () => {
    setTbaState((prev) => ({ ...prev, testing: true }));
    try {
      const key = tbaKey.trim();
      const res = await fetch("/api/tba/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ auth_key: key || null }),
      });
      const data = await res.json();
      setTbaState((prev) => ({ ...prev, testing: false, lastTest: data }));
      if (data.ok) toast.success("TBA connection works", { description: `Season ${data.current_season ?? "unknown"}` });
      else toast.error("TBA connection failed", { description: data.message || "Check the auth key" });
    } catch (error) {
      setTbaState((prev) => ({ ...prev, testing: false }));
      toast.error("TBA connection failed", { description: String(error.message || error) });
    }
  };

  const syncTba = async () => {
    if (tbaKey.trim()) {
      const saved = await saveTbaKey();
      if (!saved) return;
    }
    setTbaState((prev) => ({ ...prev, syncing: true }));
    try {
      const settingsRes = await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tba: tbaOptions, tba_event_keys: tbaEventKeys }),
      });
      if (!settingsRes.ok) throw new Error(`settings ${settingsRes.status}`);
      const res = await fetch("/api/tba/sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          year: new Date().getFullYear(),
          include_details: true,
          detail_limit: 20,
          event_keys: tbaEventKeys,
        }),
      });
      const data = await res.json();
      setTbaState((prev) => ({ ...prev, syncing: false, lastSync: data, configured: data.ok ? true : prev.configured }));
      if (data.ok) {
        const detailText = data.details_synced ? ` · ${data.matches || 0} matches · ${data.teams || 0} teams` : "";
        const missingText = data.missing_event_keys?.length ? ` · missing: ${data.missing_event_keys.join(", ")}` : "";
        toast.success("TBA sync complete", { description: `${data.events} configured events pulled for ${data.year}${detailText}${missingText}` });
        requestBackendSnapshotRefresh();
      } else {
        toast.error("TBA sync failed", { description: data.message || "Check the auth key" });
      }
    } catch (error) {
      setTbaState((prev) => ({ ...prev, syncing: false }));
      toast.error("TBA sync failed", { description: String(error.message || error) });
    }
  };

  const saveSettings = async () => {
    setSavingSettings(true);
    try {
      const res = await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tba: tbaOptions, tba_event_keys: tbaEventKeys, inference: inferenceDefaults }),
      });
      if (!res.ok) throw new Error(`settings ${res.status}`);
      await reloadSettings();
      toast.success("Settings saved");
    } catch (error) {
      toast.error("Could not save settings", { description: String(error.message || error) });
    } finally {
      setSavingSettings(false);
    }
  };

  const storageAction = async (row) => {
    if (storageBusy) return;
    const action = row.mode === "open" ? "open" : "clean";
    setStorageBusy(`${row.key}:${action}`);
    try {
      const res = await fetch(`/api/storage/${row.key}/${action}`, { method: "POST" });
      if (!res.ok) throw new Error(`${action} ${res.status}`);
      await reloadSettings();
      toast.success(row.mode === "open" ? "Opened folder" : "Storage cleaned", { description: row.label });
    } catch (error) {
      toast.error("Storage action failed", { description: String(error.message || error) });
    } finally {
      setStorageBusy(null);
    }
  };

  const formatBytes = (bytes = 0) => {
    const units = ["B", "KB", "MB", "GB", "TB"];
    let value = bytes;
    let unit = 0;
    while (value >= 1024 && unit < units.length - 1) {
      value /= 1024;
      unit += 1;
    }
    return `${value >= 10 || unit === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[unit]}`;
  };

  const tbaConnected = tbaState.lastTest?.ok || tbaState.configured;
  const lastSyncText = tbaState.lastSync?.ok
    ? `last sync ${new Date(tbaState.lastSync.synced_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} · ${tbaState.lastSync.events} configured events cached`
    : tbaState.lastTest?.message || "No successful TBA sync yet";
  const roboflowModel = `${modelInfo.roboflow_workspace || "zawatx"}/${modelInfo.roboflow_model_id || "vigil-dataset-26s5n/7"}`;
  const modelRuntimeRows = MODEL_OPTIONS.map((model) => {
    if (model.id === "roboflow-local") {
      return { ...model, status: "available", kind: "ok", detail: roboflowModel };
    }
    if (model.id === LOCAL_RF_DETR_SMALL_ID) {
      return {
        ...model,
        status: modelInfo.rfdetr_small_exists ? "available" : "missing",
        kind: modelInfo.rfdetr_small_exists ? "ok" : "warn",
        detail: modelInfo.rfdetr_small_path || "not configured",
      };
    }
    if (model.id === LOCAL_RF_DETR_LARGE_ID) {
      return {
        ...model,
        status: modelInfo.rfdetr_large_exists ? "available" : "missing",
        kind: modelInfo.rfdetr_large_exists ? "ok" : "warn",
        detail: modelInfo.rfdetr_large_path || "not configured",
      };
    }
    return {
      ...model,
      status: modelInfo.model_exists ? "available" : "missing",
      kind: modelInfo.model_exists ? "ok" : "warn",
      detail: modelInfo.model_path || "not configured",
    };
  });

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Settings</h1>
          <div className="lede">API keys, model, runtime, defaults</div>
        </div>
        <div className="tail">
          <button className="btn" onClick={() => window.location.reload()}>Discard</button>
          <button className="btn primary" onClick={saveSettings} disabled={savingSettings}><Icon name="check" size={12}/> {savingSettings ? "Saving..." : "Save"}</button>
        </div>
      </div>

      <div className="view-body" style={{ padding: 16 }}>
        <div style={{ maxWidth: 820, margin: "0 auto", display: "grid", gap: 16 }}>

          {/* TBA */}
          <div className="panel">
            <div className="hd">The Blue Alliance</div>
            <div style={{ padding: 14, display: "grid", gap: 12 }}>
              <label className="field">
                <span className="l">X-TBA-Auth-Key</span>
                <input
                  className="input"
                  type="password"
                  value={tbaKey}
                  placeholder={tbaState.configured ? "Saved locally · enter a new key to replace" : "Paste your TBA read API key"}
                  onChange={(event) => setTbaKey(event.target.value)}
                />
                <span className="help">From your account at thebluealliance.com/account · used for /event, /team, /match endpoints</span>
              </label>
              <div className="row" style={{ gap: 8 }}>
                <Pill kind={tbaConnected ? "ok" : "gray"}>{tbaConnected ? "configured" : "not configured"}</Pill>
                <span className="muted mono" style={{ fontSize: 11 }}>{lastSyncText}</span>
                <span className="grow"/>
                <button className="btn sm" onClick={saveTbaKey} disabled={!tbaKey.trim()}>Save key</button>
                <button className="btn sm" onClick={testTba} disabled={tbaState.testing || (!tbaKey.trim() && !tbaState.configured)}>
                  {tbaState.testing ? "Testing..." : "Test connection"}
                </button>
                <button className="btn sm" onClick={syncTba} disabled={tbaState.syncing || (!tbaKey.trim() && !tbaState.configured)}>
                  <Icon name="reload" size={11}/> {tbaState.syncing ? "Syncing..." : "Resync now"}
                </button>
              </div>
              <div className="row" style={{ gap: 14, marginTop: 4 }}>
                <Checkbox checked={tbaOptions.auto_create_match_slots} onChange={(value)=>setTbaOptions(prev => ({ ...prev, auto_create_match_slots: value }))}>Auto-create match slots from schedule when an event is added</Checkbox>
              </div>
              <label className="field">
                <span className="l">Configured events</span>
                <textarea
                  className="input"
                  value={tbaEventKeys}
                  rows={4}
                  placeholder="2026insmi&#10;2026mibatav&#10;2026week0"
                  onChange={(event) => setTbaEventKeys(event.target.value)}
                />
                <span className="help">One TBA event key per line, or comma-separated. Resync pulls only these events from TBA.</span>
              </label>
              <div className="row" style={{ gap: 14 }}>
                <Checkbox checked={tbaOptions.pull_youtube_urls} onChange={(value)=>setTbaOptions(prev => ({ ...prev, pull_youtube_urls: value }))}>Pull YouTube URLs from <span className="mono">match.youtube_videos</span> for tracking</Checkbox>
              </div>
              <div className="row" style={{ gap: 14 }}>
                <Checkbox checked={tbaOptions.pull_rankings_opr_dpr} onChange={(value)=>setTbaOptions(prev => ({ ...prev, pull_rankings_opr_dpr: value }))}>Pull rankings + OPR/DPR (Schedule + results plan only)</Checkbox>
              </div>
            </div>
          </div>

          {/* Model */}
          <div className="panel">
            <div className="hd">Model</div>
            <div style={{ padding: 14, display: "grid", gap: 12 }}>
              <label className="field">
                <span className="l">Roboflow model</span>
                <input className="input" value={roboflowModel} readOnly/>
              </label>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                <label className="field">
                  <span className="l">Default model</span>
                  <select className="input" value={inferenceDefaults.default_model_id || LOCAL_RF_DETR_LARGE_ID} onChange={(e)=>setInferenceDefaults(prev => ({ ...prev, default_model_id: e.target.value }))}>
                    {MODEL_OPTIONS.map((model) => <option key={model.id} value={model.id}>{model.label}</option>)}
                  </select>
                </label>
                <label className="field">
                  <span className="l">Match-detect model</span>
                  <select className="input">
                    <option>match-detect-v3</option>
                    <option>match-detect-v2 (legacy)</option>
                  </select>
                </label>
              </div>
              <div className="settings-model-runtimes">
                {modelRuntimeRows.map((model) => (
                  <div className="settings-model-runtime" key={model.id}>
                    <Pill kind={model.kind}>{model.status}</Pill>
                    <div className="settings-model-runtime-main">
                      <span title={model.label}>{model.label}</span>
                      <span className="muted mono truncate" title={model.detail}>{model.detail}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Defaults */}
          <div className="panel">
            <div className="hd">Inference defaults</div>
            <div style={{ padding: 14, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
              <label className="field">
                <span className="l">Default model</span>
                <select className="input" value={inferenceDefaults.default_model_id || LOCAL_RF_DETR_LARGE_ID} onChange={(e)=>setInferenceDefaults(prev => ({ ...prev, default_model_id: e.target.value }))}>
                  {MODEL_OPTIONS.map((model) => <option key={model.id} value={model.id}>{model.label}</option>)}
                </select>
              </label>
              <label className="field">
                <span className="l">Default confidence</span>
                <div className="row" style={{ gap: 8 }}>
                  <input type="range" min="0" max="1" step="0.01" value={inferenceDefaults.confidence} onChange={(e)=>setInferenceDefaults(prev => ({ ...prev, confidence: +e.target.value }))}/>
                  <span className="mono">{inferenceDefaults.confidence.toFixed(2)}</span>
                </div>
              </label>
              <label className="field">
                <span className="l">Default NMS IoU</span>
                <div className="row" style={{ gap: 8 }}>
                  <input type="range" min="0" max="1" step="0.01" value={inferenceDefaults.iou_threshold} onChange={(e)=>setInferenceDefaults(prev => ({ ...prev, iou_threshold: +e.target.value }))}/>
                  <span className="mono">{inferenceDefaults.iou_threshold.toFixed(2)}</span>
                </div>
              </label>
              <label className="field">
                <span className="l">Working resolution</span>
                <select className="input" value={inferenceDefaults.max_width} onChange={(e)=>setInferenceDefaults(prev => ({ ...prev, max_width: +e.target.value }))}><option value={960}>960px (recommended)</option><option value={1280}>1280px</option><option value={1920}>1920px</option></select>
              </label>
              <label className="field">
                <span className="l">FPS cap</span>
                <select className="input" value={inferenceDefaults.max_fps} onChange={(e)=>setInferenceDefaults(prev => ({ ...prev, max_fps: +e.target.value }))}><option value={20}>20 fps (recommended)</option><option value={30}>30 fps</option><option value={60}>60 fps</option></select>
              </label>
              <label className="field">
                <span className="l">Default tracker</span>
                <select className="input" value={inferenceDefaults.tracker || "frc-anchor-hybrid"} onChange={(e)=>setInferenceDefaults(prev => ({ ...prev, tracker: e.target.value }))}>
                  <option value="frc-anchor-hybrid">FRC anchor hybrid (recommended)</option>
                  <option value="boxmot-bytetrack">BoxMOT ByteTrack</option>
                  <option value="boxmot-botsort">BoxMOT BoT-SORT (experimental)</option>
                  <option value="boxmot-ocsort">BoxMOT OC-SORT</option>
                  <option value="legacy-custom">Legacy custom tracker</option>
                </select>
              </label>
            </div>
          </div>

          {/* Storage */}
          <div className="panel">
            <div className="hd">Storage</div>
            <table className="tbl">
              <thead><tr><th>Path</th><th style={{ width: 100 }}>Size</th><th style={{ width: 120 }}>Files</th><th style={{ width: 130 }}>Action</th></tr></thead>
              <tbody>
                {loadingStorage ? (
                  <tr><td colSpan={4} className="muted">Scanning storage...</td></tr>
                ) : storageRows.length ? storageRows.map(row => {
                  const action = row.mode === "open" ? "open" : "clean";
                  const busy = storageBusy === `${row.key}:${action}`;
                  return (
                    <tr key={row.key}>
                      <td>
                        <span className="mono" title={row.path || row.label}>{row.label}</span>
                        {!row.exists && <span className="muted" style={{ marginLeft: 8 }}>will be created</span>}
                      </td>
                      <td className="mono">{formatBytes(row.bytes)}</td>
                      <td className="mono" title={`${row.files || 0} files, ${row.directories || 0} folders`}>
                        {row.files || 0}
                      </td>
                      <td>
                        <button className="btn sm" disabled={!!storageBusy} onClick={() => storageAction(row)}>
                          {busy ? <Icon name="spinner" size={11}/> : row.mode !== "open" && <Icon name="trash" size={11}/>}
                          {busy ? (action === "open" ? "Opening" : "Cleaning") : row.mode === "clear" ? "Clear" : row.mode === "clean" ? "Clean" : "Open"}
                        </button>
                      </td>
                    </tr>
                  );
                }) : (
                  <tr><td colSpan={4} className="muted">No storage targets configured.</td></tr>
                )}
              </tbody>
            </table>
          </div>

          {/* About */}
          <div className="panel">
            <div className="hd">About</div>
            <div style={{ padding: 14, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, fontSize: 12 }}>
              <KV label="App" value="AnyView v0.4.0-dev"/>
              <KV label="Backend" value="FastAPI on :8000"/>
              <KV label="Frontend" value="React 18 + Vite on :5174"/>
              <KV label="Database" value="SQLite · data/app.sqlite3"/>
              <KV label="Python" value="3.11.7"/>
              <KV label="GPU" value="not detected (CPU only)"/>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

window.SettingsView = SettingsView;


// ===== app.jsx =====
// src/app.jsx — App shell, routing, sidebar, topbar, command palette

const TWEAK_DEFAULTS = /*EDITMODE-BEGIN*/{
  "theme": "dark",
  "density": "compact",
  "accent": "#a93b3b"
}/*EDITMODE-END*/;

// Hex → (accent, accent-2, accent-bg)
const ACCENT_PALETTES = {
  "#a93b3b": { a: "oklch(0.66 0.16 18)",  a2: "oklch(0.52 0.14 18)",  bg: "oklch(0.25 0.07 18)" },  // crimson
  "#2d4f86": { a: "oklch(0.55 0.12 255)", a2: "oklch(0.43 0.11 255)", bg: "oklch(0.24 0.06 255)" }, // deep blue
  "#4ed29e": { a: "oklch(0.80 0.15 155)", a2: "oklch(0.60 0.15 155)", bg: "oklch(0.30 0.07 155)" }, // emerald
  "#b594ff": { a: "oklch(0.80 0.14 295)", a2: "oklch(0.62 0.14 295)", bg: "oklch(0.30 0.07 295)" }, // violet
};

function decodePathPart(value) {
  return value ? decodeURIComponent(value) : value;
}

function appendQuery(path, params) {
  const search = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "" && value !== false) search.set(key, String(value));
  });
  const qs = search.toString();
  return qs ? `${path}?${qs}` : path;
}

function routeFromLocation(location) {
  const parts = location.pathname.split("/").filter(Boolean).map(decodePathPart);
  const q = new URLSearchParams(location.search);
  const [section, id, child] = parts;
  if (!section) return { view: "home" };
  if (section === "events") return id ? { view: "event", id } : { view: "events" };
  if (section === "matches") {
    return id
      ? { view: "match", id, localCrumbs: q.get("localCrumbs") === "1" }
      : { view: "matches" };
  }
  if (section === "teams") return id ? { view: "team", id: Number(id) || id } : { view: "teams" };
  if (section === "jobs") {
    if (id === "new") return { view: "jobs", new: true, event: q.get("event") || "", match: q.get("match") || "" };
    return id ? { view: "job", id } : { view: "jobs", tab: q.get("tab") || undefined };
  }
  if (section === "player") {
    const kind = id;
    const targetId = child;
    if (kind === "job" && targetId) return { view: "player", id: targetId, from: { view: "job", id: targetId } };
    if (kind === "match" && targetId) return { view: "player", id: targetId, from: { view: "match", id: targetId } };
    return { view: "player", id };
  }
  if (section === "tracking") {
    const kind = id;
    const targetId = child;
    if (kind === "job" && targetId) return { view: "tracking", id: targetId, source: "job" };
    if (kind === "match" && targetId) return { view: "tracking", id: targetId, source: "match" };
    return { view: "tracking", id };
  }
  if (section === "strategy") return id ? { view: "strategy", id } : { view: "strategy" };
  if (section === "heatmap") {
    return {
      view: "heatmap",
      mode: q.get("mode") || undefined,
      team: q.get("team") ? Number(q.get("team")) : undefined,
      team2: q.get("team2") ? Number(q.get("team2")) : undefined,
      match: q.get("match") || undefined,
      job: q.get("job") || undefined,
      phase: q.get("phase") || undefined,
      subject: q.get("subject") || undefined,
    };
  }
  if (section === "calibrations") return id ? { view: "calibration", id } : { view: "calibrations" };
  if (section === "settings") return { view: "settings" };
  return { view: "home" };
}

function urlForRoute(route) {
  const enc = (value) => encodeURIComponent(String(value));
  switch (route.view) {
    case "home": return "/";
    case "events": return "/events";
    case "event": return `/events/${enc(route.id)}`;
    case "matches": return "/matches";
    case "match": return appendQuery(`/matches/${enc(route.id)}`, { localCrumbs: route.localCrumbs ? "1" : undefined });
    case "teams": return "/teams";
    case "team": return `/teams/${enc(route.id)}`;
    case "jobs":
      return route.new
        ? appendQuery("/jobs/new", { event: route.event, match: route.match })
        : appendQuery("/jobs", { tab: route.tab });
    case "job": return `/jobs/${enc(route.id)}`;
    case "player": {
      const kind = route.from?.view === "job" || JOBS.some(job => job.id === route.id) ? "job" : "match";
      return route.id ? `/player/${kind}/${enc(route.id)}` : "/player";
    }
    case "tracking": {
      const kind = route.source === "job" || JOBS.some(job => job.id === route.id) ? "job" : "match";
      return route.id ? `/tracking/${kind}/${enc(route.id)}` : "/tracking";
    }
    case "strategy": return route.id ? `/strategy/${enc(route.id)}` : "/strategy";
    case "heatmap":
      return appendQuery("/heatmap", {
        mode: route.mode,
        team: route.team,
        team2: route.team2,
        match: route.match,
        job: route.job,
        phase: route.phase,
        subject: route.subject,
      });
    case "calibrations": return "/calibrations";
    case "calibration": return `/calibrations/${enc(route.id)}`;
    case "settings": return "/settings";
    default: return "/";
  }
}

function App() {
  return (
    <BrowserRouter>
      <AppShell />
    </BrowserRouter>
  );
}

function AppShell() {
  const [t, setTweak] = useTweaks(TWEAK_DEFAULTS);
  const location = useLocation();
  const routerNavigate = useNavigate();
  const route = React.useMemo(() => routeFromLocation(location), [location]);
  const [homeVariant, setHomeVariant] = React.useState("split");
  const [cmdOpen, setCmdOpen] = React.useState(false);
  const syncStatus = useSyncStatus();
  const backendData = useBackendSnapshot();

  // apply tweaks to root attributes
  React.useEffect(() => {
    document.body.dataset.theme = t.theme;
    document.body.dataset.density = t.density;
    const root = document.documentElement;
    const A = ACCENT_PALETTES[t.accent] || ACCENT_PALETTES["#a93b3b"];
    root.style.setProperty("--accent",    A.a);
    root.style.setProperty("--accent-2",  A.a2);
    root.style.setProperty("--accent-bg", A.bg);
  }, [t.theme, t.density, t.accent]);

  // keyboard shortcut: cmd-k
  React.useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        setCmdOpen(o => !o);
      } else if (e.key === "Escape") {
        setCmdOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const navigate = React.useCallback((r, options = {}) => {
    routerNavigate(urlForRoute(r), options);
    setCmdOpen(false);
  }, [routerNavigate]);

  return (
    <div className="shell">
      <Sidebar route={route} navigate={navigate} dataVersion={backendData.version || 0} backendData={backendData} syncStatus={syncStatus}/>
      <div className="work">
        <Topbar route={route} navigate={navigate} onOpenCmd={() => setCmdOpen(true)} onRefresh={requestBackendSnapshotRefresh} refreshing={backendData.refreshing}/>
        <SyncFreshnessBanner status={syncStatus}/>
        <BackendDataBanner data={backendData}/>
        <div className="view">
          {renderView(route, navigate, homeVariant, setHomeVariant, backendData.version || 0)}
        </div>
      </div>
      {cmdOpen && <CommandPalette onClose={()=>setCmdOpen(false)} navigate={navigate}/>}
      <Toaster
        theme={t.theme}
        richColors
        position="bottom-right"
        closeButton
        toastOptions={{
          classNames: {
            toast: "app-toast",
            title: "app-toast-title",
            description: "app-toast-description",
            actionButton: "app-toast-action",
            cancelButton: "app-toast-cancel",
            closeButton: "app-toast-close",
          },
        }}
      />

      <TweaksPanel>
        <TweakSection label="Appearance"/>
        <TweakRadio label="Theme"   value={t.theme}   options={["dark","light"]} onChange={v=>setTweak("theme", v)}/>
        <TweakRadio label="Density" value={t.density} options={["compact","comfortable"]} onChange={v=>setTweak("density", v)}/>
        <TweakSection label="Accent"/>
        <TweakColor label="Color" value={t.accent}
          options={Object.keys(ACCENT_PALETTES)}
          onChange={v=>setTweak("accent", v)}/>
      </TweaksPanel>
    </div>
  );
}

function applyBackendSnapshot(snapshot) {
  const configuredEventKeys = new Set(snapshot.configured_event_keys || []);
  const shouldKeepEvent = (eventKey) => !configuredEventKeys.size || configuredEventKeys.has(eventKey);
  const events = (snapshot.events || []).filter(event => shouldKeepEvent(event.event_key));
  const teams = snapshot.teams || [];
  const matches = (snapshot.matches || []).filter(match => shouldKeepEvent(match.event_key));
  const matchAlliances = snapshot.match_alliances || [];
  const jobs = snapshot.jobs || [];
  const calibrations = snapshot.calibrations || [];
  const watchBots = snapshot.watch_bots || [];
  const completedJobMatchKeys = new Set(
    jobs
      .filter(job => normalizeJobStatus(job.status) === "complete" && job.match_key)
      .map(job => job.match_key)
  );

  const teamCountsByEvent = {};
  for (const team of teams) {
    if (!team.event_key) continue;
    teamCountsByEvent[team.event_key] = (teamCountsByEvent[team.event_key] || 0) + 1;
  }
  const matchCountsByEvent = {};
  const playedCountsByEvent = {};
  const trackedCountsByEvent = {};
  for (const match of matches) {
    matchCountsByEvent[match.event_key] = (matchCountsByEvent[match.event_key] || 0) + 1;
    if (match.status === "played") playedCountsByEvent[match.event_key] = (playedCountsByEvent[match.event_key] || 0) + 1;
    if (completedJobMatchKeys.has(match.match_key)) trackedCountsByEvent[match.event_key] = (trackedCountsByEvent[match.event_key] || 0) + 1;
  }
  const calibratedEvents = new Set(calibrations.map(calibration => calibration.event_key || calibration.event_id).filter(Boolean));

  EVENTS = events.map((event) => ({
    id: event.event_key,
    code: (event.event_key || "").replace(/^\d{4}/, "").toUpperCase() || event.event_key,
    name: event.name,
    city: event.city || "",
    venue: event.venue || "",
    start: event.start_date || "",
    end: event.end_date || event.start_date || "",
    teams: teamCountsByEvent[event.event_key] || 0,
    matches_total: matchCountsByEvent[event.event_key] || 0,
    matches_played: playedCountsByEvent[event.event_key] || 0,
    tracked: trackedCountsByEvent[event.event_key] || 0,
    calibrated: calibratedEvents.has(event.event_key),
    status: event.status || "unknown",
    official: !!event.official,
  }));

  TEAMS = teams.map((team) => ({
    num: Number(team.team_number),
    key: team.team_key,
    name: team.nickname || team.team_key,
    city: [team.city, team.state_prov, team.country].filter(Boolean).join(", "),
    tracked: 0,
    matches: 0,
    opr: 0,
  }));

  const levelOrder = { qm: 10, ef: 20, qf: 30, sf: 40, f: 50 };
  const alliancesByMatch = {};
  for (const row of matchAlliances) {
    const key = row.match_key;
    if (!key) continue;
    if (!alliancesByMatch[key]) alliancesByMatch[key] = [];
    alliancesByMatch[key].push(row);
  }
  const formatUnixTime = (value) => {
    if (!value) return "—";
    const n = Number(value);
    if (!Number.isFinite(n)) return String(value);
    return new Date(n * 1000).toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  };
  const labelForMatch = (match) => {
    if (match.comp_level === "qm") return `Qual ${match.match_number}`;
    const prefix = (match.comp_level || "").toUpperCase();
    if (match.comp_level === "f") return `F ${match.match_number}`;
    return `${prefix} ${match.set_number}-${match.match_number}`;
  };
  const videosForMatch = (match) => {
    if (Array.isArray(match.youtube_videos)) return match.youtube_videos;
    if (Array.isArray(match.videos)) return match.videos;
    try {
      const raw = match.raw_tba_json ? JSON.parse(match.raw_tba_json) : null;
      return Array.isArray(raw?.videos) ? raw.videos : [];
    } catch {
      return [];
    }
  };

  MATCHES = matches
    .slice()
    .sort((a, b) => (
      (levelOrder[a.comp_level] ?? 90) - (levelOrder[b.comp_level] ?? 90)
      || Number(a.set_number || 0) - Number(b.set_number || 0)
      || Number(a.match_number || 0) - Number(b.match_number || 0)
    ))
    .map((match) => {
    const alliances = match.alliances || alliancesByMatch[match.match_key] || [];
    const red = alliances
      .filter((row) => row.alliance === "red")
      .sort((a, b) => a.station - b.station)
      .map((row) => Number(String(row.team_key).replace(/^frc/, "")));
    const blue = alliances
      .filter((row) => row.alliance === "blue")
      .sort((a, b) => a.station - b.station)
      .map((row) => Number(String(row.team_key).replace(/^frc/, "")));
    return {
      id: match.match_key,
      event_id: match.event_key,
      key: `${match.comp_level}${match.match_number}`,
      number: Number(match.match_number),
      set_number: Number(match.set_number || 0),
      level: match.comp_level,
      label: labelForMatch(match),
      time: formatUnixTime(match.actual_time || match.scheduled_time),
      red,
      blue,
      rScore: match.red_score,
      bScore: match.blue_score,
      played: match.status === "played",
      tracked: completedJobMatchKeys.has(match.match_key),
      calibrated: false,
      duration: 0,
      auto_end: 20,
      teleop_end: 133,
      end_end: 163,
      has_video: !!match.has_video,
      youtubeVideos: videosForMatch(match).filter(video => video?.type === "youtube" && video?.key),
    };
  });

  const teamMatchCounts = {};
  const teamTrackedCounts = {};
  for (const match of MATCHES) {
    for (const team of [...match.red, ...match.blue]) {
      teamMatchCounts[team] = (teamMatchCounts[team] || 0) + 1;
      if (match.tracked) teamTrackedCounts[team] = (teamTrackedCounts[team] || 0) + 1;
    }
  }
  TEAMS = TEAMS.map(team => ({
    ...team,
    tracked: teamTrackedCounts[team.num] || 0,
    matches: teamMatchCounts[team.num] || 0,
  }));

  JOBS = jobs.map((job) => {
    const id = job.job_id || job.request_id;
    const source = job.source_type || job.source || "remote";
    const params = job.params || {};
    const calibrationId = job.calibration_id || params.calibration_id || null;
    const progressStats = normalizeJobProgress({ ...job, params });
    return {
      id,
      filename: job.source_ref || job.source_url || job.upload_path || id,
      source,
      event: job.event_key,
      match: job.match_key || "unpaired",
      calibration: calibrationId || "none",
      calibration_id: calibrationId,
      model: job.model_id || "yolo11m",
      status: normalizeJobStatus(job.status),
      progress: progressStats.progress,
      started: job.started_at || job.created_at || null,
      duration_in: progressStats.duration_in,
      duration_done: progressStats.duration_done,
      fps: progressStats.fps,
      frames_processed: progressStats.frames_processed,
      error: job.error,
      params,
    };
  });

  CALIBRATIONS = calibrations.map(normalizeBackendCalibration).filter(Boolean);

  WATCHBOTS = watchBots.map((bot) => ({
    id: bot.watch_bot_id,
    name: bot.name,
    url: bot.stream_url,
    event: bot.event_key,
    status: bot.status,
    last_detected: "—",
    queued: 0,
    model: "remote",
    auto_track: !!bot.auto_track,
  }));

  DETECTIONS = {};
  Object.assign(window, { EVENTS, TEAMS, MATCHES, CALIBRATIONS, JOBS, WATCHBOTS, DETECTIONS });
}

function useBackendSnapshot() {
  const [state, setState] = React.useState({ loading: true, loaded: false, refreshing: false, error: null });

  React.useEffect(() => {
    let cancelled = false;
    let inFlight = false;
    let controller = null;
    let interval = null;
    let requestId = 0;

    const load = async ({ force = false } = {}) => {
      if (cancelled) return;
      if (inFlight && !force) return;
      if (inFlight && force) {
        controller?.abort();
        inFlight = false;
      }
      const currentRequestId = ++requestId;
      inFlight = true;
      controller?.abort();
      controller = new AbortController();
      if (force) {
        setState((prev) => ({ ...prev, loading: !prev.loaded, refreshing: true, error: null }));
      }

      try {
        const res = await fetch(`/api/offline/snapshot?ts=${Date.now()}`, {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!res.ok) throw new Error(`snapshot ${res.status}`);
        const snapshot = await res.json();
        if (cancelled || currentRequestId !== requestId) return;
        applyBackendSnapshot(snapshot);
        setState({
          loading: false,
          loaded: true,
          refreshing: false,
          error: null,
          version: currentRequestId,
          lastLoadedAt: new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" }),
          counts: {
            events: EVENTS.length,
            teams: TEAMS.length,
            matches: MATCHES.length,
            jobs: JOBS.length,
            calibrations: CALIBRATIONS.length,
            watchBots: WATCHBOTS.length,
          },
        });
      } catch (error) {
        if (cancelled || error?.name === "AbortError") return;
        setState({
          loading: false,
          loaded: false,
          refreshing: false,
          error: error instanceof Error ? error.message : String(error),
        });
      } finally {
        if (currentRequestId === requestId) inFlight = false;
      }
    };

    const loadIfVisible = () => {
      if (document.visibilityState !== "hidden") load();
    };
    const forceLoad = () => load({ force: true });
    backendSnapshotRefresh = forceLoad;
    window.refreshBackendSnapshot = forceLoad;

    load();
    interval = window.setInterval(loadIfVisible, 2000);
    window.addEventListener("focus", load);
    window.addEventListener("online", load);
    window.addEventListener("backend-snapshot-refresh", forceLoad);
    document.addEventListener("visibilitychange", loadIfVisible);
    return () => {
      cancelled = true;
      controller?.abort();
      if (interval != null) window.clearInterval(interval);
      window.removeEventListener("focus", load);
      window.removeEventListener("online", load);
      window.removeEventListener("backend-snapshot-refresh", forceLoad);
      document.removeEventListener("visibilitychange", loadIfVisible);
      if (backendSnapshotRefresh === forceLoad) {
        backendSnapshotRefresh = () => window.dispatchEvent(new Event("backend-snapshot-refresh"));
      }
      if (window.refreshBackendSnapshot === forceLoad) {
        delete window.refreshBackendSnapshot;
      }
    };
  }, []);

  return state;
}

function BackendDataBanner({ data }) {
  if (data.refreshing) {
    return (
      <div className="backend-data-banner">
        <Icon name="spinner" size={13}/>
        <span>Refreshing backend snapshot...</span>
      </div>
    );
  }
  if (data.error) {
    return (
      <div className="backend-data-banner err">
        <Icon name="warn" size={13}/>
        <span>Could not load backend snapshot: {data.error}</span>
      </div>
    );
  }
  if (data.loading) {
    return (
      <div className="backend-data-banner">
        <Icon name="spinner" size={13}/>
        <span>Loading backend snapshot...</span>
      </div>
    );
  }
  const total = Object.values(data.counts || {}).reduce((sum, n) => sum + Number(n || 0), 0);
  if ((data.counts?.events || 0) > 0 && (data.counts?.matches || 0) === 0 && (data.counts?.teams || 0) === 0) {
    return (
      <div className="backend-data-banner">
        <Icon name="info" size={13}/>
        <span>Event catalog loaded. Match and team details are missing; run Settings / Resync now to hydrate event details.</span>
      </div>
    );
  }
  if (total > 0) {
    return (
      <div className="backend-data-banner">
        <Icon name="check" size={13}/>
        <span>
          Backend loaded {data.counts.events || 0} events, {data.counts.matches || 0} matches, {data.counts.teams || 0} teams
          {data.lastLoadedAt ? ` at ${data.lastLoadedAt}` : ""}.
        </span>
      </div>
    );
  }
  return (
    <div className="backend-data-banner">
      <Icon name="info" size={13}/>
      <span>Connected to the backend. No real events, jobs, calibrations, or watch bots have been synced yet.</span>
    </div>
  );
}

function useSyncStatus() {
  const [status, setStatus] = React.useState({ loading: true, stale: true, stale_reason: "Checking server freshness" });
  const previousRevision = React.useRef(null);
  const previousPull = React.useRef(null);

  React.useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const res = await fetch("/api/sync/status");
        if (!res.ok) throw new Error(`sync status ${res.status}`);
        const next = await res.json();
        if (cancelled) return;
        setStatus({ ...next, loading: false, reachable: true });
        const revisionChanged = previousRevision.current != null && next.cloud_revision > previousRevision.current;
        const pullChanged = previousPull.current && next.last_pull_at && next.last_pull_at !== previousPull.current;
        if (revisionChanged || pullChanged) {
          toast.success("Pulled fresh server data", {
            description: `Cloud revision ${next.cloud_revision}`,
          });
          requestBackendSnapshotRefresh();
        }
        previousRevision.current = next.cloud_revision;
        previousPull.current = next.last_pull_at;
      } catch (error) {
        if (!cancelled) {
          setStatus((prev) => ({
            ...prev,
            loading: false,
            reachable: false,
            stale: true,
            stale_reason: "Cannot reach local backend or sync status",
            last_error: error instanceof Error ? error.message : String(error),
          }));
        }
      }
    };
    check();
    const id = window.setInterval(check, 30000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  return status;
}

function SyncFreshnessBanner({ status }) {
  if (status.loading || !status.stale) return null;
  return (
    <div className="freshness-warning">
      <Icon name="warn" size={13}/>
      <span>{status.stale_reason || "Local data may be behind the server"}</span>
      {status.pending_local_changes > 0 && (
        <span className="mono">{status.pending_local_changes} queued local change{status.pending_local_changes === 1 ? "" : "s"}</span>
      )}
    </div>
  );
}

function renderView(route, navigate, homeVariant, setHomeVariant, dataVersion = 0) {
  switch (route.view) {
    case "home":         return <HomeView navigate={navigate} variant={homeVariant} onVariantChange={setHomeVariant} dataVersion={dataVersion}/>;
    case "events":       return <EventsView navigate={navigate} dataVersion={dataVersion}/>;
    case "event":        return <EventDetailView id={route.id} navigate={navigate} dataVersion={dataVersion}/>;
    case "matches":      return <MatchesView navigate={navigate} dataVersion={dataVersion}/>;
    case "match":        return <MatchDetailView id={route.id} route={route} navigate={navigate} dataVersion={dataVersion}/>;
    case "teams":        return <TeamsView navigate={navigate} dataVersion={dataVersion}/>;
    case "team":         return <TeamDetailView id={route.id} navigate={navigate} dataVersion={dataVersion}/>;
    case "jobs":         return <JobsView navigate={navigate} route={route} dataVersion={dataVersion}/>;
    case "job":          return <JobDetailView id={route.id} navigate={navigate} dataVersion={dataVersion}/>;
    case "player":       return <PlayerView id={route.id} route={route} navigate={navigate} dataVersion={dataVersion}/>;
    case "tracking":     return <TrackingView id={route.id} navigate={navigate} dataVersion={dataVersion}/>;
    case "strategy":     return <StrategyView id={route.id} navigate={navigate} dataVersion={dataVersion}/>;
    case "calibrations": return <CalibrationsView navigate={navigate} dataVersion={dataVersion}/>;
    case "calibration":  return <CalibrationEditorView id={route.id} navigate={navigate} dataVersion={dataVersion}/>;
    case "heatmap":      return <HeatmapView navigate={navigate} route={route} dataVersion={dataVersion}/>;
    case "settings":     return <SettingsView dataVersion={dataVersion}/>;
    default:             return <Empty title="Unknown view"/>;
  }
}

// ─── Sidebar ─────────────────────────────────────────────────
function Sidebar({ route, navigate, backendData, syncStatus }) {
  const liveEvent = EVENTS.find(e => e.status === "live");
  const activeJobs = JOBS.filter(isActiveJob).length;
  const backendReachable = !!backendData?.loaded && !backendData?.error;
  const backendLabel = backendData?.refreshing
    ? "backend refreshing"
    : backendReachable
      ? "backend connected"
      : backendData?.loading
        ? "backend checking"
        : "backend offline";
  const backendTitle = backendReachable
    ? `Loaded snapshot${backendData.lastLoadedAt ? ` at ${backendData.lastLoadedAt}` : ""}`
    : backendData?.error || "Backend snapshot has not loaded yet";
  const cacheLabel = backendReachable
    ? `${backendData.counts?.events || 0} events cached`
    : "cache unavailable";
  const syncReachable = syncStatus?.reachable === true;
  const syncLabel = syncStatus?.loading
    ? "sync checking"
    : syncReachable
      ? syncStatus.stale
        ? "sync stale"
        : "sync current"
      : "sync offline";
  const syncTitle = syncStatus?.last_error || syncStatus?.stale_reason || "Sync status is current";
  const nav = [
    { id: "home",         icon: "home",      label: "Home",         match: r => r.view === "home" },
    { id: "events",       icon: "events",    label: "Events",       count: EVENTS.length, match: r => r.view === "events" || r.view === "event" },
    { id: "matches",      icon: "match",     label: "Matches",      count: MATCHES.filter(m=>m.played).length, match: r => r.view === "matches" || r.view === "match" },
    { id: "teams",        icon: "team",      label: "Teams",        count: TEAMS.length, match: r => r.view === "teams" || r.view === "team" },
  ];
  const pipeline = [
    { id: "jobs",         icon: "job",       label: "Jobs",         dot: activeJobs > 0, count: activeJobs || undefined,
      match: r => r.view === "jobs" || r.view === "job" },
    { id: "calibrations", icon: "calibrate", label: "Calibrations", count: CALIBRATIONS.filter(c=>!c.draft).length,
      match: r => r.view === "calibrations" || r.view === "calibration" },
    { id: "player",       icon: "play",      label: "Player",       match: r => r.view === "player" },
    { id: "tracking",     icon: "topdown",   label: "Top-down",     match: r => r.view === "tracking" },
    { id: "strategy",     icon: "flag",      label: "Strategy",     match: r => r.view === "strategy" },
    { id: "heatmap",      icon: "heatmap",   label: "Heatmap",      match: r => r.view === "heatmap" },
  ];
  const sys = [
    { id: "settings",     icon: "settings",  label: "Settings",     match: r => r.view === "settings" },
  ];

  const renderItem = (item) => (
    <div key={item.id}
         className={`nav-item ${item.match(route) ? "active" : ""}`}
         onClick={() => navigate({ view: item.id })}>
      <Icon name={item.icon} size={14} className="ico"/>
      <span>{item.label}</span>
      {item.dot ? <span className="dot"/> : (item.count != null && <span className="count">{item.count}</span>)}
    </div>
  );

  return (
    <aside className="rail">
      <div className="brand">
        <Icon name="cmd" size={16} />
      </div>

      {/* Active event banner */}
      {liveEvent && (
        <div style={{ margin: 10, padding: "8px 10px", borderRadius: 6,
                      border: "1px solid var(--border)", background: "var(--panel)",
                      cursor: "default" }}
             onClick={() => navigate({ view: "event", id: liveEvent.id })}>
          <div className="row" style={{ gap: 6 }}>
            <Pill kind="err"><span className="pd" style={{ animation: "pulse 1.4s ease-in-out infinite" }}/>live</Pill>
            <span className="mono" style={{ fontSize: 11, color: "var(--text-3)" }}>{liveEvent.code}</span>
          </div>
          <div style={{ fontSize: 12, color: "var(--text)", marginTop: 4, fontWeight: 500 }}>
            {liveEvent.name}
          </div>
          <div className="muted mono" style={{ fontSize: 10.5, marginTop: 2 }}>
            {liveEvent.matches_played}/{liveEvent.matches_total} matches · {liveEvent.tracked} tracked
          </div>
          <div style={{ height: 3, background: "var(--panel-2)", borderRadius: 2, marginTop: 6, overflow: "hidden" }}>
            <div style={{ height: "100%", width: `${liveEvent.matches_played/liveEvent.matches_total*100}%`, background: "var(--accent)" }}/>
          </div>
        </div>
      )}

      <div className="rail-section">
        <div className="hd"><span>Library</span></div>
        {nav.map(renderItem)}
      </div>

      <div className="rail-section">
        <div className="hd"><span>Pipeline</span></div>
        {pipeline.map(renderItem)}
      </div>

      <div className="rail-spacer"/>

      <div className="rail-section">
        {sys.map(renderItem)}
      </div>

      <div className="rail-foot">
        <div className={`pill ${backendReachable ? "ok" : backendData?.loading || backendData?.refreshing ? "" : "err"}`} title={backendTitle}>
          <span className="pdot"/> {backendLabel}
        </div>
        <div className="pill mono" title="Counts come from the latest backend snapshot">{cacheLabel}</div>
        <div className={`pill mono ${syncReachable ? (syncStatus?.stale ? "warn" : "ok") : syncStatus?.loading ? "" : "err"}`} title={syncTitle}>
          {syncLabel}
        </div>
      </div>
    </aside>
  );
}

// ─── Topbar ──────────────────────────────────────────────────
function Topbar({ route, navigate, onOpenCmd, onRefresh, refreshing = false }) {
  const crumbs = buildCrumbs(route, navigate);
  return (
    <div className="topbar">
      <CrumbBar crumbs={crumbs}/>
      <div className="search" onClick={onOpenCmd}>
        <Icon name="search" size={13}/>
        <input placeholder="Search teams, matches, events, jobs…" readOnly/>
        <span className="kbd">⌘K</span>
      </div>
      <div className="top-actions">
        <button className="icon-btn" title={refreshing ? "Refreshing" : "Refresh"} onClick={onRefresh} disabled={refreshing}>
          <Icon name={refreshing ? "spinner" : "reload"} size={13}/>
        </button>
        <button className="btn" onClick={() => navigate({ view: "jobs", new: true })}>
          <Icon name="plus" size={12}/> New job
        </button>
      </div>
    </div>
  );
}

function buildCrumbs(route, navigate) {
  const v = route.view;
  const map = {
    home: [{ label: "Home" }],
    events: [{ label: "Events" }],
    event: [
      { label: "Events", onClick: () => navigate({ view: "events" }) },
      { label: getEvent(route.id)?.code || "Event" },
    ],
    matches: [{ label: "Matches" }],
    match: (() => {
      const m = getMatch(route.id);
      const ev = getEvent(m?.event_id);
      return [
        { label: "Events", onClick: () => navigate({ view: "events" }) },
        { label: ev?.code, onClick: () => navigate({ view: "event", id: ev?.id }) },
        { label: m?.label || "Match" },
      ];
    })(),
    teams: [{ label: "Teams" }],
    team: [
      { label: "Teams", onClick: () => navigate({ view: "teams" }) },
      { label: `${route.id} — ${getTeam(route.id)?.name || ""}` },
    ],
    jobs: [{ label: "Jobs" }],
    job: [
      { label: "Jobs", onClick: () => navigate({ view: "jobs" }) },
      { label: route.id },
    ],
    player: [{ label: "Player" }],
    tracking: [{ label: "Top-down" }],
    calibrations: [{ label: "Calibrations" }],
    calibration: [
      { label: "Calibrations", onClick: () => navigate({ view: "calibrations" }) },
      { label: route.id === "new" ? "New" : route.id },
    ],
    heatmap: [{ label: "Heatmap" }],
    settings: [{ label: "Settings" }],
  };
  return map[v] || [{ label: v }];
}

// ─── Command palette ─────────────────────────────────────────
function CommandPalette({ onClose, navigate }) {
  const [q, setQ] = React.useState("");
  const [idx, setIdx] = React.useState(0);
  const results = React.useMemo(() => {
    const items = [];
    // matches
    if (q && /^q?\d+$/i.test(q.replace(/\s/g, ""))) {
      const n = q.match(/\d+/)?.[0];
      MATCHES.filter(m => String(m.number).startsWith(n)).slice(0, 6).forEach(m => {
        items.push({ kind: "match", id: m.id, primary: `${getEvent(m.event_id)?.code} · ${m.label}`,
                     secondary: `R: ${m.red.join(",")} · B: ${m.blue.join(",")}`, route: { view: "match", id: m.id }});
      });
    }
    // teams by number
    TEAMS.filter(t => !q || String(t.num).startsWith(q.replace(/\D/g,"")) || t.name.toLowerCase().includes(q.toLowerCase()))
         .slice(0, 6).forEach(t => {
      items.push({ kind: "team", id: t.num, primary: `${t.num} — ${t.name}`, secondary: t.city,
                   route: { view: "team", id: t.num }});
    });
    // events
    EVENTS.filter(e => !q || e.name.toLowerCase().includes(q.toLowerCase()) || e.code.toLowerCase().includes(q.toLowerCase()))
          .slice(0, 4).forEach(e => {
      items.push({ kind: "event", id: e.id, primary: `${e.code} — ${e.name}`, secondary: e.start,
                   route: { view: "event", id: e.id }});
    });
    // jobs
    JOBS.filter(j => !q || j.id.includes(q) || j.filename.toLowerCase().includes(q.toLowerCase()))
        .slice(0, 4).forEach(j => {
      items.push({ kind: "job", id: j.id, primary: `${j.id} · ${j.filename}`, secondary: j.status,
                   route: { view: "job", id: j.id }});
    });
    // nav shortcuts
    [
      { label: "Go to Home",         route: { view: "home" } },
      { label: "Go to Jobs",         route: { view: "jobs" } },
      { label: "Go to Calibrations", route: { view: "calibrations" } },
      { label: "Go to Heatmap",      route: { view: "heatmap" } },
      { label: "Go to Settings",     route: { view: "settings" } },
      { label: "New job",            route: { view: "jobs", new: true } },
    ].filter(c => !q || c.label.toLowerCase().includes(q.toLowerCase()))
     .forEach(c => items.push({ kind: "cmd", primary: c.label, route: c.route }));
    return items;
  }, [q]);

  const exec = (it) => { navigate(it.route); onClose(); };

  return (
    <div style={{
      position: "fixed", inset: 0, background: "oklch(0 0 0 / 0.55)", zIndex: 100,
      display: "flex", alignItems: "flex-start", justifyContent: "center", paddingTop: 80,
    }} onClick={onClose}>
      <div onClick={e=>e.stopPropagation()} style={{
        width: 600, background: "var(--panel)", border: "1px solid var(--border)",
        borderRadius: 10, boxShadow: "var(--shadow-2)", overflow: "hidden",
      }}>
        <div className="row" style={{ padding: "12px 14px", borderBottom: "1px solid var(--border)", gap: 10 }}>
          <Icon name="search" size={14}/>
          <input className="input" autoFocus
                 placeholder="Search teams, matches, events, jobs… or type a command"
                 style={{ flex: 1, border: 0, padding: 0, height: 24, background: "transparent" }}
                 value={q} onChange={e=>{ setQ(e.target.value); setIdx(0); }}
                 onKeyDown={e => {
                   if (e.key === "ArrowDown") { setIdx(i => Math.min(results.length-1, i+1)); e.preventDefault(); }
                   else if (e.key === "ArrowUp") { setIdx(i => Math.max(0, i-1)); e.preventDefault(); }
                   else if (e.key === "Enter") { results[idx] && exec(results[idx]); e.preventDefault(); }
                 }}/>
          <span className="kbd">esc</span>
        </div>
        <div style={{ maxHeight: 380, overflow: "auto" }}>
          {results.length === 0 && <Empty title="No results" sub="Try a team number or match key"/>}
          {results.map((it, i) => (
            <div key={i}
                 onClick={()=>exec(it)}
                 onMouseEnter={()=>setIdx(i)}
                 className="row"
                 style={{
                   padding: "8px 14px", gap: 10, cursor: "default",
                   background: i === idx ? "var(--hover)" : "transparent",
                 }}>
              <span className="mono" style={{
                fontSize: 10, padding: "1px 6px", borderRadius: 3, border: "1px solid var(--border)",
                color: "var(--text-3)", minWidth: 38, textAlign: "center", textTransform: "uppercase",
              }}>{it.kind}</span>
              <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis" }}>{it.primary}</span>
              <span className="muted" style={{ fontSize: 11 }}>{it.secondary}</span>
              {i === idx && <Icon name="arrow_r" size={12}/>}
            </div>
          ))}
        </div>
        <div className="row" style={{
          padding: "6px 14px", borderTop: "1px solid var(--border)",
          background: "var(--bg-2)", fontSize: 11, color: "var(--text-3)", gap: 16,
        }}>
          <span><span className="kbd">↑↓</span> navigate</span>
          <span><span className="kbd">↵</span> open</span>
          <span><span className="kbd">esc</span> dismiss</span>
          <span className="grow"/>
          <span className="mono">{results.length} results</span>
        </div>
      </div>
    </div>
  );
}

// pulse keyframe for the live dot
const pulseStyle = document.createElement("style");
pulseStyle.textContent = `
  @keyframes pulse { 0%,100% { opacity: 1 } 50% { opacity: 0.35 } }
`;
document.head.appendChild(pulseStyle);



export default App;
