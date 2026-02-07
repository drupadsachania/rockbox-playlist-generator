const API_BASE = "http://localhost:8000/api";

// UI Elements
const elStatsTotal = document.getElementById('stat-total');
const elStatsAnalyzed = document.getElementById('stat-analyzed');
const elProgressBar = document.getElementById('progress-bar');
const elStatus = document.getElementById('status-display');
const elOutput = document.getElementById('output-log');

const btnScan = document.getElementById('btn-scan');
const btnAnalyze = document.getElementById('btn-analyze');
const btnPropose = document.getElementById('btn-propose');
const btnApprove = document.getElementById('btn-approve');
const btnDeny = document.getElementById('btn-deny');

const inputPrompt = document.getElementById('prompt-input');
const inputSeed = document.getElementById('seed-input');
const inputPath = document.getElementById('scan-path');

const sectionPreview = document.getElementById('preview-section');
const tablePreview = document.querySelector('#preview-table tbody');
const intentSummary = document.getElementById('intent-summary');
const modalSuccess = document.getElementById('modal-success');

let currentPreviewTracks = [];

// Logging
function log(msg, type = 'system') {
    const p = document.createElement('p');
    p.classList.add(`${type}-msg`);
    p.textContent = type === 'system' ? `> ${msg}` : msg;
    elOutput.appendChild(p);
    elOutput.scrollTop = elOutput.scrollHeight;
}

// Fetch Stats
async function updateStats() {
    try {
        const resp = await fetch(`${API_BASE}/stats`);
        const data = await resp.json();

        elStatsTotal.textContent = data.total_tracks || 0;
        elStatsAnalyzed.textContent = data.analyzed_tracks || 0;

        const percent = data.percent_complete || 0;
        elProgressBar.style.width = `${percent}%`;

        if (data.status.is_scanning) {
            elStatus.textContent = "Scanning Metadata...";
            elStatus.className = "status-running";
        } else if (data.status.is_analyzing) {
            elStatus.textContent = "Analyzing Audio Features...";
            elStatus.className = "status-running";
        } else {
            elStatus.textContent = "System Idle";
            elStatus.className = "status-idle";
        }
    } catch (e) {
        console.error("Stats update failed", e);
    }
}

// Actions
btnScan.onclick = async () => {
    log(`Connecting to ${inputPath.value}...`);
    try {
        const resp = await fetch(`${API_BASE}/scan`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ directory: inputPath.value })
        });
        const data = await resp.json();
        log(data.message);
    } catch (e) {
        log(`Connection failed: ${e.message}`, 'error');
    }
};

btnAnalyze.onclick = async () => {
    log("Starting background analysis batch...");
    try {
        const resp = await fetch(`${API_BASE}/analyze`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ batch: 50 })
        });
        const data = await resp.json();
        log(data.message);
    } catch (e) {
        log(`Analysis failed: ${e.message}`, 'error');
    }
};

btnPropose.onclick = async () => {
    const prompt = inputPrompt.value.trim();
    if (!prompt) return;

    log("Interpreting intent...");
    btnPropose.disabled = true;
    btnPropose.textContent = "Thinking...";

    try {
        const resp = await fetch(`${API_BASE}/propose`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                prompt: prompt,
                seed: parseInt(inputSeed.value) || 42
            })
        });

        if (!resp.ok) throw new Error("Failed to generate proposal");

        const data = await resp.json();
        showPreview(data.intent, data.tracks);
        log(`Proposed ${data.tracks.length} tracks. Check preview.`, 'intent');
    } catch (e) {
        log(`Error: ${e.message}`, 'error');
    } finally {
        btnPropose.disabled = false;
        btnPropose.textContent = "Propose Playlist";
    }
};

function showPreview(intent, tracks) {
    currentPreviewTracks = tracks;
    tablePreview.innerHTML = "";
    intentSummary.innerHTML = "";

    // Show Intent
    Object.keys(intent).forEach(key => {
        if (intent[key] && key !== 'artist_focus') {
            const badge = document.createElement('span');
            badge.className = 'badge';
            badge.textContent = `${key}: ${JSON.stringify(intent[key])}`;
            intentSummary.appendChild(badge);
        }
    });

    // Populate Table
    tracks.forEach(t => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${t.title}</td>
            <td>${t.artist}</td>
            <td>${t.year || '-'}</td>
            <td>${Math.round(t.bpm) || '-'}</td>
        `;
        tablePreview.appendChild(tr);
    });

    sectionPreview.classList.remove('hidden');
    sectionPreview.scrollIntoView({ behavior: 'smooth' });
}

btnDeny.onclick = () => {
    log("Playlist rejected.");
    sectionPreview.classList.add('hidden');
    currentPreviewTracks = [];
};

btnApprove.onclick = async () => {
    const filename = `playlist_${Date.now()}.m3u8`;
    log(`Exporting to ${filename}...`);

    try {
        const resp = await fetch(`${API_BASE}/export`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                track_paths: currentPreviewTracks.map(t => t.path),
                output_path: filename
            })
        });

        if (!resp.ok) throw new Error("Export failed");

        const data = await resp.json();
        document.getElementById('export-msg').textContent = `Saved to: ${data.file}`;
        modalSuccess.classList.remove('hidden');
        sectionPreview.classList.add('hidden');
    } catch (e) {
        log(`Export failed: ${e.message}`, 'error');
    }
};

function closeModal() {
    modalSuccess.classList.add('hidden');
}

// Polling
setInterval(updateStats, 2000);
updateStats();
log("UI Connected. Start by selecting your Music directory.");
