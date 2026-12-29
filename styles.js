export const CSS = `
  .la-root, .la-root * { box-sizing: border-box; }
  .la-root { position: fixed; inset: 0; display: flex; flex-direction: column; overflow: hidden;
    color: var(--text); background: var(--bg); font-family: var(--font); font-size: 15px; }
  .la-root button { font: inherit; color: inherit; cursor: pointer; }
  .la-root button:disabled { opacity: .45; cursor: default; }
  .la-root :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .la-page { flex: 1; min-height: 0; overflow-y: auto; padding: 12px 16px 24px; }
  .la-page > * { max-width: 1080px; margin-inline: auto; }
  .la-foot { flex: none; padding: 10px 16px calc(12px + var(--mobius-safe-bottom, 0px)); }
  .la-go { width: 100%; max-width: 520px; min-height: 52px; margin: 0 auto; display: flex; align-items: center; justify-content: center; gap: 8px;
    border: 0; border-radius: 16px; font-weight: 600 !important; font-size: 16px !important; color: var(--accent-fg, #fff) !important; background: var(--accent); }
  .la-go svg, .la-icon svg, .la-ask svg, .la-more svg { width: 20px; height: 20px; flex: none; }
  .la-icon { min-width: 44px; height: 44px; display: grid; place-items: center; border: 0; border-radius: 12px; background: transparent; }
  .la-error { color: var(--danger, #d44); font-size: 14px; text-align: center; }
  .la-send { margin: 0; color: var(--muted); font-size: 13px; line-height: 1.5; }
  .la-ask + .la-send { margin-top: -6px; text-align: center; }

  .la-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(152px, 1fr)); grid-auto-flow: dense; gap: 18px 12px; }
  .la-tile { min-width: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; text-align: left; border: 0; background: transparent; }
  .la-tile[data-kind="scene"] { grid-column: span 2; }
  .la-tile[data-kind="scene"] .la-art { aspect-ratio: 16 / 9; }
  .la-tile[data-kind="scene"] img { object-fit: cover; padding: 0; }
  .la-tile b { width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; font-weight: 600; }
  .la-art { position: relative; width: 100%; aspect-ratio: 1; display: grid; place-items: center; overflow: hidden; border-radius: 18px; background: var(--surface-2); }
  .la-art img { width: 100%; height: 100%; min-height: 0; padding: 8%; object-fit: contain; image-rendering: pixelated; }
  .la-art em { position: absolute; left: 8px; bottom: 8px; max-width: calc(100% - 16px); padding: 5px 10px; border-radius: 99px; font-style: normal; font-size: 12px; background: var(--surface); }
  .la-art em[data-alone="true"] { position: static; padding: 12px; font-size: 14px; text-align: center; color: var(--muted); background: none; }
  .la-layer, .la-tiled { position: absolute; inset: 0; image-rendering: pixelated; }
  .la-layer { width: 200%; right: auto; background-size: 50% 100%; animation: la-scroll linear infinite; }
  @keyframes la-scroll { to { transform: translateX(-50%); } }

  .la-new { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  .la-new .la-page { width: 100%; max-width: 552px; margin-inline: auto; display: flex; flex-direction: column; gap: 18px; }
  .la-new .la-page > * { margin-inline: 0; flex: none; }
  .la-new .la-icon { align-self: flex-start; margin: -4px 0 -10px -10px; }
  .la-kinds { display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; }
  .la-kinds button { min-width: 0; padding: 0; display: grid; gap: 6px; justify-items: center; border: 0; background: transparent; font-size: 12px; color: var(--muted); }
  .la-kinds img { width: 100%; aspect-ratio: 1; object-fit: cover; border: 2px solid transparent; border-radius: 16px; background: var(--surface-2); image-rendering: pixelated; }
  .la-kinds button[aria-pressed="true"] { color: var(--text); font-weight: 600; }
  .la-kinds button[aria-pressed="true"] img { border-color: var(--accent); }
  .la-root textarea { width: 100%; padding: 14px 16px; resize: none; border: 1px solid var(--border); border-radius: 18px; color: var(--text); background: var(--surface);
    font: inherit; font-size: 16px; line-height: 1.45; field-sizing: content; }
  .la-new textarea { min-height: 112px; max-height: 40vh; }
  .la-root textarea:focus-visible { outline: 0; border-color: var(--accent); }
  .la-pick { margin: 0; padding: 0; border: 0; display: flex; flex-wrap: wrap; gap: 8px; }
  .la-pick legend, .la-like { padding: 0 0 8px; font-size: 13px; color: var(--muted); }
  .la-pick button, .la-clips button { min-height: 44px; padding: 0 16px; border: 0; border-radius: 99px; background: var(--surface-2); }
  .la-pick button[aria-pressed="true"], .la-clips button[aria-pressed="true"] { color: var(--bg); background: var(--text); font-weight: 600; }
  .la-more { min-height: 44px; padding: 0; display: flex; align-items: center; justify-content: space-between; gap: 12px; text-align: left; border: 0; background: transparent; }
  .la-more[aria-expanded="true"] svg { transform: rotate(180deg); }
  .la-options { display: grid; gap: 18px; }
  .la-like { display: grid; gap: 8px; }
  .la-like select { width: 100%; min-height: 48px; padding: 0 14px; border: 1px solid var(--border); border-radius: 14px; font: inherit; font-size: 16px; color: var(--text); background: var(--surface); }

  .la-detail { width: 100%; max-width: 652px; margin-inline: auto; display: flex; flex-direction: column; gap: 14px; padding-top: 4px; padding-bottom: calc(24px + var(--mobius-safe-bottom, 0px)); }
  .la-detail > * { width: 100%; flex: none; }
  .la-detail header { display: flex; align-items: center; margin-inline: -10px; width: calc(100% + 20px); }
  .la-detail h1 { flex: 1; min-width: 0; margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 18px; }
  .la-remove { color: var(--muted) !important; }
  .la-remove[data-sure="true"] { padding: 0 12px; color: var(--danger, #d44) !important; font-weight: 600; }
  .la-detail .la-show { width: min(100%, 52vh); margin-inline: auto; }
  .la-detail .la-show[data-kind="scene"] { width: 100%; }
  .la-show[data-kind="scene"] img { padding: 0; }
  .la-clips { display: flex; gap: 8px; margin-inline: -16px; width: calc(100% + 32px); padding: 2px 16px; overflow-x: auto; scrollbar-width: none; }
  .la-clips button { flex: none; }
  .la-clips button:first-child { margin-left: auto; } .la-clips button:last-child { margin-right: auto; }
  .la-clips button::first-letter { text-transform: uppercase; }
  .la-replace { margin-top: 12px; padding: 14px 16px; border-radius: 16px; border: 1px solid var(--danger, #d44);
    background: color-mix(in srgb, var(--danger, #d44) 10%, transparent); display: grid; gap: 10px; }
  .la-replace p { margin: 0; font-size: 14px; line-height: 1.45; }
  .la-replace-act { display: flex; gap: 10px; }
  .la-replace-act button { min-height: 40px; padding: 0 16px; border-radius: 12px; border: 1px solid var(--border); background: var(--surface); font-weight: 600; }
  .la-replace-act .la-danger { border: 0; color: var(--accent-fg, #fff); background: var(--danger, #d44); }

  .la-work { display: grid; gap: 4px; padding: 10px 0; text-align: center; }
  .la-work[data-alone="true"] { margin-top: 22vh; }
  .la-work b { font-size: 18px; } .la-work span { color: var(--muted); }
  .la-words { margin-block: 0; color: var(--muted); line-height: 1.5; text-align: center; }
  .la-ask { position: relative; }
  .la-ask textarea { display: block; min-height: 52px; max-height: 30vh; padding-right: 56px; }
  .la-ask button { position: absolute; right: 6px; bottom: 6px; width: 40px; height: 40px; display: grid; place-items: center; border: 0; border-radius: 99px; background: var(--surface-2); }
  .la-link { min-height: 44px; border: 0; background: transparent; color: var(--muted) !important; }
  .la-chat { flex: 1 1 320px !important; min-height: 320px; }
  @media (prefers-reduced-motion: reduce) { .la-layer { animation: none; } }
`
