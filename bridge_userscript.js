// ==UserScript==
// @name         Scratch-mcp-cli Live Reload Bridge
// @namespace    https://github.com/
// @version      1.0.0
// @description  Auto-reloads TurboWarp editor whenever Scratch-mcp-cli saves an .sb3 file
// @match        https://turbowarp.org/*
// @grant        none
// ==/UserScript==

(function () {
    'use strict';
    const BRIDGE_URL = 'http://127.0.0.1:8765';
    let lastTs = 0;

    async function pollBridge() {
        try {
            const res = await fetch(`${BRIDGE_URL}/status`, { cache: 'no-store' });
            if (!res.ok) return;
            const info = await res.json();
            if (info.timestamp && info.timestamp > lastTs && info.filename) {
                lastTs = info.timestamp;
                const sb3Res = await fetch(`${BRIDGE_URL}/latest.sb3`, { cache: 'no-store' });
                const blob = await sb3Res.blob();
                const file = new File([blob], info.filename, { type: 'application/x.scratch.sb3' });
                const fileInput = document.querySelector('input[type="file"]');
                if (fileInput) {
                    const dt = new DataTransfer();
                    dt.items.add(file);
                    fileInput.files = dt.files;
                    fileInput.dispatchEvent(new Event('change', { bubbles: true }));
                    console.log('[Scratch-mcp-cli] Reloaded:', info.filename);
                }
            }
        } catch (e) {
            // Bridge server not active yet
        }
    }

    setInterval(pollBridge, 1500);
})();