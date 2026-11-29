/* LumiGrid Matrix — no network resources, build step or browser dependencies. */
(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const clone = (value) => JSON.parse(JSON.stringify(value));
  const names = { clock: 'Clock', temperature: 'Temperature', humidity: 'Humidity', date: 'Date', text: 'Custom text' };
  const sensorNames = { disabled: 'Sensor disabled', sht2x: 'SHT2x · I²C', demo: 'Demo · simulated readings' };
  const tokenStorageKey = 'lumigrid-matrix-control-key';
  const state = {
    saved: null, draft: null, revision: null, status: null, token: '',
    authRequired: false, connected: false, connecting: false, saving: false,
    loading: false, controlBusy: false, dirty: false, conflict: false,
    failures: 0, frameUrl: null, frameBusy: false, frameTimer: null,
    statusTimer: null, toastTimer: null, gridKey: null, pendingConfirmation: null,
    restartRequired: false,
  };
  try { state.token = sessionStorage.getItem(tokenStorageKey) || ''; } catch (_) { /* Session storage may be disabled. */ }

  class ApiError extends Error {
    constructor(message, status = 0) { super(message); this.status = status; }
  }

  function errorText(payload, fallback) {
    const detail = payload && payload.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail.slice(0, 4).map((item) => {
        const path = (item.loc || []).filter((part) => part !== 'body' && part !== 'config').join(' › ');
        return `${path ? `${path}: ` : ''}${item.msg || 'Invalid value'}`;
      }).join(' · ');
    }
    return fallback;
  }

  async function request(path, options = {}) {
    const { image = false, publicRequest = false, ...fetchOptions } = options;
    const abort = new AbortController();
    const timeout = setTimeout(() => abort.abort(), 8000);
    const headers = new Headers(fetchOptions.headers || {});
    if (state.token && !publicRequest) headers.set('Authorization', `Bearer ${state.token}`);
    if (fetchOptions.body !== undefined) headers.set('Content-Type', 'application/json');
    try {
      const response = await fetch(path, { ...fetchOptions, headers, signal: abort.signal, cache: 'no-store', credentials: 'same-origin' });
      // A failed renderer can still serve its settings and diagnostics. Treat
      // readiness separately from whether the web controller is reachable.
      if (publicRequest && path === '/api/health' && response.status === 503) {
        const health = await response.json();
        if (typeof health.auth_required === 'boolean') return health;
        throw new ApiError('The controller is starting or needs attention.', 503);
      }
      if (!response.ok) {
        let payload;
        try { payload = await response.json(); } catch (_) { payload = null; }
        throw new ApiError(errorText(payload, `Device request failed (${response.status}).`), response.status);
      }
      if (image) {
        if (!response.headers.get('content-type')?.startsWith('image/')) throw new ApiError('The device did not return a preview image.');
        return await response.blob();
      }
      return await response.json();
    } catch (error) {
      if (error.name === 'AbortError') throw new ApiError('The Pi took too long to respond. Retrying automatically.');
      if (error instanceof ApiError) throw error;
      throw new ApiError('Cannot reach the Pi. Check its power and your network connection.');
    } finally { clearTimeout(timeout); }
  }

  function rememberToken(token) {
    try {
      if (token) sessionStorage.setItem(tokenStorageKey, token);
      else sessionStorage.removeItem(tokenStorageKey);
    } catch (_) { /* A memory-only key still works. */ }
  }

  function toast(message, error = false) {
    clearTimeout(state.toastTimer);
    $('toast').textContent = message;
    $('toast').classList.toggle('error', error);
    $('toast').hidden = false;
    state.toastTimer = setTimeout(() => { $('toast').hidden = true; }, error ? 9000 : 4500);
  }

  function openAuth(message = '') {
    state.connected = false;
    $('authError').textContent = message;
    $('connectionText').textContent = 'Control key required';
    $('connection').className = 'status-pill offline';
    $('connectionIssue').hidden = true;
    if (!$('authDialog').open) {
      $('controlKey').value = '';
      $('authDialog').showModal();
    }
    updateAvailability();
  }

  function setConnection(connected, detail = '') {
    state.connected = connected;
    $('connection').className = `status-pill ${connected ? 'online' : 'offline'}`;
    const label = connected ? 'Connected' : 'Reconnecting';
    if ($('connectionText').textContent !== label) $('connectionText').textContent = label;
    $('connectionIssue').hidden = connected || $('authDialog').open;
    if (!connected) {
      $('connectionDetail').textContent = detail || 'Checking the Raspberry Pi connection.';
      $('displayStage').classList.add('frame-stale');
      $('previewIndicator').classList.remove('active');
      if (state.frameUrl) $('previewCaption').textContent = 'Connection lost · last received frame';
      if (state.status) {
        metric('temperatureValue', null, '°C');
        metric('humidityValue', null, '%');
        for (const id of ['temperatureState', 'humidityState']) {
          $(id).textContent = 'Disconnected';
          $(id).classList.add('warning');
        }
        $('outputState').textContent = 'Last known state';
      }
    }
    updateAvailability();
  }

  function handleFailure(error, showToast = false) {
    if (error.status === 401 || error.status === 403) {
      state.token = '';
      rememberToken('');
      openAuth('The control key was not accepted. Please enter it again.');
      return;
    }
    if (!error.status || error.status >= 500) setConnection(false, error.message);
    if (showToast) toast(error.message, true);
  }

  const pathValue = (object, path) => path.split('.').reduce((value, part) => value?.[part], object);
  function setPath(object, path, value) {
    const parts = path.split('.');
    const key = parts.pop();
    let target = object;
    for (const part of parts) target = target[part];
    target[key] = value;
  }
  function fieldValue(field) {
    if (field.type === 'checkbox') return field.checked;
    if (field.type === 'number' || field.type === 'range' || field.dataset.number) return field.value === '' ? null : Number(field.value);
    return field.value;
  }

  function setDirty() {
    state.dirty = Boolean(state.draft && JSON.stringify(state.draft) !== JSON.stringify(state.saved));
    updateDraftSummary();
    updateAvailability();
  }

  function updateAvailability() {
    const ready = Boolean(state.draft);
    $('configFields').disabled = !ready || state.saving || state.loading;
    $('saveButton').disabled = !ready || !state.connected || !state.dirty || state.saving || state.loading || state.conflict;
    $('reloadButton').disabled = !ready || !state.connected || state.saving || state.loading;
    $('exportButton').disabled = !ready || state.saving;
    $('importButton').disabled = !ready || state.saving || state.loading;
    $('addSceneButton').disabled = !ready || state.saving || state.loading || state.draft.scenes.length >= 32;
    for (const id of ['pauseButton', 'nextButton', 'testButton', 'stopTestButton']) {
      $(id).disabled = !ready || !state.connected || state.controlBusy || state.saving;
    }
    $('saveButton').firstChild.textContent = state.saving ? 'Saving…' : 'Save changes';
    $('saveBar').classList.toggle('dirty', state.dirty || state.conflict);
    if (state.conflict) {
      $('saveTitle').textContent = 'Saved settings changed elsewhere';
      $('saveDescription').textContent = 'Export your edits if needed, then reload the latest settings.';
    } else if (state.saving) {
      $('saveTitle').textContent = 'Saving to the Pi';
      $('saveDescription').textContent = 'Please wait for confirmation.';
    } else if (state.loading) {
      $('saveTitle').textContent = 'Loading saved settings';
      $('saveDescription').textContent = 'Reading the device configuration.';
    } else if (state.dirty) {
      $('saveTitle').textContent = 'Unsaved changes';
      $('saveDescription').textContent = 'Output and playlist changes apply after saving.';
    } else if (ready) {
      $('saveTitle').textContent = 'All changes saved';
      $('saveDescription').textContent = 'Playback controls take effect immediately.';
    }
    document.querySelectorAll('.scene-card').forEach((card) => {
      const id = card.dataset.sceneId;
      const scene = state.draft?.scenes.find((item) => item.id === id);
      const saved = state.saved?.scenes.find((item) => item.id === id);
      const show = card.querySelector('.scene-show');
      const unsaved = JSON.stringify(scene) !== JSON.stringify(saved);
      show.disabled = !state.connected || state.controlBusy || !scene?.enabled || !saved?.enabled || unsaved;
      show.title = unsaved ? 'Save this scene before showing it' : !scene?.enabled ? 'Enable and save this scene first' : 'Show this scene now';
    });
  }

  function updateDraftSummary() {
    if (!state.draft) return;
    const { panels, sensor, display, scenes } = state.draft;
    $('brightnessOutput').value = `${display.brightness ?? '—'}%`;
    $('powerLabel').textContent = display.power ? 'Output on' : 'Output off';
    $('nightSummary').textContent = display.night.enabled ? `${display.night.brightness}% cap` : 'Off';
    const activeScenes = scenes.filter((scene) => scene.enabled);
    const seconds = activeScenes.reduce((total, scene) => total + (Number(scene.duration) || 0), 0);
    $('playlistSummary').textContent = `${activeScenes.length} active · ${seconds}s loop`;
    const mapped = panels.pixel_mapper === 'U-mapper';
    const columns = mapped ? panels.chain_length / 2 : panels.chain_length;
    const rows = mapped ? panels.parallel * 2 : panels.parallel;
    $('panelSetupSummary').textContent = `${panels.backend === 'hub75' ? 'HUB75' : 'Simulator'} · ${columns} × ${rows} panels · ${panels.cols} × ${panels.rows} px each`;
    $('sensorSetupSummary').textContent = sensorNames[sensor.backend] || 'Unknown source';
    $('sensorStale').min = String(Math.max(3, (Number(sensor.poll_seconds) || 1) * 2));
    $('transitionMs').disabled = display.transition === 'none';
    $('revisionLabel').textContent = `Revision ${String(state.revision ?? '—').slice(0, 12)}`;
    updateRestartNotice();
  }

  function updateRestartNotice() {
    const active = state.status?.mode;
    const saved = state.saved?.panels.backend;
    const draft = state.draft?.panels.backend;
    const unsavedSwitch = Boolean(draft && saved && draft !== saved);
    const savedSwitch = Boolean(active && saved && saved !== active);
    const visible = unsavedSwitch || savedSwitch || state.restartRequired;
    $('restartNotice').hidden = !visible;
    if (!visible) return;
    let title, detail, tag;
    if (unsavedSwitch && draft === active) {
      title = 'Save to keep the current output driver';
      detail = 'Your edited driver selection matches the running output. Save changes to cancel the saved driver switch. Other saved panel or sensor connection changes may still require a service restart.';
      tag = 'SAVE TO KEEP';
    } else if (unsavedSwitch || savedSwitch) {
      const target = unsavedSwitch ? draft : saved;
      const flag = target === 'hub75' ? '--hub75' : '--simulate';
      title = unsavedSwitch ? 'Output driver change needs installation setup' : 'Saved output driver change needs installation setup';
      detail = `${unsavedSwitch ? 'Save the new settings first. Then, on' : 'On'} the Pi, run sudo bash install.sh ${flag} from the repository’s lumigrid-pi-display folder. The installer changes the service startup permissions; restarting alone does not switch modes. The preview still uses the running driver.`;
      tag = unsavedSwitch ? 'SAVE + SETUP' : 'INSTALLER NEEDED';
    } else {
      title = 'Saved connection settings need a service restart';
      detail = 'The preview and output still use the active hardware settings. On the Pi, run sudo systemctl restart lumigrid-matrix to load saved panel and sensor connection changes. If the output driver was changed in another session, use the matching installer mode instead.';
      tag = 'RESTART NEEDED';
    }
    for (const [id, value] of [['restartTitle', title], ['restartDetail', detail], ['restartTag', tag]]) {
      if ($(id).textContent !== value) $(id).textContent = value;
    }
  }

  function sceneDescription(scene) {
    const content = scene.kind === 'text' ? (scene.text || 'LUMIGRID · default') : scene.kind === 'clock' ? `${scene.format_24h ? '24-hour' : '12-hour'}${scene.show_seconds ? ' · seconds' : ''}` : scene.kind === 'temperature' ? `Degrees ${scene.temperature_unit === 'F' ? 'Fahrenheit' : 'Celsius'}` : scene.kind === 'humidity' ? 'Relative humidity' : scene.date_format;
    return `${scene.enabled ? `${scene.duration}s` : 'Disabled'} · ${content}`;
  }

  function renderScenes(openId = null) {
    const expanded = new Set([...document.querySelectorAll('.scene-card')].filter((card) => card.querySelector('details').open).map((card) => card.dataset.sceneId));
    if (openId) expanded.add(openId);
    $('sceneList').replaceChildren();
    state.draft.scenes.forEach((scene, index) => {
      const fragment = $('sceneTemplate').content.cloneNode(true);
      const card = fragment.querySelector('.scene-card');
      card.dataset.sceneId = scene.id;
      card.classList.toggle('scene-disabled', !scene.enabled);
      card.querySelector('.scene-enabled').checked = scene.enabled;
      card.querySelector('.scene-enabled').setAttribute('aria-label', `Include ${names[scene.kind] || scene.kind} scene ${index + 1} in rotation`);
      card.querySelector('.scene-number').textContent = String(index + 1).padStart(2, '0');
      card.querySelector('.scene-colour').style.backgroundColor = scene.color;
      card.querySelector('.scene-title').textContent = names[scene.kind] || scene.kind;
      card.querySelector('.scene-subtitle').textContent = sceneDescription(scene);
      card.querySelector('.scene-up').disabled = index === 0;
      card.querySelector('.scene-down').disabled = index === state.draft.scenes.length - 1;
      card.querySelector('.scene-delete').disabled = state.draft.scenes.length <= 1;
      card.querySelector('.scene-editor').open = expanded.has(scene.id);
      card.querySelectorAll('[data-field]').forEach((field) => {
        if (field.type === 'checkbox') field.checked = Boolean(scene[field.dataset.field]);
        else field.value = scene[field.dataset.field] ?? '';
      });
      card.querySelectorAll('.kind-fields').forEach((section) => { section.hidden = !section.classList.contains(`kind-${scene.kind}`); });
      $('sceneList').append(fragment);
    });
    markCurrentScene();
    updateAvailability();
  }

  function populateForm(data) {
    state.saved = clone(data.config);
    state.draft = clone(data.config);
    state.revision = data.revision;
    state.restartRequired = Boolean(data.restart_required);
    state.conflict = false;
    state.dirty = false;
    document.querySelectorAll('[data-path]').forEach((field) => {
      const value = pathValue(state.draft, field.dataset.path);
      if (field.type === 'checkbox') field.checked = Boolean(value);
      else field.value = value ?? '';
    });
    renderScenes();
    updateDraftSummary();
    updateAvailability();
    updateRestartNotice();
  }

  async function loadConfiguration() {
    state.loading = true;
    updateAvailability();
    try { populateForm(await request('/api/config')); }
    finally { state.loading = false; updateAvailability(); }
  }

  function markCurrentScene() {
    document.querySelectorAll('.scene-card').forEach((card) => {
      const active = state.status?.power && !state.status?.test_pattern && state.status?.scene_id === card.dataset.sceneId;
      card.classList.toggle('active-scene', active);
      card.querySelector('.scene-playing').hidden = !active;
    });
  }

  function metric(id, value, unit) {
    const node = $(id);
    node.replaceChildren(document.createTextNode(Number.isFinite(value) ? value.toFixed(1) : '—'));
    const suffix = document.createElement('small');
    suffix.textContent = ` ${unit}`;
    node.append(suffix);
  }

  function renderStatus(status) {
    const previousTest = state.status?.test_pattern;
    state.status = status;
    state.restartRequired = Boolean(status.restart_required);
    const isSimulator = status.mode === 'simulator';
    $('modePill').textContent = isSimulator ? 'SIMULATOR' : status.mode === 'hub75' ? 'HUB75 OUTPUT' : String(status.mode || 'DEVICE');
    $('modePill').className = `mode-pill ${isSimulator ? 'simulator' : 'hardware'}`;
    $('deviceTime').textContent = typeof status.local_time === 'string' ? status.local_time.replace('T', ' ').replace(/\.\d+/, '').replace(/(?:[+-]\d{2}:\d{2}|Z)$/, '') : '—';
    const width = Number(status.width);
    const height = Number(status.height);
    const columns = Math.max(1, Math.min(64, Number(status.panel_columns) || 1));
    const rows = Math.max(1, Math.min(6, Number(status.panel_rows_count) || 1));
    if (width > 0 && height > 0) {
      $('resolution').textContent = `${width} × ${height} px`;
      $('displayStage').style.aspectRatio = `${width} / ${height}`;
    }
    $('panelCount').textContent = `${columns} × ${rows} · ${columns * rows} panels`;
    const gridKey = `${columns}x${rows}`;
    if (state.gridKey !== gridKey) {
      state.gridKey = gridKey;
      $('panelGrid').style.gridTemplateColumns = `repeat(${columns}, 1fr)`;
      $('panelGrid').style.gridTemplateRows = `repeat(${rows}, 1fr)`;
      $('panelGrid').replaceChildren(...Array.from({ length: columns * rows }, () => document.createElement('span')));
    }
    const testName = status.test_pattern ? `${status.test_pattern.charAt(0).toUpperCase()}${status.test_pattern.slice(1)} panel test` : null;
    $('currentScene').textContent = !status.power ? 'Output off' : testName || status.scene_label || names[status.scene_kind] || 'Waiting for scene';
    const elapsed = Number(status.elapsed_seconds) || 0;
    const remaining = Number(status.remaining_seconds) || 0;
    const total = elapsed + remaining;
    const progress = total > 0 ? Math.max(0, Math.min(100, elapsed / total * 100)) : 0;
    $('sceneProgress').style.width = `${progress}%`;
    $('sceneProgress').parentElement.setAttribute('aria-valuenow', String(Math.round(progress)));
    $('sceneProgress').parentElement.hidden = Boolean(status.test_pattern);
    $('remaining').textContent = status.test_pattern ? `${Math.max(0, Math.ceil(Number(status.test_remaining_seconds) || 0))}s left` : status.paused ? 'Paused' : `${Math.max(0, Math.ceil(remaining))}s left`;
    $('pauseLabel').textContent = status.paused ? 'Resume rotation' : 'Pause rotation';
    $('pauseIcon').setAttribute('d', status.paused ? 'm8 5 11 7-11 7Z' : 'M8 5v14M16 5v14');
    $('pauseButton').setAttribute('aria-label', status.paused ? 'Resume scene rotation' : 'Pause scene rotation; clock keeps updating');
    const sensor = status.sensor || {};
    const readable = sensor.state === 'ok' || sensor.state === 'demo';
    metric('temperatureValue', readable ? sensor.temperature_c : null, '°C');
    metric('humidityValue', readable ? sensor.humidity_percent : null, '%');
    const labels = { disabled: 'Sensor disabled', demo: 'DEMO DATA', starting: 'Waiting for sensor', error: 'Sensor error', stale: 'Reading expired' };
    const age = Number(sensor.age_seconds);
    const sensorLabel = labels[sensor.state] || (sensor.state === 'ok' ? `Updated ${Math.max(0, Math.floor(age || 0))}s ago` : 'No reading yet');
    for (const id of ['temperatureState', 'humidityState']) {
      $(id).textContent = sensorLabel;
      $(id).classList.toggle('warning', ['demo', 'error', 'stale'].includes(sensor.state));
    }
    const brightness = Number(status.brightness);
    $('activeBrightness').replaceChildren(document.createTextNode(Number.isFinite(brightness) ? String(Math.round(brightness)) : '—'));
    const percent = document.createElement('small');
    percent.textContent = ' %';
    $('activeBrightness').append(percent);
    $('outputState').textContent = !status.power ? 'Output off' : isSimulator ? 'Preview only' : status.running ? 'Output running' : 'Output stopped';
    $('sensorError').textContent = sensor.error || '';
    updateRestartNotice();
    $('outputNotice').hidden = !status.output_error;
    $('outputDetail').textContent = status.output_error || '';
    if (status.test_pattern) {
      const patternName = status.test_pattern === 'grid' ? 'Grid' : status.test_pattern.charAt(0).toUpperCase() + status.test_pattern.slice(1);
      $('testFeedback').textContent = `${patternName} test active · ${Math.max(0, Math.ceil(Number(status.test_remaining_seconds) || 0))}s remaining. Playlist resumes automatically.`;
    } else if (previousTest) $('testFeedback').textContent = 'Test completed. Playlist output restored.';
    const warnings = Array.isArray(status.warnings) ? status.warnings.filter((warning) => warning !== 'Saved hardware settings require a service restart') : [];
    $('warningNotice').hidden = warnings.length === 0;
    $('warningDetail').textContent = warnings.join(' · ');
    const uptime = Math.max(0, Number(status.uptime_seconds) || 0);
    $('uptime').textContent = `Uptime ${Math.floor(uptime / 3600)}h ${Math.floor(uptime / 60) % 60}m`;
    markCurrentScene();
    updateAvailability();
  }

  async function connect() {
    if (state.connecting) return;
    state.connecting = true;
    $('retryButton').disabled = true;
    try {
      const health = await request('/api/health', { publicRequest: true });
      state.authRequired = Boolean(health.auth_required);
      $('lockButton').hidden = !state.authRequired;
      if (state.authRequired && !state.token) { openAuth(); return; }
      if (!state.saved) await loadConfiguration();
      renderStatus(await request('/api/status'));
      state.failures = 0;
      setConnection(true);
      if ($('authDialog').open) $('authDialog').close();
      if (state.authRequired) rememberToken(state.token);
    } catch (error) { state.failures += 1; handleFailure(error); }
    finally { state.connecting = false; $('retryButton').disabled = false; }
  }

  async function pollStatus() {
    try {
      if (!state.connecting && !$('authDialog').open) {
        if (!state.connected || !state.saved) await connect();
        else {
          renderStatus(await request('/api/status'));
          state.failures = 0;
          setConnection(true);
        }
      }
    } catch (error) { state.failures += 1; handleFailure(error); }
    finally {
      const delay = document.hidden ? 5000 : Math.min(10000, 1000 * 2 ** Math.min(state.failures, 4));
      state.statusTimer = setTimeout(pollStatus, delay);
    }
  }

  async function pollFrame() {
    try {
      if (state.connected && !state.frameBusy && !document.hidden && !$('authDialog').open) {
        state.frameBusy = true;
        const blob = await request('/api/frame.png', { image: true });
        const oldUrl = state.frameUrl;
        state.frameUrl = URL.createObjectURL(blob);
        $('frame').src = state.frameUrl;
        $('frame').hidden = false;
        $('previewEmpty').hidden = true;
        $('displayStage').classList.remove('frame-stale');
        $('previewIndicator').classList.add('active');
        const status = state.status || {};
        $('previewCaption').textContent = status.mode === 'simulator' ? 'Live simulator frame · no physical LED output' : status.power ? 'Live rendered frame · physical output requires a panel check' : 'Output off · black frame';
        if (oldUrl) URL.revokeObjectURL(oldUrl);
      }
    } catch (error) {
      $('displayStage').classList.add('frame-stale');
      $('previewIndicator').classList.remove('active');
      $('previewCaption').textContent = 'Preview unavailable · retrying';
      if (error.status === 401 || error.status === 403) handleFailure(error);
    } finally { state.frameBusy = false; state.frameTimer = setTimeout(pollFrame, 500); }
  }

  async function control(body) {
    if (!state.connected || state.controlBusy) return;
    state.controlBusy = true;
    updateAvailability();
    try {
      renderStatus(await request('/api/control', { method: 'POST', body: JSON.stringify(body) }));
      if (body.action === 'test') $('testFeedback').textContent = `${names[body.pattern] || (body.pattern === 'grid' ? 'Grid' : body.pattern.charAt(0).toUpperCase() + body.pattern.slice(1))} test requested for ${body.seconds}s. The playlist returns automatically.`;
      if (body.action === 'stop_test') $('testFeedback').textContent = 'Test stopped. Playlist output restored.';
    } catch (error) { handleFailure(error, true); }
    finally { state.controlBusy = false; updateAvailability(); }
  }

  function showInvalidField() {
    const invalid = $('configForm').querySelector('[data-path]:invalid,.scene-card input:invalid,.scene-card select:invalid,.scene-card textarea:invalid');
    if (!invalid) return false;
    let node = invalid.parentElement;
    while (node) { if (node.tagName === 'DETAILS') node.open = true; node = node.parentElement; }
    invalid.scrollIntoView({ block: 'center', behavior: 'smooth' });
    invalid.focus({ preventScroll: true });
    invalid.reportValidity();
    return true;
  }

  async function saveConfiguration(event) {
    event.preventDefault();
    if (!state.draft || state.saving || !state.connected || !state.dirty) return;
    if (showInvalidField()) return;
    if (!state.draft.scenes.some((scene) => scene.enabled)) { toast('Enable at least one scene before saving.', true); return; }
    state.saving = true;
    updateAvailability();
    try {
      const data = await request('/api/config', { method: 'PUT', body: JSON.stringify({ config: state.draft, revision: state.revision }) });
      populateForm(data);
      const driverSwitch = state.status?.mode && data.config.panels.backend !== state.status.mode;
      toast(driverSwitch ? 'Settings saved. Run the matching installer mode on the Pi to activate the driver change.' : data.restart_required ? 'Settings saved. Panel or sensor connection changes need a service restart on the Pi.' : 'Settings saved to your Pi.');
    } catch (error) {
      if (error.status === 409) { state.conflict = true; toast('Settings changed in another session. Your edits are kept here. Export them if needed, then reload saved settings.', true); }
      else handleFailure(error, true);
    } finally { state.saving = false; updateAvailability(); }
  }

  function confirmReplace(title, message, accept) {
    return new Promise((resolve) => {
      state.pendingConfirmation = resolve;
      $('discardHeading').textContent = title;
      $('discardDialog').querySelector('p').textContent = message;
      $('confirmDiscard').textContent = accept;
      $('discardDialog').showModal();
    });
  }
  function finishConfirmation(accepted) {
    $('discardDialog').close();
    const callback = state.pendingConfirmation;
    state.pendingConfirmation = null;
    if (callback) callback(accepted);
  }

  $('configForm').addEventListener('submit', saveConfiguration);
  $('configForm').addEventListener('input', (event) => {
    const field = event.target;
    if (!state.draft) return;
    if (field.dataset.path) {
      setPath(state.draft, field.dataset.path, fieldValue(field));
      setDirty();
    }
    const card = field.closest('.scene-card');
    if (!card) return;
    const scene = state.draft.scenes.find((item) => item.id === card.dataset.sceneId);
    if (!scene) return;
    if (field.classList.contains('scene-enabled')) {
      scene.enabled = field.checked;
      card.classList.toggle('scene-disabled', !scene.enabled);
    } else if (field.dataset.field) scene[field.dataset.field] = fieldValue(field);
    else return;
    card.querySelector('.scene-subtitle').textContent = sceneDescription(scene);
    card.querySelector('.scene-colour').style.backgroundColor = scene.color;
    setDirty();
  });

  $('sceneList').addEventListener('click', (event) => {
    const button = event.target.closest('button');
    const card = event.target.closest('.scene-card');
    if (!button || !card || !state.draft) return;
    const index = state.draft.scenes.findIndex((scene) => scene.id === card.dataset.sceneId);
    if (index < 0) return;
    if (button.classList.contains('scene-show')) { control({ action: 'show', scene_id: card.dataset.sceneId }); return; }
    if (button.classList.contains('scene-up') && index > 0) [state.draft.scenes[index - 1], state.draft.scenes[index]] = [state.draft.scenes[index], state.draft.scenes[index - 1]];
    else if (button.classList.contains('scene-down') && index < state.draft.scenes.length - 1) [state.draft.scenes[index + 1], state.draft.scenes[index]] = [state.draft.scenes[index], state.draft.scenes[index + 1]];
    else if (button.classList.contains('scene-delete') && state.draft.scenes.length > 1) state.draft.scenes.splice(index, 1);
    else return;
    renderScenes();
    setDirty();
  });

  $('addSceneButton').addEventListener('click', () => {
    if (!state.draft || state.draft.scenes.length >= 32) return;
    const kind = $('newSceneKind').value;
    const id = `${kind}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
    state.draft.scenes.push({ id, kind, enabled: true, duration: 10, color: kind === 'humidity' ? '#00d4ff' : kind === 'temperature' ? '#ff9500' : '#ff2d55', text: kind === 'text' ? 'LUMIGRID' : '', font: 'sans', show_seconds: false, format_24h: true, temperature_unit: 'C', date_format: '%d.%m.%Y' });
    renderScenes(id);
    setDirty();
    const card = [...document.querySelectorAll('.scene-card')].find((item) => item.dataset.sceneId === id);
    card?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    card?.querySelector('summary')?.focus({ preventScroll: true });
  });

  $('pauseButton').addEventListener('click', () => control({ action: state.status?.paused ? 'resume' : 'pause' }));
  $('nextButton').addEventListener('click', () => control({ action: 'next' }));
  $('testButton').addEventListener('click', () => {
    if (!$('testSeconds').reportValidity()) return;
    if (!state.status?.power) { toast('Turn output on and save before running a panel test.', true); return; }
    control({ action: 'test', pattern: $('testPattern').value, seconds: Number($('testSeconds').value) });
  });
  $('stopTestButton').addEventListener('click', () => control({ action: 'stop_test' }));
  $('showGrid').addEventListener('change', () => { $('panelGrid').hidden = !$('showGrid').checked; });
  $('retryButton').addEventListener('click', () => { state.failures = 0; connect(); });
  $('lockButton').addEventListener('click', () => openAuth());
  $('authDialog').addEventListener('cancel', (event) => { event.preventDefault(); });
  $('authForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const key = $('controlKey').value.trim();
    if (!key) return;
    state.token = key;
    $('authSubmit').disabled = true;
    $('authSubmit').textContent = 'Connecting…';
    $('authError').textContent = '';
    try {
      if (!state.saved) await loadConfiguration();
      renderStatus(await request('/api/status'));
      rememberToken(key);
      $('controlKey').value = '';
      $('authDialog').close();
      state.failures = 0;
      setConnection(true);
    } catch (error) {
      if (error.status === 401 || error.status === 403) { state.token = ''; rememberToken(''); }
      $('authError').textContent = error.status === 401 || error.status === 403 ? 'That control key was not accepted. Please check it and try again.' : error.message;
    } finally { $('authSubmit').disabled = false; $('authSubmit').textContent = 'Connect'; }
  });

  $('cancelDiscard').addEventListener('click', () => finishConfirmation(false));
  $('confirmDiscard').addEventListener('click', () => finishConfirmation(true));
  $('discardDialog').addEventListener('cancel', (event) => { event.preventDefault(); finishConfirmation(false); });
  $('reloadButton').addEventListener('click', async () => {
    if (state.dirty && !await confirmReplace('Reload saved settings?', 'Your unsaved changes in this tab will be discarded.', 'Reload saved')) return;
    try { await loadConfiguration(); toast('Latest saved settings loaded.'); }
    catch (error) { handleFailure(error, true); }
  });

  $('exportButton').addEventListener('click', () => {
    if (!state.draft) return;
    const blob = new Blob([`${JSON.stringify(state.draft, null, 2)}\n`], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'lumigrid-matrix-config.json';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast(state.dirty ? 'Exported your current settings, including unsaved edits.' : 'Settings exported. The control key is not included.');
  });
  $('importButton').addEventListener('click', () => $('importFile').click());
  $('importFile').addEventListener('change', async () => {
    const file = $('importFile').files[0];
    $('importFile').value = '';
    if (!file) return;
    try {
      if (file.size > 65536) throw new Error('Settings file is too large (maximum 64 KB).');
      const parsed = JSON.parse(await file.text());
      const candidate = parsed.config || parsed;
      if (candidate.schema_version !== 1 || !candidate.panels || !candidate.sensor || !candidate.display?.night || !Array.isArray(candidate.scenes) || candidate.scenes.length < 1 || candidate.scenes.length > 32) throw new Error('This is not a supported LumiGrid Matrix settings file.');
      if (candidate.scenes.some((scene) => !scene || typeof scene.id !== 'string' || !names[scene.kind])) throw new Error('The file contains an invalid scene.');
      if (new Set(candidate.scenes.map((scene) => scene.id)).size !== candidate.scenes.length) throw new Error('Each scene in the settings file must have a unique ID.');
      const requiredPaths = [...document.querySelectorAll('[data-path]')].map((field) => field.dataset.path);
      if (requiredPaths.some((path) => pathValue(candidate, path) === undefined || pathValue(candidate, path) === null)) throw new Error('The settings file is incomplete. Export a full configuration from LumiGrid Matrix.');
      if (state.dirty && !await confirmReplace('Replace your current edits?', 'The imported file replaces the unsaved settings in this tab. It will not apply to the Pi until you save.', 'Import settings')) return;
      state.draft = clone(candidate);
      document.querySelectorAll('[data-path]').forEach((field) => {
        const value = pathValue(state.draft, field.dataset.path);
        if (field.type === 'checkbox') field.checked = Boolean(value);
        else field.value = value ?? '';
      });
      renderScenes();
      setDirty();
      toast('Settings imported for review. Save changes to apply them to the Pi.');
    } catch (error) { toast(error instanceof SyntaxError ? 'The file is not valid JSON.' : error.message, true); }
  });

  window.addEventListener('beforeunload', (event) => {
    if (state.dirty) { event.preventDefault(); event.returnValue = ''; }
  });
  window.addEventListener('pagehide', () => {
    clearTimeout(state.statusTimer);
    clearTimeout(state.frameTimer);
    if (state.frameUrl) URL.revokeObjectURL(state.frameUrl);
  });
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) { pollStatus(); pollFrame(); }
  });
  $('frame').addEventListener('error', () => {
    $('displayStage').classList.add('frame-stale');
    $('previewCaption').textContent = 'Preview could not be decoded · retrying';
  });

  pollStatus();
  pollFrame();
})();
