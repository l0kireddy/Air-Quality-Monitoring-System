// Simple frontend to visualize 'air_quality' and send control commands to 'fog_control'.
// Uses Supabase JS (loaded from CDN) and Chart.js.

let supabase = null;
let chart = null;
let polling = null;
let predictionPolling = null;

function initChart() {
  const ctx = document.getElementById('aqChart').getContext('2d');
  const edgeLabelsPlugin = {
    id: 'edgeLabels',
    afterDraw: function(c) {
      const labels = window.chartAllLabels || [];
      if (!labels.length) return;
      const ctx = c.ctx;
      const area = c.chartArea;
      ctx.save();
      ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--muted') || '#94a3b8';
      ctx.font = '12px Inter, system-ui';
      ctx.textAlign = 'left';
      // draw first label at left under the chart
      ctx.fillText(labels[0], area.left + 2, area.bottom + 22);
      // draw last label at right under the chart
      ctx.textAlign = 'right';
      ctx.fillText(labels[labels.length - 1], area.right - 2, area.bottom + 22);
      ctx.restore();
    }
  };
  // create subtle vertical gradients for each dataset
  const gradLPG = ctx.createLinearGradient(0, 0, 0, 420);
  gradLPG.addColorStop(0, 'rgba(255,99,132,0.18)');
  gradLPG.addColorStop(1, 'rgba(255,99,132,0.02)');
  const gradMethane = ctx.createLinearGradient(0, 0, 0, 420);
  gradMethane.addColorStop(0, 'rgba(54,162,235,0.12)');
  gradMethane.addColorStop(1, 'rgba(54,162,235,0.02)');
  const gradPropane = ctx.createLinearGradient(0, 0, 0, 420);
  gradPropane.addColorStop(0, 'rgba(255,205,86,0.12)');
  gradPropane.addColorStop(1, 'rgba(255,205,86,0.02)');
  const gradAlcohol = ctx.createLinearGradient(0, 0, 0, 420);
  gradAlcohol.addColorStop(0, 'rgba(75,192,192,0.12)');
  gradAlcohol.addColorStop(1, 'rgba(75,192,192,0.02)');

  chart = new Chart(ctx, {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        { label: 'LPG', data: [], borderColor: '#ff6384', backgroundColor: gradLPG, fill: true, tension: 0.36, pointRadius: 3, borderWidth: 2, pointHoverRadius: 6 },
        { label: 'Methane', data: [], borderColor: '#36a2eb', backgroundColor: gradMethane, fill: true, tension: 0.36, pointRadius: 3, borderWidth: 2, pointHoverRadius: 6 },
        { label: 'Propane', data: [], borderColor: '#ffcd56', backgroundColor: gradPropane, fill: true, tension: 0.36, pointRadius: 3, borderWidth: 2, pointHoverRadius: 6 },
        { label: 'Alcohol', data: [], borderColor: '#4bc0c0', backgroundColor: gradAlcohol, fill: true, tension: 0.36, pointRadius: 3, borderWidth: 2, pointHoverRadius: 6 },
  // predicted datasets removed from chart (predictions shown in header only)
      ]
    },
    plugins: [edgeLabelsPlugin],
    options: {
      maintainAspectRatio: false,
      animation: { duration: 420, easing: 'easeOutQuart' },
      interaction: { mode: 'index', intersect: false },
      scales: {
        x: { display: true, grid: { color: 'rgba(255,255,255,0.02)' }, ticks: { display: false } },
        y: { beginAtZero: true, grid: { color: 'rgba(255,255,255,0.02)' } }
      },
      plugins: {
        legend: {
          position: 'top',
          labels: { usePointStyle: true, boxWidth: 12, padding: 16, font: { size: 12, weight: '600' }, color: '#cbd5e1' }
        },
        tooltip: {
          enabled: true,
          backgroundColor: 'rgba(10,12,20,0.95)',
          titleFont: { weight: '700' },
          bodyFont: { size: 13 },
          padding: 12,
          cornerRadius: 8
        }
      },
      elements: { point: { backgroundColor: '#0b1020', borderWidth: 2, hoverBorderWidth: 3 } }
    }
  });
}

async function fetchLatest() {
  if (!supabase) return;
  // fetch last 60 rows (one minute at 1 Hz)
  const { data, error } = await supabase
    .from('air_quality')
    .select('*')
    .order('timestamp', { ascending: false })
    .limit(60);
  if (error) {
    console.error(error);
  document.getElementById('header-status').innerText = 'Error fetching data: ' + error.message;
    return;
  }
  const rows = (data || []).slice().reverse();
  // full labels stored for edge rendering; default x ticks are hidden and we draw first/last below the chart
  const allLabels = rows.map(r => new Date(r.timestamp).toLocaleTimeString());
  chart.data.labels = allLabels;
  chart.data.datasets[0].data = rows.map(r => r.lpg);
  chart.data.datasets[1].data = rows.map(r => r.methane);
  chart.data.datasets[2].data = rows.map(r => r.propane);
  chart.data.datasets[3].data = rows.map(r => r.alcohol);
  chart.update('none');
  document.getElementById('header-status').innerText = `Last update: ${rows.length} rows`;

  // fetch latest prediction and render as dashed predicted points/line
  try {
    await fetchLatestPrediction(allLabels);
  } catch (e) {
    console.debug('fetchLatestPrediction error', e);
  }

  // keep chart width equal to container width (no horizontal scrolling) since we show only 60s
  try {
    const canvas = document.getElementById('aqChart');
    const wrapper = canvas.parentElement; // .chart-scroll
    const desiredWidth = wrapper.clientWidth;
    canvas.style.width = desiredWidth + 'px';
    // store labels globally for plugin to draw edges
    window.chartAllLabels = allLabels;
    chart.resize();
  } catch (e) {
    console.debug('resize error', e);
  }
}

async function connectWithConfig(url, key) {
  if (!url || !key) {
    console.error('Missing Supabase configuration');
  document.getElementById('header-status').innerText = 'No Supabase config found';
    return false;
  }
  try {
    supabase = window.supabase.createClient(url, key);
  document.getElementById('header-status').innerText = 'Connected';
    if (!chart) initChart();
    await fetchLatest();
    // try to open a realtime subscription; if it fails, fall back to polling
    const realtimeOk = await setupRealtime();
    if (!realtimeOk) {
      if (polling) clearInterval(polling);
      polling = setInterval(fetchLatest, 1000);
      // ensure predictions are polled as well when realtime isn't available
      if (predictionPolling) clearInterval(predictionPolling);
      predictionPolling = setInterval(() => fetchLatestPrediction(), 1000);
    } else {
      // realtime active; ensure polling is stopped
      if (polling) { clearInterval(polling); polling = null; }
      if (predictionPolling) { clearInterval(predictionPolling); predictionPolling = null; }
    }
    return true;
  } catch (err) {
    console.error('Failed to create supabase client', err);
  document.getElementById('header-status').innerText = 'Connection failed';
    return false;
  }
}

// handle a single newly inserted row object from Supabase
function handleNewRow(row) {
  try {
    // ensure chart and datasets exist
    if (!chart) return;
    const t = new Date(row.timestamp).toLocaleTimeString();
    // push new label and values
    chart.data.labels.push(t);
    chart.data.datasets[0].data.push(row.lpg);
    chart.data.datasets[1].data.push(row.methane);
    chart.data.datasets[2].data.push(row.propane);
    chart.data.datasets[3].data.push(row.alcohol);
    // trim to last 60
    while (chart.data.labels.length > 60) chart.data.labels.shift();
    chart.data.datasets.forEach(d => { while (d.data.length > 60) d.data.shift(); });
    // store labels globally for edge rendering
    window.chartAllLabels = chart.data.labels.slice();
    chart.update();
    document.getElementById('header-status').innerText = `Last update: ${chart.data.labels.length} rows`;
  } catch (e) {
    console.debug('handleNewRow error', e);
  }
}

async function setupRealtime() {
  if (!supabase) return false;
  try {
    // detect supabase-js v2: presence of 'channel' method
    if (typeof supabase.channel === 'function') {
      // v2 channel + postgres_changes
      const ch = supabase.channel('realtime:air_quality')
        .on('postgres_changes', { event: 'INSERT', schema: 'public', table: 'air_quality' }, (payload) => {
          if (payload && payload.record) handleNewRow(payload.record);
          else if (payload && payload.new) handleNewRow(payload.new);
        });
      await ch.subscribe();
      // also subscribe to predictions table
      let predictionsRealtime = false;
      try {
        const ch2 = supabase.channel('realtime:predictions')
          .on('postgres_changes', { event: 'INSERT', schema: 'public', table: 'predictions' }, (payload) => {
            console.debug('predictions payload (v2)', payload);
            const rec = payload && (payload.record || payload.new);
            if (rec) updatePredictedDatasets(rec);
          });
        await ch2.subscribe();
        predictionsRealtime = true;
      } catch (e) {
        console.debug('predictions channel (v2) subscription failed', e);
        predictionsRealtime = false;
      }
      console.log('Realtime subscription (v2) established (air_quality:', true, ' predictions:', predictionsRealtime, ')');
      // if predictions realtime didn't succeed, start a lightweight poll for predictions
      if (!predictionsRealtime) {
        if (predictionPolling) clearInterval(predictionPolling);
        predictionPolling = setInterval(() => fetchLatestPrediction(), 1000);
      }
      return true;
    }
    // detect supabase-js v1: use from().on()
    if (supabase && supabase.from && typeof supabase.from === 'function') {
      // subscribe to INSERTs
      const sub = supabase.from('air_quality').on('INSERT', payload => {
        if (payload && payload.new) handleNewRow(payload.new);
      }).subscribe();
      // predictions subscription (v1)
      let predictionsRealtimeV1 = false;
      try {
        supabase.from('predictions').on('INSERT', payload => {
          console.debug('predictions payload (v1)', payload);
          if (payload && payload.new) updatePredictedDatasets(payload.new);
        }).subscribe();
        predictionsRealtimeV1 = true;
      } catch (e) {
        console.debug('predictions subscribe failed (v1)', e);
        predictionsRealtimeV1 = false;
      }
      console.log('Realtime subscription (v1) established (air_quality: true predictions:', predictionsRealtimeV1, ')');
      if (!predictionsRealtimeV1) {
        if (predictionPolling) clearInterval(predictionPolling);
        predictionPolling = setInterval(() => fetchLatestPrediction(), 1000);
      }
      return true;
    }
    return false;
  } catch (err) {
    console.debug('Realtime setup failed', err);
    return false;
  }
}

async function fetchLatestPrediction(allLabels) {
  if (!supabase) return;
  try {
    const { data, error } = await supabase.from('predictions').select('*').order('timestamp', { ascending: false }).limit(1);
    console.debug('fetchLatestPrediction result', { error, rows: (data || []).length });
    if (error || !data || data.length === 0) {
      const panel = document.getElementById('predictions-panel');
      if (panel) panel.innerText = 'No predictions';
      return;
    }
    updatePredictedDatasets(data[0], allLabels);
  } catch (e) {
    console.debug('fetchLatestPrediction error', e);
    const panel = document.getElementById('predictions-panel');
    if (panel) panel.innerText = 'Prediction fetch error';
  }
}

function updatePredictedDatasets(rec, allLabels) {
  try {
    // Only update the header predictions panel; do not modify chart datasets.
    const panel = document.getElementById('predictions-panel');
    if (panel) {
      const p = rec || {};
      const format = (v) => (v === null || v === undefined) ? '-' : Number(v).toFixed(3);
      panel.innerHTML = `Predicted — LPG: <strong>${format(p.predicted_lpg)}</strong> &nbsp; Methane: <strong>${format(p.predicted_methane)}</strong> &nbsp; Propane: <strong>${format(p.predicted_propane)}</strong> &nbsp; Alcohol: <strong>${format(p.predicted_alcohol)}</strong>`;
    }
  } catch (e) {
    console.debug('updatePredictedDatasets error', e);
  }
}

async function sendControl(command, payload) {
  if (!supabase) { alert('Not connected'); return; }
  const { data, error } = await supabase.from('fog_control').insert([{ command, payload }]);
  if (error) {
    console.error('control insert error', error);
    alert('Control command failed: ' + (error.message || JSON.stringify(error)));
  } else {
    console.log('control inserted', data);
  }
}

document.getElementById('toggleFilter').addEventListener('click', async () => {
  // insert toggle command; frontend doesn't know current state so set enabled=null to signal toggle
  await sendControl('set_filter', { enabled: null });
  alert('Sent set_filter command (toggle semantics handled by fog)');
});
document.getElementById('setWindow').addEventListener('click', async () => {
  const v = parseInt(document.getElementById('windowInput').value, 10);
  if (!v || v < 1) { alert('window must be >= 1'); return; }
  await sendControl('set_window', { window: v });
  alert('Sent set_window');
});
// removed Supabase toggle UI handler (button removed from HTML)

// init chart placeholder
initChart();

// Try to load a local config.json (if the file exists in the workspace frontend folder)
// If present it should contain: { "SUPABASE_URL": "...", "SUPABASE_KEY": "..." }
async function loadLocalConfig() {
  try {
    const resp = await fetch('./config.json', {cache: 'no-store'});
    if (!resp.ok) return false;
  const cfg = await resp.json();
  // found config.json; return true — caller will handle auto-connect
    return true;
  } catch (err) {
    // file not found or parse error — ignore and allow manual entry
    console.debug('No local config.json found or failed to parse', err);
    return false;
  }
}

// attempt to load local config, but don't block the page
// attempt to load local config and auto-connect silently if present
async function initFromConfig() {
  const found = await loadLocalConfig();
  if (found) {
    try {
      const resp = await fetch('./config.json', {cache: 'no-store'});
      const cfg = await resp.json();
      await connectWithConfig(cfg.SUPABASE_URL, cfg.SUPABASE_KEY);
    } catch (err) {
      console.debug('Auto-connect failed', err);
    }
  } else {
  document.getElementById('header-status').innerText = 'No config.json — configure frontend/config.json to enable data';
  }
}

initFromConfig();

// --- Tabs: show/hide datasets per gas ---
function setActiveTab(gas) {
  const tabs = document.querySelectorAll('.tab');
  tabs.forEach(t => t.classList.toggle('active', t.dataset.gas === gas));
  if (!chart) return;
  const mapping = {
    LPG: 0,
    Methane: 1,
    Propane: 2,
    Alcohol: 3
  };
  if (gas === 'all') {
    chart.data.datasets.forEach(d => d.hidden = false);
  } else {
    chart.data.datasets.forEach((d, i) => d.hidden = (i !== mapping[gas]));
  }
  chart.update();
}

document.querySelectorAll('.tab').forEach(btn => {
  btn.addEventListener('click', () => setActiveTab(btn.dataset.gas));
});

// ensure initial tab state
setActiveTab('all');
