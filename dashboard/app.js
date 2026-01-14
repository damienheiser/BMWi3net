/**
 * BMW i3 Diagnostics Dashboard - JavaScript Application
 */

// State management
const state = {
    connected: false,
    host: '100.99.99.99',
    ecus: {},
    selectedEcu: null,
    dids: {},
    codingParams: {},
    logs: [],
    canMessages: [],
    charts: {},
    pollInterval: null
};

// API base URL
const API_BASE = '';

// Utility functions
const formatHex = (num, digits = 2) => '0x' + num.toString(16).toUpperCase().padStart(digits, '0');
const formatBytes = (bytes) => Array.from(bytes).map(b => b.toString(16).padStart(2, '0').toUpperCase()).join(' ');

// API helpers
async function apiGet(endpoint) {
    const response = await fetch(`${API_BASE}/api/${endpoint}`);
    return response.json();
}

async function apiPost(endpoint, data = {}) {
    const response = await fetch(`${API_BASE}/api/${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    });
    return response.json();
}

// Connection management
async function connect() {
    const host = document.getElementById('nbt-host').value;
    const result = await apiPost('connect', { host });

    if (result.success) {
        state.connected = true;
        state.host = host;
        updateConnectionStatus(true);
        startPolling();
        await enumerateEcus();
    } else {
        alert('Connection failed');
    }
}

async function disconnect() {
    await apiPost('disconnect');
    state.connected = false;
    stopPolling();
    updateConnectionStatus(false);
}

function updateConnectionStatus(connected) {
    const statusDot = document.querySelector('.status-dot');
    const statusText = document.querySelector('.status-text');

    if (connected) {
        statusDot.classList.add('connected');
        statusDot.classList.remove('disconnected');
        statusText.textContent = `Connected to ${state.host}`;
    } else {
        statusDot.classList.remove('connected');
        statusDot.classList.add('disconnected');
        statusText.textContent = 'Disconnected';
    }
}

// Polling
function startPolling() {
    if (state.pollInterval) return;

    state.pollInterval = setInterval(async () => {
        await updateTelemetry();
    }, 1000);
}

function stopPolling() {
    if (state.pollInterval) {
        clearInterval(state.pollInterval);
        state.pollInterval = null;
    }
}

async function updateTelemetry() {
    try {
        const status = await apiGet('status');
        updateDashboard(status.telemetry || {});
        updateTimestamp();
    } catch (e) {
        console.error('Telemetry update failed:', e);
    }
}

function updateDashboard(data) {
    // Update battery stats
    if (data.soc !== undefined) {
        document.getElementById('soc-value').textContent = data.soc.toFixed(1);
    }
    if (data.pack_voltage !== undefined) {
        document.getElementById('pack-voltage').textContent = data.pack_voltage.toFixed(1) + ' V';
    }
    if (data.pack_current !== undefined) {
        document.getElementById('pack-current').textContent = data.pack_current.toFixed(1) + ' A';
    }
    if (data.pack_power !== undefined) {
        document.getElementById('pack-power').textContent = data.pack_power.toFixed(1) + ' kW';
    }
    if (data.soh !== undefined) {
        document.getElementById('soh').textContent = data.soh.toFixed(0) + ' %';
    }

    // Update vehicle stats
    if (data.speed !== undefined) {
        document.getElementById('speed').textContent = Math.round(data.speed);
    }
    if (data.odometer !== undefined) {
        document.getElementById('odometer').textContent = Math.round(data.odometer).toLocaleString() + ' km';
    }
    if (data.range !== undefined) {
        document.getElementById('range').textContent = Math.round(data.range) + ' km';
    }
    if (data.ambient_temp !== undefined) {
        document.getElementById('ambient-temp').textContent = data.ambient_temp.toFixed(1) + ' C';
    }

    // Update REX stats
    if (data.rex_status !== undefined) {
        const indicator = document.getElementById('rex-indicator');
        const statusText = document.getElementById('rex-status');
        const statuses = ['OFF', 'STARTING', 'RUNNING', 'STOPPING', 'ERROR'];
        statusText.textContent = statuses[data.rex_status] || 'UNKNOWN';
        indicator.classList.toggle('running', data.rex_status === 2);
    }
    if (data.rex_rpm !== undefined) {
        document.getElementById('rex-rpm').textContent = data.rex_rpm;
    }
    if (data.rex_power !== undefined) {
        document.getElementById('rex-power').textContent = data.rex_power.toFixed(1) + ' kW';
    }
    if (data.fuel_level !== undefined) {
        document.getElementById('fuel-level').textContent = data.fuel_level.toFixed(0) + ' %';
    }
    if (data.rex_coolant !== undefined) {
        document.getElementById('rex-coolant').textContent = data.rex_coolant.toFixed(0) + ' C';
    }

    // Update cell stats
    if (data.cell_voltage_min !== undefined) {
        document.getElementById('cell-v-min').textContent = data.cell_voltage_min.toFixed(3);
    }
    if (data.cell_voltage_max !== undefined) {
        document.getElementById('cell-v-max').textContent = data.cell_voltage_max.toFixed(3);
    }
    if (data.cell_temp_min !== undefined) {
        document.getElementById('cell-t-min').textContent = data.cell_temp_min.toFixed(1);
    }
    if (data.cell_temp_max !== undefined) {
        document.getElementById('cell-t-max').textContent = data.cell_temp_max.toFixed(1);
    }
    if (data.cell_voltage_delta !== undefined) {
        document.getElementById('cell-delta').textContent = (data.cell_voltage_delta * 1000).toFixed(0) + ' mV';
    }
}

function updateTimestamp() {
    const now = new Date();
    document.getElementById('timestamp').textContent = now.toLocaleTimeString();
    document.getElementById('last-update').textContent = `Last update: ${now.toLocaleTimeString()}`;
}

// ECU Management
async function enumerateEcus() {
    const result = await apiPost('ecus/enumerate');

    if (result.ecus) {
        state.ecus = result.ecus;
        updateEcuGrid();
        updateEcuList();
        document.getElementById('ecu-count').textContent = `${Object.keys(result.ecus).length} ECUs discovered`;
    }
}

function updateEcuGrid() {
    const grid = document.getElementById('ecu-grid');
    grid.innerHTML = '';

    const knownEcus = {
        0x00: 'BDC', 0x07: 'SME', 0x10: 'ZGW', 0x12: 'EME',
        0x11: 'DME', 0x08: 'VCM', 0x13: 'IHKA', 0x28: 'KOMBI',
        0x40: 'NBT', 0x60: 'ICM'
    };

    for (const [addr, name] of Object.entries(knownEcus)) {
        const item = document.createElement('div');
        item.className = 'ecu-item';
        item.textContent = name;

        if (state.ecus[parseInt(addr)]) {
            item.classList.add('active');
        }

        grid.appendChild(item);
    }
}

function updateEcuList() {
    const list = document.getElementById('ecu-list');
    list.innerHTML = '';

    for (const [addr, ecu] of Object.entries(state.ecus)) {
        const card = document.createElement('div');
        card.className = 'ecu-card';
        card.innerHTML = `
            <div class="ecu-address">${ecu.address}</div>
            <div class="ecu-name">${ecu.name}</div>
        `;
        card.onclick = () => selectEcu(parseInt(addr));
        list.appendChild(card);
    }

    // Update ECU selects
    const ecuSelects = ['did-ecu-select', 'cal-ecu-select'];
    for (const selectId of ecuSelects) {
        const select = document.getElementById(selectId);
        if (select && selectId === 'did-ecu-select') {
            select.innerHTML = '<option value="">Select ECU</option>';
            for (const [addr, ecu] of Object.entries(state.ecus)) {
                const option = document.createElement('option');
                option.value = addr;
                option.textContent = `${ecu.address} - ${ecu.name}`;
                select.appendChild(option);
            }
        }
    }
}

async function selectEcu(address) {
    state.selectedEcu = address;

    // Update UI
    document.querySelectorAll('.ecu-card').forEach(card => {
        card.classList.remove('selected');
    });
    event.target.closest('.ecu-card').classList.add('selected');

    // Get ECU details
    const details = await apiGet(`ecus/${address}/info`);
    displayEcuDetails(details);
}

function displayEcuDetails(details) {
    const container = document.getElementById('ecu-details');
    container.innerHTML = `
        <h3>${details.name} (${details.address})</h3>

        <h4>Identification</h4>
        <table class="details-table">
            ${Object.entries(details.identification || {}).map(([key, value]) =>
                `<tr><td>${key}</td><td>${value}</td></tr>`
            ).join('')}
        </table>

        <h4>Available Sessions</h4>
        <p>${(details.sessions_available || []).join(', ') || 'None detected'}</p>

        <h4>Security Levels</h4>
        <p>${(details.security_levels || []).join(', ') || 'None detected'}</p>

        <div class="ecu-actions">
            <button class="btn" onclick="enterExtendedSession(${parseInt(details.address)})">Extended Session</button>
            <button class="btn" onclick="enterProgrammingSession(${parseInt(details.address)})">Programming Session</button>
            <button class="btn" onclick="requestSeed(${parseInt(details.address)})">Request Seed</button>
        </div>
    `;
}

async function enterExtendedSession(ecu) {
    const result = await apiPost(`session/${ecu}/extended`);
    alert(result.success ? 'Extended session entered' : 'Failed to enter extended session');
}

async function enterProgrammingSession(ecu) {
    const result = await apiPost(`session/${ecu}/programming`);
    alert(result.success ? 'Programming session entered' : 'Failed to enter programming session');
}

async function requestSeed(ecu) {
    const level = prompt('Security level (default 0x01):', '0x01');
    if (!level) return;

    const result = await apiPost(`security/${ecu}/request_seed`, {
        level: parseInt(level)
    });

    if (result.success) {
        alert(`Seed: ${result.seed}\nBytes: ${result.seed_bytes.join(', ')}`);
    } else {
        alert('Failed to get seed');
    }
}

// DID Browser
async function scanDids() {
    const ecu = document.getElementById('did-ecu-select').value;
    const start = parseInt(document.getElementById('did-range-start').value) || 0xDD00;
    const end = parseInt(document.getElementById('did-range-end').value) || 0xDDFF;

    if (!ecu) {
        alert('Please select an ECU');
        return;
    }

    const result = await apiPost('did/scan', { ecu: parseInt(ecu), start, end });

    if (result.dids) {
        state.dids = result.dids;
        displayDidCatalog(result.dids);
    }
}

function displayDidCatalog(dids) {
    const catalog = document.getElementById('did-catalog');
    catalog.innerHTML = '';

    for (const [did, data] of Object.entries(dids)) {
        const item = document.createElement('div');
        item.className = 'did-item';
        item.innerHTML = `
            <span class="did-id">${did}</span>
            <span class="did-value">${data.raw.substring(0, 16)}${data.raw.length > 16 ? '...' : ''}</span>
        `;
        item.onclick = () => displayDidDetails(did, data);
        catalog.appendChild(item);
    }
}

function displayDidDetails(did, data) {
    document.getElementById('did-value-hex').value = data.raw;
    document.getElementById('did-value-decoded').value = data.decoded || '';

    // Build byte editor
    const editor = document.getElementById('byte-editor');
    editor.innerHTML = '';

    const bytes = data.raw.match(/.{1,2}/g) || [];
    bytes.forEach((byte, i) => {
        const byteEl = document.createElement('div');
        byteEl.className = 'byte';
        byteEl.textContent = byte;
        byteEl.title = `Byte ${i}: ${parseInt(byte, 16)}`;
        editor.appendChild(byteEl);
    });
}

// Coding Parameters
async function loadCodingParams() {
    const params = await apiGet('coding/parameters');
    state.codingParams = params;
    displayCodingParams(params);
}

function displayCodingParams(params) {
    const accordion = document.getElementById('coding-accordion');
    accordion.innerHTML = '';

    for (const [ecuName, ecuParams] of Object.entries(params)) {
        const ecuDiv = document.createElement('div');
        ecuDiv.className = 'coding-ecu';

        ecuDiv.innerHTML = `
            <div class="coding-ecu-header" onclick="toggleCodingEcu(this)">
                <span>${ecuName}</span>
                <span>${Object.keys(ecuParams).length} parameters</span>
            </div>
            <div class="coding-params">
                ${Object.entries(ecuParams).map(([paramId, param]) => `
                    <div class="coding-param">
                        <div class="param-header">
                            <span class="param-name">${param.english_name}</span>
                            <span class="param-raw">${param.raw_name}</span>
                        </div>
                        <div class="param-description">${param.description}</div>
                        <div class="param-value">
                            ${param.enum_values ? `
                                <select class="select" id="param-${ecuName}-${paramId}">
                                    ${param.enum_values.map(v =>
                                        `<option value="${v.value}">${v.name} - ${v.description}</option>`
                                    ).join('')}
                                </select>
                            ` : `
                                <input type="text" class="input" id="param-${ecuName}-${paramId}"
                                    placeholder="${param.unit ? `Enter value (${param.unit})` : 'Enter value'}">
                            `}
                            <button class="btn btn-primary" onclick="writeCodingParam('${ecuName}', '${paramId}')">Apply</button>
                        </div>
                        ${param.warning ? `<div class="param-warning">${param.warning}</div>` : ''}
                    </div>
                `).join('')}
            </div>
        `;

        accordion.appendChild(ecuDiv);
    }
}

function toggleCodingEcu(header) {
    header.parentElement.classList.toggle('open');
}

async function writeCodingParam(ecuName, paramId) {
    const input = document.getElementById(`param-${ecuName}-${paramId}`);
    const value = input.value;

    if (confirm(`Write ${value} to ${ecuName}/${paramId}?`)) {
        const result = await apiPost(`coding/${ecuName}/${paramId}`, { value });

        if (result.success) {
            alert('Parameter written successfully');
        } else {
            alert(`Failed: ${result.error || 'Unknown error'}`);
        }
    }
}

// Calibration
async function readCalibration() {
    const ecuSelect = document.getElementById('cal-ecu-select');
    const ecu = parseInt(ecuSelect.value);

    const result = await apiGet(`calibration/${ecu}`);
    displayCalibration(result);
}

function displayCalibration(data) {
    const table = document.getElementById('cal-table');
    table.innerHTML = `
        <table>
            <thead>
                <tr>
                    <th>Parameter</th>
                    <th>DID</th>
                    <th>Raw Hex</th>
                    <th>Decoded</th>
                    <th>Unit</th>
                    <th>Action</th>
                </tr>
            </thead>
            <tbody>
                ${Object.entries(data.calibrations || {}).map(([paramId, cal]) => `
                    <tr>
                        <td>${cal.name}</td>
                        <td>${cal.did}</td>
                        <td>${cal.raw_hex}</td>
                        <td>${cal.decoded}</td>
                        <td>${cal.unit}</td>
                        <td>
                            ${cal.writable ?
                                `<button class="btn" onclick="editCalibration('${data.ecu}', '${cal.did}')">Edit</button>` :
                                '<span style="color: var(--text-muted)">Read Only</span>'
                            }
                        </td>
                    </tr>
                `).join('')}
            </tbody>
        </table>
    `;
}

async function exportSRecord() {
    const ecuSelect = document.getElementById('cal-ecu-select');
    const ecu = parseInt(ecuSelect.value);

    // Get all readable DIDs for this ECU
    const dids = [0x2001, 0x2002, 0x2003, 0x2004, 0xDD80, 0xDD81];

    const result = await apiPost('calibration/export/srecord', { ecu, dids });

    if (result.success) {
        // Download as file
        const blob = new Blob([result.srecord], { type: 'text/plain' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `calibration_${formatHex(ecu)}_${Date.now()}.s19`;
        a.click();
        URL.revokeObjectURL(url);
    }
}

// CAN Bus
let canMonitoring = false;

function startCanMonitor() {
    const iface = document.getElementById('can-interface').value;
    apiPost('can/monitor/start', { interface: iface });
    canMonitoring = true;
    document.getElementById('btn-can-start').disabled = true;
    document.getElementById('btn-can-stop').disabled = false;
}

function stopCanMonitor() {
    apiPost('can/monitor/stop');
    canMonitoring = false;
    document.getElementById('btn-can-start').disabled = false;
    document.getElementById('btn-can-stop').disabled = true;
}

function clearCanMessages() {
    state.canMessages = [];
    document.getElementById('can-messages').innerHTML = '';
}

async function injectCan() {
    const id = document.getElementById('inject-id').value;
    const data = document.getElementById('inject-data').value;
    const iface = document.getElementById('can-interface').value;

    const result = await apiPost('can/inject', {
        interface: iface,
        id: parseInt(id),
        data
    });

    if (result.success) {
        addLog('TX', 'CAN', `${id}: ${data}`);
    }
}

// Video
async function captureVideo() {
    const overlay = document.getElementById('video-overlay');
    overlay.textContent = 'Capturing...';

    const result = await apiGet('video/capture');

    if (result.success) {
        document.getElementById('video-display').src = result.image_url + '?' + Date.now();
        overlay.style.display = 'none';
    } else {
        overlay.textContent = 'Capture failed';
    }
}

// Logs
async function loadLogs() {
    const logs = await apiGet('logs/recent');
    state.logs = logs;
    displayLogs(logs);
}

function displayLogs(logs) {
    const container = document.getElementById('log-entries');
    container.innerHTML = '';

    for (const log of logs) {
        const entry = document.createElement('div');
        entry.className = `log-entry ${log.direction.toLowerCase()}`;
        if (log.error) entry.classList.add('error');

        entry.innerHTML = `
            <span class="log-time">${new Date(log.timestamp).toLocaleTimeString()}</span>
            <span class="log-dir">${log.direction}</span>
            <span class="log-ecu">${log.ecu_name}</span>
            <span class="log-data">${log.raw_hex}</span>
        `;

        container.appendChild(entry);
    }

    document.getElementById('log-count').textContent = `${logs.length} log entries`;
}

function addLog(direction, ecu, data) {
    const container = document.getElementById('log-entries');
    const entry = document.createElement('div');
    entry.className = `log-entry ${direction.toLowerCase()}`;
    entry.innerHTML = `
        <span class="log-time">${new Date().toLocaleTimeString()}</span>
        <span class="log-dir">${direction}</span>
        <span class="log-ecu">${ecu}</span>
        <span class="log-data">${data}</span>
    `;
    container.insertBefore(entry, container.firstChild);
}

// Tab Navigation
function initTabs() {
    document.querySelectorAll('.tab').forEach(tab => {
        tab.addEventListener('click', () => {
            // Update active tab
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            tab.classList.add('active');

            // Show corresponding content
            const tabId = tab.dataset.tab;
            document.querySelectorAll('.tab-content').forEach(content => {
                content.classList.remove('active');
            });
            document.getElementById(`tab-${tabId}`).classList.add('active');

            // Load data for tab
            onTabChange(tabId);
        });
    });
}

async function onTabChange(tabId) {
    switch (tabId) {
        case 'coding':
            if (Object.keys(state.codingParams).length === 0) {
                await loadCodingParams();
            }
            break;
        case 'logs':
            await loadLogs();
            break;
    }
}

// Modal
function showModal(title, message, onConfirm) {
    document.getElementById('modal-title').textContent = title;
    document.getElementById('modal-message').textContent = message;
    document.getElementById('confirm-modal').classList.add('active');

    document.getElementById('modal-confirm').onclick = () => {
        hideModal();
        onConfirm();
    };
}

function hideModal() {
    document.getElementById('confirm-modal').classList.remove('active');
}

// Charts
function initCharts() {
    const ctx = document.getElementById('power-chart');
    if (ctx) {
        state.charts.power = new Chart(ctx, {
            type: 'line',
            data: {
                labels: [],
                datasets: [{
                    label: 'Power (kW)',
                    data: [],
                    borderColor: '#0066B1',
                    backgroundColor: 'rgba(0, 102, 177, 0.1)',
                    fill: true,
                    tension: 0.4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        beginAtZero: true,
                        grid: { color: '#2d3748' }
                    },
                    x: {
                        grid: { display: false }
                    }
                },
                plugins: {
                    legend: { display: false }
                }
            }
        });
    }
}

// Event Listeners
document.addEventListener('DOMContentLoaded', () => {
    initTabs();
    initCharts();

    // Connection buttons
    document.getElementById('btn-connect').addEventListener('click', connect);

    // ECU Explorer
    document.getElementById('btn-enumerate-ecus').addEventListener('click', enumerateEcus);
    document.getElementById('btn-mass-seed').addEventListener('click', async () => {
        const result = await apiPost('security/mass_capture');
        alert(`Captured seeds from ${Object.keys(result.captured || {}).length} ECUs`);
    });

    // DID Browser
    document.getElementById('btn-scan-dids').addEventListener('click', scanDids);

    // Calibration
    document.getElementById('btn-read-cal').addEventListener('click', readCalibration);
    document.getElementById('btn-export-srecord').addEventListener('click', exportSRecord);
    document.getElementById('btn-backup-cal').addEventListener('click', async () => {
        const result = await apiPost('calibration/backup');
        alert(result.success ? `Backup created: ${result.backup_file}` : 'Backup failed');
    });

    // CAN Bus
    document.getElementById('btn-can-start').addEventListener('click', startCanMonitor);
    document.getElementById('btn-can-stop').addEventListener('click', stopCanMonitor);
    document.getElementById('btn-can-clear').addEventListener('click', clearCanMessages);
    document.getElementById('btn-can-inject').addEventListener('click', injectCan);

    // Video
    document.getElementById('btn-video-capture').addEventListener('click', captureVideo);
    document.getElementById('video-overlay').addEventListener('click', captureVideo);

    // Logs
    document.getElementById('btn-log-clear').addEventListener('click', () => {
        state.logs = [];
        document.getElementById('log-entries').innerHTML = '';
    });

    // Modal
    document.getElementById('modal-cancel').addEventListener('click', hideModal);

    // Search handlers
    document.getElementById('coding-search').addEventListener('input', (e) => {
        const query = e.target.value.toLowerCase();
        document.querySelectorAll('.coding-param').forEach(param => {
            const text = param.textContent.toLowerCase();
            param.style.display = text.includes(query) ? '' : 'none';
        });
    });

    document.getElementById('log-search').addEventListener('input', (e) => {
        const query = e.target.value.toLowerCase();
        document.querySelectorAll('.log-entry').forEach(entry => {
            const text = entry.textContent.toLowerCase();
            entry.style.display = text.includes(query) ? '' : 'none';
        });
    });

    // Log filter
    document.getElementById('log-filter').addEventListener('change', (e) => {
        const filter = e.target.value;
        document.querySelectorAll('.log-entry').forEach(entry => {
            if (filter === 'all') {
                entry.style.display = '';
            } else if (filter === 'tx') {
                entry.style.display = entry.classList.contains('tx') ? '' : 'none';
            } else if (filter === 'rx') {
                entry.style.display = entry.classList.contains('rx') ? '' : 'none';
            } else if (filter === 'errors') {
                entry.style.display = entry.classList.contains('error') ? '' : 'none';
            }
        });
    });

    // Update timestamp
    setInterval(() => {
        document.getElementById('timestamp').textContent = new Date().toLocaleTimeString();
    }, 1000);
});
