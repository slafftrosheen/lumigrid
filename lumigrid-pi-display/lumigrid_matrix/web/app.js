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
    authRequired: false, accessSaving: false, connected: false, connecting: false, saving: false,
    loading: false, controlBusy: false, dirty: false, conflict: false,
    failures: 0, frameUrl: null, frameBusy: false, frameTimer: null,
    statusTimer: null, toastTimer: null, gridKey: null, pendingConfirmation: null,
    restartRequired: false,
    network: null, lastKnownNetwork: null, networkError: '', networkStale: true,
    networkLoading: false, networkTimer: null, networkUrl: '', networkSsid: '',
    wifiJoin: null, wifiJoining: false, wifiJoinNotice: '',
    networkInterfaceKey: null, diagnosticsBusy: false, previewProblem: '',
    panelOptions: null, panelOptionsLoading: false, panelOptionsError: '',
    panelState: null, panelStateLoading: false, panelStateTimer: null,
    panelValidation: null, panelValidationSignature: '', panelLayoutSignature: '',
    panelValidating: false, panelValidationError: '', panelValidationTimer: null, panelValidationSequence: 0,
    panelPreviewBusy: false, panelPreviewUrl: null, panelPreviewSignature: '', draftLayoutKey: null,
    panelApplyBusy: false, panelApplyPhase: '', panelApplyExpectedJob: null, panelApplyPreviousJob: null,
    panelApplyRevision: null, panelApplyStarted: 0, panelApplyError: '', panelAttemptedConfig: null,
    panelProfiles: null, panelProfilesBusy: false, panelProfilesError: '', panelProfilesConflict: false,
    placement: null, placementBusy: false, placementDrag: null, placementMessage: '', diagnosticTargetKey: null,
  };
  try { state.token = sessionStorage.getItem(tokenStorageKey) || ''; } catch (_) { /* Session storage may be disabled. */ }

  class ApiError extends Error {
    constructor(message, status = 0, detail = null) { super(message); this.status = status; this.detail = detail; }
  }

  function errorText(payload, fallback) {
    const detail = payload && payload.detail;
    if (typeof detail === 'string') return detail;
    if (detail && typeof detail.message === 'string') return detail.message;
    if (Array.isArray(detail)) {
      return detail.slice(0, 4).map((item) => {
        const path = (item.loc || []).filter((part) => part !== 'body' && part !== 'config').join(' › ');
        return `${path ? `${path}: ` : ''}${item.msg || 'Invalid value'}`;
      }).join(' · ');
    }
    return fallback;
  }

  function isRevisionConflict(error) {
    return error.status === 409 && error.detail && typeof error.detail === 'object' && typeof error.detail.revision === 'string';
  }

  async function request(path, options = {}) {
    const { image = false, publicRequest = false, ...fetchOptions } = options;
    const abort = new AbortController();
    const timeout = setTimeout(() => abort.abort(), 8000);
    const headers = new Headers(fetchOptions.headers || {});
    const credential = publicRequest ? '' : state.token;
    if (credential) headers.set('Authorization', `Bearer ${credential}`);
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
        if (response.status === 401 && credential && credential !== state.token) {
          throw new ApiError('Dashboard access changed. Please try again.');
        }
        throw new ApiError(errorText(payload, `Device request failed (${response.status}).`), response.status, payload?.detail);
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

  function setText(id, text) {
    if ($(id).textContent !== text) $(id).textContent = text;
  }

  function webAddress(value) {
    if (typeof value !== 'string' || value.length > 2048) return '';
    try {
      const url = new URL(value);
      return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : '';
    } catch (_) { return ''; }
  }

  async function copyText(value, label) {
    if (!value) return;
    let copied = false;
    if (navigator.clipboard?.writeText) {
      try { await navigator.clipboard.writeText(value); copied = true; } catch (_) { /* HTTP or browser permission may deny this API. */ }
    }
    if (!copied) {
      const previousFocus = document.activeElement;
      const field = document.createElement('textarea');
      field.value = value;
      field.readOnly = true;
      field.className = 'clipboard-helper';
      field.setAttribute('aria-label', 'Copy connection details');
      document.body.append(field);
      field.select();
      field.setSelectionRange(0, value.length);
      try { copied = Boolean(document.execCommand?.('copy')); } catch (_) { copied = false; }
      field.remove();
      if (previousFocus?.isConnected) previousFocus.focus({ preventScroll: true });
    }
    if (copied) { toast(`${label} copied.`); return; }
    $('copyHeading').textContent = label;
    $('copyValue').value = value;
    $('copyDialog').showModal();
    $('copyValue').focus();
    $('copyValue').select();
  }

  function downloadJson(value, filename) {
    const url = URL.createObjectURL(new Blob([`${JSON.stringify(value, null, 2)}\n`], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const viewTitles = { overview: 'Overview', playlist: 'Scenes', hardware: 'Panels', network: 'Wi-Fi', settings: 'Settings' };

  function activeView() {
    const view = location.hash.slice(1);
    return Object.hasOwn(viewTitles, view) ? view : 'overview';
  }

  function renderView() {
    const view = activeView();
    document.querySelectorAll('[data-view]').forEach((section) => { section.hidden = section.dataset.view !== view; });
    document.querySelectorAll('.top-nav a').forEach((link) => {
      if (link.hash === `#${view}`) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    setText('viewHeading', viewTitles[view]);
    updateAvailability();
  }

  function revealField(field) {
    const view = field.closest('[data-view]')?.dataset.view;
    if (view && view !== activeView()) {
      history.replaceState(null, '', `#${view}`);
      renderView();
    }
  }

  function renderWifiJoin() {
    const join = state.wifiJoin;
    const pending = ['queued', 'joining'].includes(join?.state);
    const disabled = !state.connected || !join?.available || pending || state.wifiJoining;
    $('wifiJoinFields').disabled = disabled;
    $('useWifiButton').disabled = disabled;
    $('useHotspotButton').disabled = disabled || (!state.networkStale && state.network?.hotspot?.state === 'active');
    const host = state.network?.hostname;
    const fallback = state.networkUrl;
    const link = $('wifiReconnectLink');
    const localAddress = typeof host === 'string' && /^[a-z0-9-]+$/i.test(host)
      ? `http://${host}.local:${location.port || 80}/#network` : '';
    const switchingToHotspot = join?.mode === 'hotspot';
    const destination = switchingToHotspot ? fallback : localAddress;
    link.hidden = !pending || !destination;
    if (destination) link.href = destination;
    link.textContent = switchingToHotspot ? 'Open dashboard on the hotspot' : 'Open dashboard on Wi-Fi';
    const next = 'If this page disconnects, join the new network. Open the dashboard using the link or find the Pi’s IP address on your router.'
      + (fallback ? ` If joining fails, reconnect to the hotspot at ${fallback}.` : '');
    setText('wifiJoinStatus', state.wifiJoinNotice || (pending ? (switchingToHotspot ? 'Join the controller hotspot and open its dashboard address.' : next) : join?.message)
      || (join?.available ? 'Switching Wi-Fi disconnects devices on the controller hotspot.' : 'Wi-Fi joining is unavailable.'));
  }

  async function switchNetwork(path, body) {
    state.wifiJoining = true;
    state.wifiJoinNotice = '';
    renderWifiJoin();
    try {
      state.wifiJoin = { available: state.wifiJoin?.available, ...await request(path, { method: 'POST', body: JSON.stringify(body) }) };
      if (path === '/api/network/join') $('wifiPassword').value = '';
    } catch (error) {
      state.wifiJoinNotice = error.message;
    } finally {
      state.wifiJoining = false;
      renderWifiJoin();
    }
  }

  $('useWifiButton').addEventListener('click', () => switchNetwork('/api/network/mode', { mode: 'wifi' }));
  $('useHotspotButton').addEventListener('click', () => switchNetwork('/api/network/mode', { mode: 'hotspot' }));
  $('wifiJoinForm').addEventListener('submit', (event) => {
    event.preventDefault();
    if ($('wifiJoinFields').disabled) return;
    switchNetwork('/api/network/join', { ssid: $('wifiSsid').value, password: $('wifiPassword').value, hidden: $('wifiHidden').checked });
  });

  window.addEventListener('hashchange', () => {
    renderView();
    if (activeView() === 'network') refreshNetwork();
  });

  function renderNetwork() {
    const current = state.network;
    const stale = state.networkStale || !state.connected;
    const unavailable = Boolean(current && (!current.available || current.hotspot?.state === 'unavailable'));
    const retained = Boolean(state.lastKnownNetwork && (stale || unavailable));
    const display = retained ? state.lastKnownNetwork : current;
    const hotspot = display?.hotspot || {};
    state.networkSsid = typeof hotspot.ssid === 'string' ? hotspot.ssid : '';
    state.networkUrl = webAddress(hotspot.url);
    setText('networkSsid', state.networkSsid || (current?.hotspot?.state === 'not_configured' ? 'Not set up' : '—'));
    $('networkUrl').value = state.networkUrl;
    $('copySsidButton').disabled = !state.networkSsid;
    $('copyAddressButton').disabled = !state.networkUrl;
    $('copyNetworkButton').disabled = !state.networkSsid && !state.networkUrl;
    let label = 'Waiting for device', stateClass = '', issue = '';
    if (!state.connected) {
      label = display ? 'Status not current' : 'Waiting for device';
      stateClass = display ? 'stale' : '';
      if (display) issue = 'The controller connection is unavailable. These are the last received connection details; the hotspot’s current state is unknown.';
    } else if (state.networkError || stale) {
      label = display ? 'Status not current' : state.networkLoading ? 'Checking' : 'Status unavailable';
      stateClass = 'stale';
      issue = state.networkError ? 'Network details could not be refreshed. Display controls still work through your current connection.' : '';
    } else if (unavailable) {
      label = 'Status unavailable';
      stateClass = 'stale';
      issue = current.error || 'The Pi cannot report its network state right now. Display controls still work through your current connection.';
      if (retained) issue += ' Last known connection details are shown.';
    } else if (current?.hotspot?.state === 'active') {
      label = 'Hotspot active';
      stateClass = 'active';
    } else if (current?.hotspot?.state === 'inactive') {
      label = 'Hotspot inactive';
      issue = 'The display’s Wi-Fi is configured but is not broadcasting. You can continue using the current connection.';
    } else if (current?.hotspot?.state === 'not_configured') {
      label = 'Not set up';
      issue = 'Direct Wi-Fi has not been set up on this Pi. You can still control the display through its current local-network connection.';
    } else if (state.networkLoading) label = 'Checking';
    $('networkState').className = `network-state ${stateClass}`;
    setText('networkStateLabel', label);
    setText('networkIssue', issue);
    $('networkIssue').hidden = !issue;
    setText('networkSecurity', hotspot.security === 'WPA2-Personal' ? 'Password protected · WPA2' : state.networkSsid ? 'Protection not reported' : 'Network protection appears after setup.');
    setText('networkAddressHelp', retained || stale ? 'Last received address. Reconnect and refresh to verify availability.' : 'Open this address after joining the display’s Wi-Fi.');
    const bootState = hotspot.boot_enabled === true ? 'Starts at boot when saved Wi-Fi is unavailable' : hotspot.boot_enabled === false ? 'Automatic hotspot start is off' : 'Automatic start status unavailable';
    setText('networkBootState', hotspot.configured ? `${retained ? 'Last known: ' : ''}${bootState}` : hotspot.state === 'not_configured' ? 'Direct Wi-Fi setup required' : display ? 'Automatic start status unavailable' : 'Waiting for network details');
    const checked = display?.checked_at ? new Date(display.checked_at) : null;
    setText('networkChecked', checked && Number.isFinite(checked.getTime()) ? `${retained ? 'Last known check' : 'Checked'} ${checked.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : 'Not checked yet');

    const items = (Array.isArray(display?.interfaces) ? display.interfaces : []).filter((item) => item.type !== 'loopback' && item.name !== 'lo').map((item) => ({
      name: item.name, type: item.type, state: item.state, connection: item.connection,
      urls: [...new Set((Array.isArray(item.urls) ? item.urls : []).map(webAddress).filter((url) => url && url !== state.networkUrl))],
    })).filter((item) => item.urls.length > 0);
    const key = JSON.stringify({ hostname: display?.hostname, retained, stale, items });
    if (key !== state.networkInterfaceKey) {
      state.networkInterfaceKey = key;
      const focused = $('networkInterfaceList').contains(document.activeElement);
      $('networkInterfaceList').replaceChildren();
      setText('networkHostname', typeof display?.hostname === 'string' ? display.hostname : '');
      for (const item of items) {
        const row = document.createElement('li');
        const heading = document.createElement('div');
        heading.className = 'network-interface-heading';
        const name = document.createElement('strong');
        const typeName = ['wifi', '802-11-wireless'].includes(item.type) ? 'Wi-Fi' : ['ethernet', '802-3-ethernet'].includes(item.type) ? 'Ethernet' : 'Local connection';
        name.textContent = item.connection ? `${typeName} · ${item.connection}` : typeName;
        const note = document.createElement('span');
        note.textContent = retained || stale ? 'Last known' : String(item.state || 'State unknown');
        heading.append(name, note);
        row.append(heading);
        for (const url of item.urls) {
          const line = document.createElement('div');
          line.className = 'network-interface-address';
          const address = document.createElement('span');
          address.textContent = url;
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'text-button';
          button.textContent = 'Copy';
          button.setAttribute('aria-label', `Copy ${typeName} address ${url}`);
          button.addEventListener('click', () => copyText(url, 'Control address'));
          line.append(address, button);
          row.append(line);
        }
        $('networkInterfaceList').append(row);
      }
      $('networkInterfacesDetails').hidden = items.length === 0;
      if (focused) ($('networkInterfaceList').querySelector('button') || $('network').querySelector('button'))?.focus({ preventScroll: true });
    }
  }

  async function refreshNetwork() {
    if (!state.connected || state.networkLoading || $('authDialog').open) return;
    state.networkLoading = true;
    updateAvailability();
    renderNetwork();
    try {
      const data = await request('/api/network');
      if (activeView() === 'network' && !state.wifiJoining) {
        try {
          const join = await request('/api/network/join');
          if (!state.wifiJoining) state.wifiJoin = { mode: state.wifiJoin?.mode, ...join };
        }
        catch (_) { state.wifiJoin = null; }
      }
      state.network = data;
      state.networkError = '';
      state.networkStale = false;
      if (data.available && data.hotspot?.state !== 'unavailable') state.lastKnownNetwork = data;
    } catch (error) {
      state.networkError = error.message;
      state.networkStale = true;
      if (error.status === 401 || error.status === 403) handleFailure(error);
    } finally {
      state.networkLoading = false;
      renderNetwork();
      updateAvailability();
    }
  }

  async function pollNetwork() {
    try { if (!document.hidden) await refreshNetwork(); }
    finally { state.networkTimer = setTimeout(pollNetwork, document.hidden ? 30000 : 10000); }
  }

  function renderPreviewHealth() {
    const status = state.status || {};
    const output = status.output;
    let caption, stale = false;
    if (!state.connected) {
      caption = state.frameUrl ? 'Connection lost · last received frame' : 'Waiting for device';
      stale = true;
    } else if (state.previewProblem) {
      caption = state.previewProblem;
      stale = true;
    } else if ((output && !output.healthy) || status.output_error || status.running === false) {
      const labels = { starting: 'Waiting for renderer', stalled: 'Rendering stalled', error: 'Output error', stopped: 'Renderer stopped' };
      const age = Number(output?.last_frame_age_seconds);
      caption = `${labels[output?.state] || 'Output unavailable'} · last successful frame${output?.last_frame_age_seconds != null && Number.isFinite(age) ? ` ${Math.floor(age)}s ago` : ''}`;
      stale = true;
    } else if (!state.frameUrl) {
      caption = 'Waiting for the first rendered frame';
      stale = true;
    } else {
      caption = !status.power ? 'Output off · black frame' : status.mode === 'simulator' ? 'Live simulator frame · no physical LED output' : 'Live rendered frame · physical output requires a panel check';
    }
    $('displayStage').classList.toggle('frame-stale', stale);
    $('previewIndicator').classList.toggle('active', !stale);
    setText('previewCaption', caption);
  }

  function openAuth(message = '') {
    state.connected = false;
    state.networkStale = true;
    $('authError').textContent = message;
    $('connectionText').textContent = 'Sign-in required';
    if ($('accessDialog').open) $('accessDialog').close();
    $('connection').className = 'status-pill offline';
    $('connectionIssue').hidden = true;
    if (!$('authDialog').open) {
      $('controlKey').value = '';
      $('authDialog').showModal();
    }
    renderNetwork();
    renderPreviewHealth();
    updateAvailability();
  }

  function setConnection(connected, detail = '') {
    const wasConnected = state.connected;
    state.connected = connected;
    $('connection').className = `status-pill ${connected ? 'online' : 'offline'}`;
    const applying = (state.panelApplyBusy && ['requesting', 'waiting'].includes(state.panelApplyPhase)) || ['queued', 'applying'].includes(state.panelState?.apply?.state);
    const label = connected ? 'Connected' : applying ? 'Applying · reconnecting' : 'Reconnecting';
    if ($('connectionText').textContent !== label) $('connectionText').textContent = label;
    $('connectionIssue').hidden = connected || $('authDialog').open;
    if (!connected) {
      state.networkStale = true;
      setText('connectionIssueTitle', applying ? 'The display is restarting' : 'Connection unavailable');
      $('connectionIssue').classList.toggle('notice-warning', applying);
      $('connectionIssue').classList.toggle('notice-error', !applying);
      $('connectionDetail').textContent = applying ? 'This page will reconnect and check whether the new setup was applied or the previous setup was restored.' : detail || 'Checking the Raspberry Pi connection.';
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
    renderNetwork();
    renderPreviewHealth();
    if (connected && !wasConnected && !state.networkLoading) {
      clearTimeout(state.networkTimer);
      state.networkTimer = setTimeout(pollNetwork, 0);
    }
    if (connected && !wasConnected) {
      loadPanelOptions();
      loadPanelProfiles();
      clearTimeout(state.panelStateTimer);
      state.panelStateTimer = setTimeout(pollPanelState, 0);
      queuePanelValidation(0);
    }
    updateAvailability();
  }

  function handleFailure(error, showToast = false) {
    if (error.status === 401 || error.status === 403) {
      if (state.accessSaving) return;
      state.token = '';
      rememberToken('');
      openAuth('Please sign in again.');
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

  function populateDraftFields() {
    if (!state.draft) return;
    document.querySelectorAll('[data-path]').forEach((field) => {
      const value = pathValue(state.draft, field.dataset.path);
      if (field.type === 'checkbox') field.checked = Boolean(value);
      else {
        if (field.tagName === 'SELECT' && value !== undefined && ![...field.options].some((option) => option.value === String(value))) {
          const option = document.createElement('option');
          option.value = String(value);
          option.textContent = `Current: ${String(value) || 'standard'}`;
          field.append(option);
        }
        field.value = value ?? '';
      }
    });
  }

  function populatePanelCatalog() {
    const catalog = state.panelOptions;
    if (!catalog) return;
    document.querySelectorAll('[data-catalog]').forEach((field) => {
      const selected = state.draft ? pathValue(state.draft, field.dataset.path) : field.value;
      const choices = catalog.choices?.[field.dataset.catalog] || [];
      field.replaceChildren();
      for (const item of choices) {
        const option = document.createElement('option');
        option.value = String(item.value);
        option.textContent = `${item.label}${item.available === false ? ' · not in this build' : ''}`;
        option.disabled = item.available === false;
        field.append(option);
      }
      if (selected !== undefined && ![...field.options].some((option) => option.value === String(selected))) {
        const option = document.createElement('option');
        option.value = String(selected);
        option.textContent = `Unsupported value: ${selected}`;
        option.disabled = true;
        field.append(option);
      }
      field.value = selected ?? '';
    });
    for (const [name, limits] of Object.entries(catalog.bounds || {})) {
      const field = [...document.querySelectorAll('[data-path]')].find((item) => item.dataset.path === `panels.${name}`);
      if (!field) continue;
      for (const [key, attribute] of [['min', 'min'], ['max', 'max'], ['step', 'step'], ['max_length', 'maxlength']]) {
        if (limits[key] != null) field.setAttribute(attribute, String(limits[key]));
      }
    }
    document.querySelectorAll('[data-note]').forEach((node) => { node.textContent = catalog.field_notes?.[node.dataset.note] || ''; });
    const selectedMapper = $('mapperChoice').value;
    $('mapperChoice').replaceChildren();
    for (const mapper of catalog.pixel_mappers || []) {
      const option = document.createElement('option');
      option.value = mapper.name;
      option.textContent = mapper.label;
      $('mapperChoice').append(option);
    }
    if ([...$('mapperChoice').options].some((option) => option.value === selectedMapper)) $('mapperChoice').value = selectedMapper;
    updateMapperHelp(true);
    setText('panelDriverBuild', `${catalog.driver?.name || 'Matrix driver'} · ${String(catalog.driver?.revision || '').slice(0, 12)} · ${catalog.driver?.target || ''}`);
    $('panelLockedOptions').replaceChildren();
    for (const item of [...(catalog.locked_options || []), ...(catalog.unavailable_options || [])]) {
      const li = document.createElement('li');
      const name = document.createElement('strong');
      name.textContent = item.name;
      li.append(name, document.createTextNode(` — ${item.reason}`));
      $('panelLockedOptions').append(li);
    }
    updatePanelBasics();
  }

  function updateMapperHelp(setExample = false) {
    const item = state.panelOptions?.pixel_mappers?.find((mapper) => mapper.name === $('mapperChoice').value);
    if (!item) return;
    if (setExample) $('mapperStage').value = item.example;
    setText('mapperDescription', `${item.description} Parameters: ${item.parameters}.`);
  }

  function panelPreset(panels) {
    const mapper = panels.pixel_mapper.trim();
    if (!mapper && panels.chain_length === 1 && panels.parallel === 1) return 'single';
    if (!mapper && panels.chain_length === 2 && panels.parallel === 1) return 'two_horizontal';
    if ((!mapper && panels.chain_length === 1 && panels.parallel === 2) || (mapper === 'V-mapper' && panels.chain_length === 2 && panels.parallel === 1)) return 'two_vertical';
    if ((!mapper && panels.chain_length === 7 && panels.parallel === 2) || (mapper === 'U-mapper' && panels.chain_length === 14 && panels.parallel === 1)) return 'wall';
    return 'custom';
  }

  function updatePanelBasics() {
    if (!state.draft) return;
    const panels = state.draft.panels;
    const preset = panelPreset(panels);
    document.querySelectorAll('[data-panel-preset]').forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.panelPreset === preset)));
    const size = `${panels.cols}x${panels.rows}`;
    $('panelResolutionPreset').value = [...$('panelResolutionPreset').options].some((option) => option.value === size) ? size : 'custom';
    const mapper = panels.pixel_mapper.trim();
    $('panelWiring').value = mapper === '' ? 'direct' : mapper === 'V-mapper' ? 'vertical' : mapper === 'U-mapper' ? 'u' : 'advanced';
    const wiringHelp = {
      direct: 'Each output drives one straight row. Two vertical panels use one panel on each of two parallel outputs.',
      vertical: 'Each chain becomes a column. Two vertical panels can use one output and a chain of two; alternating panels are not flipped automatically.',
      u: 'Each chain folds into two rows. Match the physical return-row orientation to the U layout; use the preview and orientation test.',
      advanced: 'The custom pipeline below determines the final arrangement. Review the server-validated dimensions and panel placements.',
    };
    setText('panelWiringHelp', wiringHelp[$('panelWiring').value]);
    const selectedMapping = state.panelOptions?.choices?.mapping?.find((item) => item.value === panels.mapping);
    if (selectedMapping) $('parallel').max = String(selectedMapping.max_parallel);
    const directOption = [...$('panelWiring').options].find((option) => option.value === 'direct');
    const directUnavailable = selectedMapping?.max_parallel === 1 && ['two_vertical', 'wall'].includes(preset);
    directOption.disabled = directUnavailable;
    directOption.textContent = directUnavailable ? 'Straight rows · requires two parallel outputs' : 'Straight rows · one row per output';
    if (directUnavailable && $('panelWiring').value === 'direct') {
      setText('panelWiringHelp', `This arrangement needs two parallel outputs. The selected adapter supports one; choose ${preset === 'wall' ? 'U-shaped fold' : 'Vertical stack'} for a single chain, or select a compatible adapter.`);
    }
    for (const [choice, value, id] of [['mapping', panels.mapping, 'mappingHelp'], ['multiplexing', panels.multiplexing, 'multiplexingHelp'], ['row_address_type', panels.row_address_type, 'rowAddressHelp']]) {
      const selected = state.panelOptions?.choices?.[choice]?.find((item) => item.value === value);
      setText(id, selected?.description || 'Loading available driver options…');
    }
    const capabilities = state.panelOptions?.capabilities;
    const nativeUnavailable = capabilities && (!capabilities.native_available || !capabilities.board_supported);
    const nativeOption = [...$('panelBackend').options].find((option) => option.value === 'hub75');
    if (nativeOption) nativeOption.disabled = Boolean(nativeUnavailable);
    setText('panelNativeHelp', !capabilities ? 'Checking available output support…' : nativeUnavailable ? capabilities.reason || 'Native panel output is not available on this installation. Simulator setup and preview remain available.' : 'Hardware support is installed. Panel settings can be applied directly from this dashboard.');
    setText('panelSetupSummary', panels.backend === 'hub75' ? 'HUB75 RGB output' : 'Simulator output');
  }

  function drawDraftLayout(layout) {
    const key = JSON.stringify(layout || null);
    if (key === state.draftLayoutKey) return;
    state.draftLayoutKey = key;
    const svg = $('draftLayoutSvg');
    svg.replaceChildren();
    if (!layout) return;
    const ns = 'http://www.w3.org/2000/svg';
    svg.setAttribute('viewBox', `0 0 ${layout.width} ${layout.height}`);
    svg.setAttribute('aria-label', `${layout.physical_panel_count} physical panels on a ${layout.width} by ${layout.height} pixel canvas${layout.approximate ? '; panel bounds are approximate' : ''}`);
    const colours = ['#ff2d55', '#00d4ff', '#ff9500'];
    for (const panel of layout.panels || []) {
      if (panel.discarded || ![panel.x, panel.y, panel.width, panel.height].every(Number.isFinite) || panel.width <= 0 || panel.height <= 0) continue;
      const group = document.createElementNS(ns, 'g');
      const title = document.createElementNS(ns, 'title');
      title.textContent = `Chain ${panel.chain + 1}, panel ${panel.index + 1}${panel.rotation != null ? ` · ${panel.rotation}°` : ''}${panel.mirrored ? ' · mirrored' : ''}${panel.approximate ? ' · approximate bounds' : ''}`;
      group.append(title);
      const rectangle = document.createElementNS(ns, 'rect');
      for (const name of ['x', 'y', 'width', 'height']) rectangle.setAttribute(name, String(panel[name]));
      rectangle.setAttribute('fill', '#1d1d23');
      rectangle.setAttribute('stroke', colours[panel.chain % colours.length]);
      rectangle.setAttribute('stroke-width', String(Math.max(.5, Math.min(panel.width, panel.height) / 64)));
      if (panel.approximate) rectangle.setAttribute('stroke-dasharray', '3 2');
      group.append(rectangle);
      const text = document.createElementNS(ns, 'text');
      text.setAttribute('x', String(panel.x + panel.width / 2));
      text.setAttribute('y', String(panel.y + panel.height / 2));
      text.setAttribute('text-anchor', 'middle');
      text.setAttribute('dominant-baseline', 'central');
      text.setAttribute('fill', '#f5f5f7');
      text.setAttribute('font-size', String(Math.max(3, Math.min(panel.width / 5, panel.height / 4, 32))));
      text.setAttribute('font-family', 'monospace');
      text.textContent = `${panel.chain + 1}:${panel.index + 1}`;
      group.append(text);
      if (!panel.approximate && Number.isFinite(panel.rotation)) {
        let corner = panel.mirrored ? [1, 0] : [0, 0];
        for (let turn = 0; turn < panel.rotation / 90; turn += 1) corner = [1 - corner[1], corner[0]];
        const marker = document.createElementNS(ns, 'rect');
        marker.setAttribute('x', String(panel.x + (corner[0] ? Math.max(1, panel.width - 3) : 1)));
        marker.setAttribute('y', String(panel.y + (corner[1] ? Math.max(1, panel.height - 3) : 1)));
        marker.setAttribute('width', '2');
        marker.setAttribute('height', '2');
        marker.setAttribute('fill', '#00ff00');
        marker.setAttribute('class', 'panel-orientation-marker');
        group.append(marker);
      }
      svg.append(group);
    }
  }

  function renderPanelReview() {
    if (!state.draft) return;
    const signature = JSON.stringify(state.draft);
    const panelSignature = JSON.stringify(state.draft.panels);
    const currentValidation = signature === state.panelValidationSignature;
    const layout = panelSignature === state.panelLayoutSignature ? state.panelValidation?.layout : null;
    const active = state.panelState?.layout || state.status?.panel_layout;
    setText('activePanelDimensions', active ? `${active.width} × ${active.height}` : state.status ? `${state.status.width} × ${state.status.height}` : '— × —');
    setText('activePanelCount', active ? `${active.physical_panel_count} physical panels · ${state.panelState?.active?.panels?.backend || state.status?.mode || 'active'}` : 'Waiting for active setup');
    setText('draftPanelDimensions', layout ? `${layout.width} × ${layout.height}` : '— × —');
    setText('draftPanelCount', layout ? `${layout.physical_panel_count} physical panels${layout.approximate ? ' · approximate bounds' : ''}` : 'Awaiting validation');
    const previewCurrent = state.panelPreviewUrl && state.panelPreviewSignature === signature;
    $('draftPanelPreview').hidden = !previewCurrent;
    $('draftLayoutSvg').hidden = Boolean(previewCurrent) || !layout;
    $('draftLayoutEmpty').hidden = Boolean(layout || previewCurrent);
    drawDraftLayout(layout);
    setText('draftLayoutCaption', previewCurrent ? `Rendered draft preview · physical output is unchanged${layout?.approximate ? ' · panel bounds are approximate' : ''}` : layout ? `Labels show chain:panel; panel 1 is nearest the Pi. ${layout.approximate ? 'Outlines are approximate; check the warnings below.' : 'Green marks each panel’s original top-left corner. Preview only.'}` : 'Preview only · no changes to physical output');
    const valid = currentValidation && !state.panelValidationError;
    const needsConfirmation = state.draft.panels.backend === 'hub75' && !state.draft.panels.confirmed;
    const text = state.panelValidating ? 'Checking panel setup…' : state.panelValidationError ? state.panelValidationError : valid ? needsConfirmation ? 'Preview is ready. Confirm the connected hardware before saving or applying.' : 'Setup validated. Review the arrangement before applying.' : !state.connected ? 'Reconnect to validate this draft.' : 'Draft changed. Waiting for validation…';
    setText('panelValidationStatus', text);
    $('panelValidationStatus').className = `setup-validation ${state.panelValidationError ? 'error' : valid && !needsConfirmation ? 'ready' : ''}`;
    const warnings = currentValidation ? [...new Set([...(state.panelValidation?.warnings || []), ...(layout?.warnings || [])])] : [];
    $('panelValidationWarnings').replaceChildren();
    for (const warning of warnings) { const li = document.createElement('li'); li.textContent = warning; $('panelValidationWarnings').append(li); }
    $('panelValidationWarnings').hidden = warnings.length === 0;
    const capabilities = state.panelOptions?.capabilities;
    const nativeMissing = state.draft.panels.backend === 'hub75' && capabilities && (!capabilities.native_available || !capabilities.board_supported);
    setText('panelApplyHelp', (currentValidation && state.panelValidation?.apply_blocker) || (!capabilities ? 'Checking whether this installation can apply panel settings…' : !capabilities.apply_available || nativeMissing ? capabilities.reason || 'This installation can preview and save settings, but managed hardware apply is unavailable.' : needsConfirmation ? 'Confirm the hardware settings above, then Save & apply. All edited settings are saved together.' : 'Saves all edited settings, restarts the display, then reconnects this page automatically.'));
    renderPanelApplyState();
  }

  function focusPanelError(error) {
    const detail = Array.isArray(error.detail) ? error.detail : [];
    const location = detail.find((item) => Array.isArray(item.loc))?.loc?.filter((item) => item !== 'body' && item !== 'config').join('.');
    const field = [...document.querySelectorAll('[data-path]')].find((item) => item.dataset.path === location);
    if (!field) return;
    revealField(field);
    let parent = field.parentElement;
    while (parent) { if (parent.tagName === 'DETAILS') parent.open = true; parent = parent.parentElement; }
    field.setAttribute('aria-invalid', 'true');
    field.focus({ preventScroll: true });
    field.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  async function validatePanels(config = state.draft) {
    if (!config) throw new ApiError('Load the saved configuration first.');
    const snapshot = clone(config), signature = JSON.stringify(snapshot);
    const sequence = ++state.panelValidationSequence;
    state.panelValidating = true;
    state.panelValidationError = '';
    renderPanelReview();
    updateAvailability();
    try {
      const result = await request('/api/panels/validate', { method: 'POST', body: JSON.stringify({ config: snapshot }) });
      if (sequence === state.panelValidationSequence && JSON.stringify(state.draft) === signature) {
        state.panelValidation = result;
        state.panelValidationSignature = signature;
        state.panelLayoutSignature = JSON.stringify(snapshot.panels);
        document.querySelectorAll('[data-path][aria-invalid="true"]').forEach((field) => field.removeAttribute('aria-invalid'));
      }
      return result;
    } catch (error) {
      if (sequence === state.panelValidationSequence && JSON.stringify(state.draft) === signature) state.panelValidationError = error.message;
      throw error;
    } finally {
      if (sequence === state.panelValidationSequence) {
        state.panelValidating = false;
        renderPanelReview();
        updateAvailability();
      }
    }
  }

  function queuePanelValidation(delay = 350) {
    clearTimeout(state.panelValidationTimer);
    if (!state.draft || !state.connected || state.panelApplyBusy) return;
    if (JSON.stringify(state.draft) === state.panelValidationSignature && !state.panelValidationError) return;
    state.panelValidationError = '';
    renderPanelReview();
    state.panelValidationTimer = setTimeout(() => {
      validatePanels().catch((error) => { if (error.status === 401 || error.status === 403) handleFailure(error); });
    }, delay);
  }

  async function loadPanelOptions() {
    if (!state.connected || state.panelOptionsLoading) return;
    state.panelOptionsLoading = true;
    state.panelOptionsError = '';
    updateAvailability();
    try {
      state.panelOptions = await request('/api/panels/options');
      populatePanelCatalog();
      queuePanelValidation(0);
    } catch (error) {
      state.panelOptionsError = 'The panel setup catalog could not be loaded. Other display controls remain available.';
      if (error.status === 401 || error.status === 403) handleFailure(error);
    } finally {
      state.panelOptionsLoading = false;
      $('panelCatalogIssue').hidden = !state.panelOptionsError;
      setText('panelCatalogError', state.panelOptionsError);
      renderPanelReview();
      updateAvailability();
    }
  }

  function renderPanelApplyState() {
    const job = state.panelState?.apply;
    let title = '', message = '';
    if (state.panelApplyBusy) {
      const phases = { validating: 'Checking setup', saving: 'Saving setup', requesting: 'Applying setup', waiting: 'Applying setup · reconnecting' };
      title = phases[state.panelApplyPhase] || 'Applying setup';
      message = state.panelApplyPhase === 'waiting' ? 'The display may go offline briefly. Keep this page open; it will verify the result after reconnecting.' : 'Your current settings are being checked before the display restarts.';
    } else if (state.panelApplyPhase === 'unconfirmed') {
      title = 'Apply result not confirmed';
      message = state.panelApplyError;
    } else if (state.panelApplyError) {
      title = 'Setup could not be applied';
      message = state.panelApplyError;
    } else if (job?.state === 'rolled_back') {
      title = 'Previous setup restored';
      message = job.message || 'The attempted setup did not start successfully. The previous working settings were restored.';
    } else if (job?.state === 'failed') {
      title = 'Setup could not be applied';
      message = job.message || 'Review the settings and device diagnostics before trying again.';
    } else if (job?.state === 'applied') {
      title = 'Panel setup applied';
      message = job.message || 'The display is running with its applied settings. Use the orientation test to check the connected panels.';
    } else if (job?.state === 'queued' || job?.state === 'applying') {
      title = 'Panel setup is being applied';
      message = job.message || 'A setup change is in progress. This page will update after the display reconnects.';
    }
    $('panelApplyNotice').hidden = !title;
    $('panelApplyNotice').classList.toggle('error', Boolean(state.panelApplyError || ['rolled_back', 'failed'].includes(job?.state)));
    setText('panelApplyTitle', title);
    setText('panelApplyMessage', message);
    $('reviewAttemptButton').hidden = !state.panelAttemptedConfig || state.panelApplyBusy || !(state.panelApplyError || ['rolled_back', 'failed'].includes(job?.state));
  }

  async function refreshPanelState() {
    if (!state.connected || state.panelStateLoading || $('authDialog').open) return;
    state.panelStateLoading = true;
    try {
      const previousJob = state.panelState?.apply;
      const result = await request('/api/panels/state');
      state.panelState = result;
      const job = result.apply;
      const matches = state.panelApplyExpectedJob ? job?.job_id === state.panelApplyExpectedJob : job?.job_id && job.job_id !== state.panelApplyPreviousJob && job.revision === state.panelApplyRevision;
      if (['waiting', 'unconfirmed'].includes(state.panelApplyPhase) && matches && ['applied', 'rolled_back', 'failed'].includes(job.state)) {
        state.panelApplyBusy = false;
        state.panelApplyPhase = '';
        state.panelApplyError = job.state === 'failed' ? job.message || 'The setup could not be applied.' : '';
        if (!state.dirty) await loadConfiguration();
        if (job.state === 'applied') toast('Panel setup applied. Check the connected panels with the orientation test.');
        else toast(job.state === 'rolled_back' ? 'The previous setup was restored. Review the attempted settings before trying again.' : state.panelApplyError, true);
      } else if (!state.panelApplyBusy && !state.dirty && previousJob?.job_id === job?.job_id && ['queued', 'applying'].includes(previousJob?.state) && ['applied', 'rolled_back', 'failed'].includes(job?.state)) {
        await loadConfiguration();
      }
      renderPanelReview();
      updateRestartNotice();
    } catch (error) {
      if (error.status === 401 || error.status === 403) handleFailure(error);
    } finally { state.panelStateLoading = false; updateAvailability(); }
  }

  async function pollPanelState() {
    try {
      if (state.panelApplyBusy && state.panelApplyPhase === 'waiting' && Date.now() - state.panelApplyStarted > 270000) {
        state.panelApplyBusy = false;
        state.panelApplyPhase = 'unconfirmed';
        state.panelApplyError = 'The apply result could not be confirmed. Reconnect to the display and check its current setup before retrying.';
        renderPanelReview();
        updateAvailability();
      }
      if (!document.hidden || state.panelApplyBusy) await refreshPanelState();
    } finally {
      clearTimeout(state.panelStateTimer);
      state.panelStateTimer = setTimeout(pollPanelState, state.panelApplyBusy ? 1000 : document.hidden ? 15000 : 5000);
    }
  }

  async function previewPanelSetup() {
    if (!state.draft || !state.connected || state.panelPreviewBusy || state.panelApplyBusy) return;
    if (showInvalidField()) return;
    const snapshot = clone(state.draft), signature = JSON.stringify(snapshot);
    state.panelPreviewBusy = true;
    updateAvailability();
    try {
      await validatePanels(snapshot);
      const blob = await request('/api/panels/preview', { method: 'POST', body: JSON.stringify({ config: snapshot }), image: true });
      if (JSON.stringify(state.draft) !== signature) { toast('The draft changed while previewing. Preview the updated setup again.'); return; }
      const previous = state.panelPreviewUrl;
      state.panelPreviewUrl = URL.createObjectURL(blob);
      state.panelPreviewSignature = signature;
      $('draftPanelPreview').src = state.panelPreviewUrl;
      if (previous) URL.revokeObjectURL(previous);
      renderPanelReview();
    } catch (error) { focusPanelError(error); if (error.status === 401 || error.status === 403) handleFailure(error); else toast(error.message, true); }
    finally { state.panelPreviewBusy = false; updateAvailability(); }
  }

  async function applyPanelSetup() {
    if (!state.draft || !state.connected || state.panelApplyBusy || state.saving) return;
    if (showInvalidField()) return;
    const capabilities = state.panelOptions?.capabilities;
    if (!capabilities?.apply_available || (state.draft.panels.backend === 'hub75' && (!capabilities.native_available || !capabilities.board_supported))) {
      toast(capabilities?.reason || 'Managed setup apply is not available on this installation.', true); return;
    }
    state.panelApplyBusy = true;
    state.panelApplyPhase = 'validating';
    state.panelApplyError = '';
    state.panelApplyExpectedJob = null;
    state.panelApplyPreviousJob = state.panelState?.apply?.job_id || null;
    clearTimeout(state.panelValidationTimer);
    updateAvailability();
    renderPanelReview();
    try {
      const validated = await validatePanels();
      if (validated.apply_blocker) throw new ApiError(validated.apply_blocker);
      if (validated.confirmation_required) {
        state.panelApplyBusy = false;
        state.panelApplyPhase = '';
        updateAvailability();
        toast('Confirm the panel, adapter and scan settings before applying hardware output.', true);
        $('hardwareConfirmed').focus();
        return;
      }
      state.draft = clone(validated.config);
      state.panelAttemptedConfig = clone(state.draft);
      populateDraftFields();
      setDirty();
      if (state.dirty) {
        state.panelApplyPhase = 'saving';
        state.saving = true;
        updateAvailability();
        renderPanelReview();
        const saved = await request('/api/config', { method: 'PUT', body: JSON.stringify({ config: state.draft, revision: state.revision }) });
        populateForm(saved);
        state.saving = false;
      }
      state.panelApplyRevision = state.revision;
      state.panelApplyStarted = Date.now();
      state.panelApplyPhase = 'requesting';
      renderPanelReview();
      const job = await request('/api/panels/apply', { method: 'POST', body: JSON.stringify({ revision: state.revision }) });
      state.panelApplyExpectedJob = job.job_id || null;
      state.panelApplyRevision = job.revision || state.revision;
      state.panelApplyPhase = 'waiting';
      state.panelState = { ...(state.panelState || {}), apply: job };
      clearTimeout(state.panelStateTimer);
      state.panelStateTimer = setTimeout(pollPanelState, 250);
    } catch (error) {
      if (!error.status && state.panelApplyPhase === 'requesting') {
        // A restart can interrupt the acknowledgement. Observe its result;
        // never submit the privileged apply request again automatically.
        state.panelApplyPhase = 'waiting';
        setConnection(false, 'The display is restarting. This page will reconnect automatically.');
        clearTimeout(state.panelStateTimer);
        state.panelStateTimer = setTimeout(pollPanelState, 1000);
      } else {
        state.panelApplyBusy = false;
        state.panelApplyPhase = '';
        state.panelApplyError = error.message;
        if (isRevisionConflict(error)) state.conflict = true;
        updateAvailability();
        focusPanelError(error);
        if (error.status === 401 || error.status === 403) handleFailure(error);
        else toast(isRevisionConflict(error) ? 'Settings changed in another session. Your edits are kept here; reload the latest settings before applying.' : error.message, true);
        if (error.status === 409) await refreshPanelState();
      }
    } finally { state.saving = false; renderPanelReview(); updateAvailability(); }
  }
  function diagnosticName(pattern) {
    return { grid: 'Orientation grid', sequence: 'Automatic sequence', red: 'Red', green: 'Green', blue: 'Blue', white: 'White', checkerboard: 'Checkerboard', rows: 'Moving rows', columns: 'Moving columns' }[pattern] || 'Panel';
  }

  function updateDiagnosticPattern() {
    const pattern = $('testPattern').value;
    $('testSeconds').min = pattern === 'sequence' ? '8' : '1';
    if (pattern === 'sequence' && Number($('testSeconds').value) < 8) $('testSeconds').value = '16';
    setText('testPatternHelp', {
      grid: 'Check chain numbers, panel numbers and orientation.',
      sequence: 'Runs red, green, blue, white, orientation grid, checkerboard, rows and columns. Each stage gets an equal share of the total duration; allow at least 8 seconds.',
      red: 'Check the red channel and look for missing or swapped colours.',
      green: 'Check the green channel and look for missing or swapped colours.',
      blue: 'Check the blue channel and look for missing or swapped colours.',
      white: 'Check whether all three colour channels light together.',
      checkerboard: 'Check alternating 8 × 8 pixel blocks for mapping artifacts.',
      rows: 'Follow a moving horizontal line across logical canvas rows to check image mapping.',
      columns: 'Follow a moving vertical line across logical canvas columns to check image mapping.',
    }[pattern]);
  }

  function renderDiagnosticStatus(status, previousTest) {
    const layout = status.panel_layout;
    const key = JSON.stringify(layout || null);
    if (key !== state.diagnosticTargetKey) {
      state.diagnosticTargetKey = key;
      const selected = $('testTarget').value;
      const all = document.createElement('option');
      all.value = ''; all.textContent = 'Whole display';
      $('testTarget').replaceChildren(all);
      if (layout && !layout.approximate) {
        for (const panel of layout.panels || []) {
          if (panel.discarded || panel.approximate || panel.width <= 0 || panel.height <= 0) continue;
          const option = document.createElement('option');
          option.value = `${panel.chain}:${panel.index}`;
          option.textContent = `Chain ${panel.chain + 1} · panel ${panel.index + 1}`;
          $('testTarget').append(option);
        }
      }
      if ([...$('testTarget').options].some((option) => option.value === selected)) $('testTarget').value = selected;
      setText('testTargetHelp', !layout ? 'Waiting for the active panel arrangement.' : layout.approximate ? 'This mapper has approximate or split panel bounds. Test the whole display; individual panel targeting is unavailable.' : 'Targets follow the active setup. Unselected panels stay dark during the test.');
    }
    const diagnostic = status.diagnostic;
    $('diagnosticProgress').hidden = !diagnostic;
    if (diagnostic) {
      const percent = Math.max(0, Math.min(100, Number(diagnostic.elapsed_seconds) / Math.max(0.1, Number(diagnostic.duration_seconds)) * 100));
      $('diagnosticProgressBar').value = percent;
      const step = Number(diagnostic.step_index) + 1;
      const total = Number(diagnostic.step_count);
      setText('diagnosticStep', `${step} / ${total}`);
      const target = diagnostic.target ? `chain ${diagnostic.target.chain + 1}, panel ${diagnostic.target.index + 1}` : 'whole display';
      const stage = total > 1 ? `Stage ${step}/${total} · ` : '';
      setText('testFeedback', `${stage}${diagnosticName(diagnostic.current_pattern)} · ${target} · ${Math.max(0, Math.ceil(Number(diagnostic.remaining_seconds) || 0))}s remaining. Normal scene output returns automatically.`);
    } else if (status.test_pattern) {
      setText('testFeedback', `${diagnosticName(status.test_pattern)} test active · ${Math.max(0, Math.ceil(Number(status.test_remaining_seconds) || 0))}s remaining. Normal scene output returns automatically.`);
    } else if (previousTest) setText('testFeedback', 'Test completed. Normal scene output restored.');
  }

  function selectedPanelProfile() {
    return state.panelProfiles?.profiles.find((profile) => profile.id === $('panelProfileSelect').value);
  }

  function renderPanelProfiles() {
    const selected = $('panelProfileSelect').value;
    const placeholder = document.createElement('option');
    placeholder.value = ''; placeholder.textContent = 'New profile';
    $('panelProfileSelect').replaceChildren(placeholder);
    for (const profile of state.panelProfiles?.profiles || []) {
      const option = document.createElement('option');
      option.value = profile.id; option.textContent = profile.name;
      $('panelProfileSelect').append(option);
    }
    if (state.panelProfiles?.profiles.some((profile) => profile.id === selected)) $('panelProfileSelect').value = selected;
    const count = state.panelProfiles?.profiles.length;
    setText('panelProfilesSummary', count == null ? 'Reuse a complete panel setup' : `${count} / ${state.panelProfiles.max_profiles} profiles saved on this controller`);
    renderPanelProfileDetail();
  }

  function renderPanelProfileDetail(fillFields = false) {
    const profile = selectedPanelProfile();
    if (fillFields) {
      $('panelProfileName').value = profile?.name || '';
      $('panelProfileNotes').value = profile?.notes || '';
    }
    setText('panelProfileDetail', profile ? `${profile.panels.cols} × ${profile.panels.rows} px per panel · ${profile.panels.chain_length} per chain × ${profile.panels.parallel} output(s) · ${profile.panels.mapping}. Loading keeps your current output driver and clears hardware confirmation.` : 'Profiles keep the current output driver and require a fresh hardware confirmation when loaded.');
    updateAvailability();
  }

  async function loadPanelProfiles() {
    if (!state.connected || state.panelProfilesBusy) return;
    state.panelProfilesBusy = true;
    updateAvailability();
    try {
      state.panelProfiles = await request('/api/panels/profiles');
      state.panelProfilesError = ''; state.panelProfilesConflict = false;
      renderPanelProfiles();
      setText('panelProfilesFeedback', state.panelProfiles.profiles.length ? 'Choose a profile to load, update or delete it.' : 'No profiles yet. Name the current panel draft to save your first setup.');
    } catch (error) {
      state.panelProfilesError = error.message;
      setText('panelProfilesFeedback', `Profiles unavailable: ${error.message}`);
      if (error.status === 401 || error.status === 403) handleFailure(error);
    } finally { state.panelProfilesBusy = false; updateAvailability(); }
  }

  async function writePanelProfile(update = false) {
    if (!state.draft || !state.panelProfiles || state.panelProfilesBusy || state.panelProfilesConflict || !state.connected) return;
    const selected = selectedPanelProfile();
    if (update && !selected) return;
    const name = $('panelProfileName').value.trim(), notes = $('panelProfileNotes').value.trim();
    if (!name || name.length > 64) { toast('Enter a profile name between 1 and 64 characters.', true); $('panelProfileName').focus(); return; }
    if (!$('panelProfileNotes').reportValidity()) return;
    if (update && !await confirmReplace('Update this panel profile?', `Replace “${selected.name}” with the current panel draft and the name and notes above? The running display is unchanged.`, 'Update profile')) return;
    const knownIds = new Set(state.panelProfiles.profiles.map((profile) => profile.id));
    state.panelProfilesBusy = true;
    updateAvailability();
    try {
      const body = { revision: state.panelProfiles.revision, name, notes, panels: clone(state.draft.panels) };
      if (update) body.id = selected.id;
      state.panelProfiles = await request('/api/panels/profiles', { method: 'POST', body: JSON.stringify(body) });
      state.panelProfilesError = '';
      renderPanelProfiles();
      $('panelProfileSelect').value = update ? selected.id : state.panelProfiles.profiles.find((profile) => !knownIds.has(profile.id))?.id || '';
      renderPanelProfileDetail(true);
      setText('panelProfilesFeedback', update ? 'Profile updated. It can now be loaded into a panel draft.' : 'Panel draft saved as a profile. The running display is unchanged.');
      toast(update ? 'Panel profile updated.' : 'Panel profile saved.');
    } catch (error) { panelProfileFailure(error); }
    finally { state.panelProfilesBusy = false; updateAvailability(); }
  }

  function panelProfileFailure(error) {
    state.panelProfilesError = error.message;
    state.panelProfilesConflict = isRevisionConflict(error);
    setText('panelProfilesFeedback', state.panelProfilesConflict ? 'Profiles changed in another session. Your draft, name and notes are kept. Refresh profiles before saving or deleting again.' : error.message);
    if (error.status === 401 || error.status === 403) handleFailure(error);
    else toast(state.panelProfilesConflict ? 'Profiles changed elsewhere. Refresh the profiles list and try again.' : error.message, true);
  }

  async function loadSelectedPanelProfile() {
    const profile = selectedPanelProfile();
    if (!profile || !state.draft || state.panelProfilesBusy) return;
    if (JSON.stringify(state.draft.panels) !== JSON.stringify(state.saved?.panels) && !await confirmReplace('Load this panel profile?', `Replace your panel draft with “${profile.name}”? Scene, sensor and display settings are kept.`, 'Load profile')) return;
    editPanelDraft((panels) => {
      const backend = panels.backend;
      Object.keys(panels).forEach((key) => delete panels[key]);
      Object.assign(panels, clone(profile.panels), { backend, confirmed: false });
    });
    setText('panelProfilesFeedback', `“${profile.name}” loaded into the panel draft. Review the arrangement and confirm the hardware before Save & apply.`);
    toast('Profile loaded into the panel draft. Review it before applying.');
  }

  async function deleteSelectedPanelProfile() {
    const selected = selectedPanelProfile();
    if (!selected || state.panelProfilesBusy || state.panelProfilesConflict || !state.connected) return;
    if (!await confirmReplace('Delete this panel profile?', `Remove “${selected.name}” from this controller? Your current draft and the running display are kept.`, 'Delete profile')) return;
    state.panelProfilesBusy = true;
    updateAvailability();
    try {
      state.panelProfiles = await request('/api/panels/profiles/delete', { method: 'POST', body: JSON.stringify({ revision: state.panelProfiles.revision, id: selected.id }) });
      state.panelProfilesError = '';
      renderPanelProfiles(); renderPanelProfileDetail(true);
      setText('panelProfilesFeedback', 'Profile deleted. Your draft is unchanged.');
      toast('Panel profile deleted.');
    } catch (error) { panelProfileFailure(error); }
    finally { state.panelProfilesBusy = false; updateAvailability(); }
  }

  function placementSnapshot(editor = state.placement) {
    return editor ? JSON.stringify({ width: editor.width, height: editor.height, tiles: editor.tiles }) : '';
  }

  function placementChanged() {
    return Boolean(state.placement && placementSnapshot() !== state.placement.initial);
  }

  function placementStale() {
    return Boolean(state.placement && state.placement.baseSignature !== JSON.stringify(state.draft?.panels));
  }

  function placementSize(tile, editor = state.placement) {
    return tile.rotation % 180 ? { width: editor.panelHeight, height: editor.panelWidth } : { width: editor.panelWidth, height: editor.panelHeight };
  }

  function placementMapper(editor = state.placement) {
    return `Remap:${editor.width},${editor.height}|${editor.tiles.map((tile) => `${tile.x},${tile.y}${tile.visible ? 'nesw'[tile.rotation / 90] : 'x'}`).join('|')}`;
  }

  function placementProblem() {
    const editor = state.placement;
    if (!editor) return '';
    if (![editor.width, editor.height].every((value) => Number.isInteger(value) && value >= 1 && value <= 4096)) return 'Enter whole-number canvas dimensions from 1 to 4096 pixels.';
    if (editor.width * editor.height > 262144) return 'The canvas can contain at most 262,144 pixels. Reduce its width or height.';
    const visible = editor.tiles.filter((tile) => tile.visible);
    if (!visible.length) return 'Include at least one panel in the canvas.';
    for (const tile of editor.tiles) {
      if (![tile.x, tile.y].every((value) => Number.isInteger(value) && value >= 0 && value <= 4096)) return `Chain ${tile.chain + 1}, panel ${tile.index + 1}: enter whole-number positions from 0 to 4096.`;
      const size = placementSize(tile);
      if (tile.visible && (tile.x + size.width > editor.width || tile.y + size.height > editor.height)) return `Chain ${tile.chain + 1}, panel ${tile.index + 1} extends beyond the canvas. Move it or enlarge the canvas.`;
    }
    for (let i = 0; i < visible.length; i++) {
      const a = visible[i], as = placementSize(a);
      for (let j = i + 1; j < visible.length; j++) {
        const b = visible[j], bs = placementSize(b);
        if (a.x < b.x + bs.width && a.x + as.width > b.x && a.y < b.y + bs.height && a.y + as.height > b.y) return `Panels ${a.chain + 1}:${a.index + 1} and ${b.chain + 1}:${b.index + 1} overlap. Move them apart before using this layout.`;
      }
    }
    if (placementMapper().length > 8192) return 'This placement needs more than the driver’s 8,192-character mapper limit. Reduce the physical panel count or use a compact mapper pipeline.';
    return '';
  }

  function updateCommissioningAvailability(editingBlocked) {
    const ready = Boolean(state.draft), profile = selectedPanelProfile();
    const profileBlocked = !ready || editingBlocked || state.panelProfilesBusy;
    $('panelProfileSelect').disabled = profileBlocked || !state.panelProfiles;
    $('panelProfileName').disabled = profileBlocked;
    $('panelProfileNotes').disabled = profileBlocked;
    $('reloadPanelProfilesButton').disabled = !state.connected || state.panelProfilesBusy || editingBlocked;
    $('loadPanelProfileButton').disabled = profileBlocked || !profile;
    const writeBlocked = profileBlocked || !state.connected || !state.panelProfiles || state.panelProfilesConflict;
    $('savePanelProfileButton').disabled = writeBlocked || state.panelProfiles?.profiles.length >= state.panelProfiles?.max_profiles;
    $('updatePanelProfileButton').disabled = writeBlocked || !profile;
    $('deletePanelProfileButton').disabled = writeBlocked || !profile;
    setText('reloadPanelProfilesButton', state.panelProfilesBusy ? 'Working…' : 'Refresh profiles');
    const placementBlocked = !ready || editingBlocked || state.placementBusy;
    $('openPlacementButton').disabled = placementBlocked || !state.connected;
    setText('openPlacementButton', state.placementBusy ? 'Checking layout…' : state.placement ? 'Reload from draft' : 'Edit draft layout');
    const stale = placementStale();
    const editorBlocked = placementBlocked || stale;
    $('placementWorkspace').setAttribute('aria-busy', String(state.placementBusy));
    for (const id of ['placementWidth', 'placementHeight', 'placementSnap', 'placementX', 'placementY', 'placementRotation', 'placementVisible', 'rotatePlacementButton', 'resetPlacementButton']) $(id).disabled = editorBlocked;
    $('usePlacementButton').disabled = editorBlocked || !state.placement || !state.connected || Boolean(placementProblem());
    $('placementCanvas').classList.toggle('placement-disabled', editorBlocked);
    $('placementCanvas').setAttribute('aria-disabled', String(editorBlocked));
    $('placementPanelList').querySelectorAll('button').forEach((button) => { button.disabled = editorBlocked; });
    if (stale) setText('placementMessage', 'The panel draft changed after this editor was opened. Your editor work is kept here. Reload from draft before making more changes or using this layout.');
    else if (state.placement) setText('placementMessage', state.placementMessage || (placementChanged() ? 'Layout edits are local to this editor. Choose Use this layout to copy them into the draft.' : 'This workspace has its own copy of the draft. Using it creates one explicit Remap transform; nothing reaches the display until Save & apply.'));
  }

  async function openPlacementEditor() {
    if (!state.draft || state.placementBusy || !state.connected) return;
    if (placementChanged() && !await confirmReplace('Reload the layout editor?', 'Replace the placements in this editor with the current panel draft? The running display is unchanged.', 'Reload editor')) return;
    const snapshot = clone(state.draft), signature = JSON.stringify(snapshot.panels);
    let opened = false;
    state.placementBusy = true;
    updateAvailability();
    try {
      const result = await validatePanels(snapshot);
      if (signature !== JSON.stringify(state.draft.panels)) throw new ApiError('The panel draft changed during validation. Open the editor again.');
      const panels = result.config.panels, layout = result.layout;
      const mapper = panels.pixel_mapper.trim();
      if (layout.approximate || layout.panels.some((tile) => tile.approximate || tile.mirrored) || (mapper && !/^Remap:[^;]+$/i.test(mapper))) {
        throw new ApiError('This layout uses a mapper pipeline that the whole-panel editor cannot preserve exactly. Your pipeline is kept unchanged. Edit it in All driver options, or choose a direct arrangement to start a new layout.');
      }
      let tiles;
      if (mapper) {
        tiles = mapper.slice(mapper.indexOf(':') + 1).split('|').slice(1).map((entry, number) => {
          const match = entry.match(/^(\d+),(\d+)([neswx])$/i);
          if (!match) throw new ApiError('This Remap cannot be opened as whole panels. Use the mapper editor to review it.');
          const direction = match[3].toLowerCase();
          return { chain: Math.floor(number / panels.chain_length), index: number % panels.chain_length, x: Number(match[1]), y: Number(match[2]), rotation: Math.max(0, 'nesw'.indexOf(direction)) * 90, visible: direction !== 'x' };
        });
      } else tiles = layout.panels.map((tile) => ({ chain: tile.chain, index: tile.index, x: tile.x, y: tile.y, rotation: 0, visible: true }));
      const editor = { baseSignature: signature, panelWidth: panels.cols, panelHeight: panels.rows, width: layout.width, height: layout.height, tiles, selected: 0 };
      editor.initial = placementSnapshot(editor);
      state.placement = editor; state.placementMessage = '';
      $('placementWorkspace').hidden = false;
      opened = true;
      renderPlacementEditor();
    } catch (error) {
      state.placementMessage = error.message;
      setText('placementMessage', error.message);
      if (error.status === 401 || error.status === 403) handleFailure(error);
      else toast(error.message, true);
    } finally {
      state.placementBusy = false; updateAvailability();
      if (opened) $('placementWidth').focus({ preventScroll: true });
    }
  }

  function renderPlacementEditor() {
    const editor = state.placement;
    if (!editor) return;
    const tile = editor.tiles[editor.selected];
    const previousFocus = document.activeElement;
    const focusedList = previousFocus?.closest('#placementPanelList');
    const restoreFocus = previousFocus?.closest('#placementCanvas, #placementPanelList') && previousFocus?.dataset.placementIndex;
    const listScroll = $('placementPanelList').scrollTop;
    for (const [id, value] of [['placementWidth', editor.width], ['placementHeight', editor.height], ['placementX', tile.x], ['placementY', tile.y], ['placementRotation', tile.rotation]]) {
      if (document.activeElement !== $(id)) $(id).value = value ?? '';
    }
    $('placementVisible').checked = tile.visible;
    setText('placementSelectedLabel', `Chain ${tile.chain + 1} · panel ${tile.index + 1}`);
    const problem = placementProblem();
    setText('placementValidation', problem || `${editor.tiles.filter((item) => item.visible).length} of ${editor.tiles.length} panels visible · ${editor.width} × ${editor.height} px. Layout is ready to copy into the draft.`);
    $('placementValidation').className = `setup-validation ${problem ? 'error' : 'ready'}`;
    const svg = $('placementCanvas'), ns = 'http://www.w3.org/2000/svg';
    const make = (tag, attributes, content) => {
      const node = document.createElementNS(ns, tag);
      Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
      if (content != null) node.textContent = content;
      return node;
    };
    const width = Math.max(1, Number(editor.width) || 1), height = Math.max(1, Number(editor.height) || 1);
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    const snap = placementSnap();
    const defs = make('defs', {}), grid = make('pattern', { id: 'placementGridPattern', width: snap.x, height: snap.y, patternUnits: 'userSpaceOnUse' });
    grid.append(make('path', { d: `M ${snap.x} 0 L 0 0 0 ${snap.y}`, fill: 'none', stroke: '#ffffff', 'stroke-opacity': '.12', 'stroke-width': '.5' }));
    defs.append(grid);
    svg.replaceChildren(defs, make('rect', { width, height, fill: '#0a0a0d' }), make('rect', { width, height, fill: 'url(#placementGridPattern)' }));
    $('placementPanelList').replaceChildren();
    editor.tiles.forEach((item, number) => {
      const selected = number === editor.selected, size = placementSize(item);
      const label = `Chain ${item.chain + 1}, panel ${item.index + 1}, ${item.visible ? `X ${item.x}, Y ${item.y}, rotated ${item.rotation} degrees` : 'excluded from canvas'}`;
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'placement-panel-button';
      button.dataset.placementIndex = String(number);
      button.setAttribute('aria-label', label); button.setAttribute('aria-pressed', String(selected));
      button.textContent = `${item.chain + 1}:${item.index + 1}${item.visible ? '' : ' · off'}`;
      $('placementPanelList').append(button);
      if (!item.visible || !Number.isFinite(item.x) || !Number.isFinite(item.y)) return;
      const group = make('g', { 'data-placement-index': number, class: `placement-tile${selected ? ' selected' : ''}`, role: 'button', tabindex: selected ? 0 : -1, 'aria-pressed': selected, 'aria-label': label });
      const inset = Math.min(1, size.width / 8, size.height / 8);
      group.append(make('rect', { x: item.x + inset, y: item.y + inset, width: Math.max(1, size.width - inset * 2), height: Math.max(1, size.height - inset * 2), rx: Math.min(3, size.width / 10), class: 'placement-tile-face', 'vector-effect': 'non-scaling-stroke' }));
      const fontSize = Math.max(3, Math.min(12, size.width / 4, size.height / 3));
      group.append(make('text', { x: item.x + size.width / 2, y: item.y + size.height / 2, 'text-anchor': 'middle', 'dominant-baseline': 'central', 'font-size': fontSize, fill: '#f5f5f7', 'pointer-events': 'none' }, `${item.chain + 1}:${item.index + 1}`));
      let corner = [0, 0];
      for (let turn = 0; turn < item.rotation / 90; turn++) corner = [1 - corner[1], corner[0]];
      const margin = Math.min(5, size.width / 5, size.height / 5);
      group.append(make('circle', { cx: item.x + (corner[0] ? size.width - margin : margin), cy: item.y + (corner[1] ? size.height - margin : margin), r: Math.min(2, size.width / 10, size.height / 10), fill: '#66d78d', 'pointer-events': 'none' }));
      svg.append(group);
    });
    if (restoreFocus !== undefined && restoreFocus !== false && restoreFocus !== null) {
      const parent = focusedList ? $('placementPanelList') : svg;
      parent.querySelector(`[data-placement-index="${editor.selected}"]`)?.focus({ preventScroll: true });
    }
    $('placementPanelList').scrollTop = listScroll;
    updateAvailability();
  }

  function placementSnap() {
    return $('placementSnap').value === 'panel' ? { x: state.placement.panelWidth, y: state.placement.panelHeight } : { x: Number($('placementSnap').value), y: Number($('placementSnap').value) };
  }

  function canEditPlacement() {
    return Boolean(state.placement && !placementStale() && !state.placementBusy && !state.saving && !state.loading && !state.panelApplyBusy && !['queued', 'applying'].includes(state.panelState?.apply?.state));
  }

  function placementEdited() {
    state.placementMessage = '';
    renderPlacementEditor();
  }

  function movePlacement(x, y) {
    const editor = state.placement, tile = editor.tiles[editor.selected], size = placementSize(tile);
    tile.x = Math.max(0, Math.min(Math.max(0, editor.width - size.width), x));
    tile.y = Math.max(0, Math.min(Math.max(0, editor.height - size.height), y));
    placementEdited();
  }

  function rotatePlacement() {
    if (!canEditPlacement()) return;
    const tile = state.placement.tiles[state.placement.selected];
    tile.rotation = (tile.rotation + 90) % 360;
    placementEdited();
  }

  function placementKeydown(event) {
    if (!canEditPlacement() || event.altKey || event.ctrlKey || event.metaKey) return;
    const target = event.target.closest('[data-placement-index]');
    if (!target) return;
    const key = event.key.toLowerCase();
    if (!['arrowleft', 'arrowright', 'arrowup', 'arrowdown', 'r', 'enter', ' '].includes(key)) return;
    event.preventDefault();
    state.placement.selected = Number(target.dataset.placementIndex);
    if (key === 'r') { rotatePlacement(); return; }
    if (key === 'enter' || key === ' ') { renderPlacementEditor(); return; }
    const tile = state.placement.tiles[state.placement.selected], snap = placementSnap(), multiplier = event.shiftKey ? 10 : 1;
    movePlacement(tile.x + (key === 'arrowright' ? snap.x : key === 'arrowleft' ? -snap.x : 0) * multiplier, tile.y + (key === 'arrowdown' ? snap.y : key === 'arrowup' ? -snap.y : 0) * multiplier);
  }

  function placementPointer(event) {
    const svg = $('placementCanvas'), matrix = svg.getScreenCTM();
    if (!matrix) return null;
    const point = svg.createSVGPoint(); point.x = event.clientX; point.y = event.clientY;
    return point.matrixTransform(matrix.inverse());
  }

  async function usePlacement() {
    if (!canEditPlacement() || !state.connected) return;
    const problem = placementProblem();
    if (problem) { toast(problem, true); return; }
    const editor = state.placement, signature = editor.baseSignature, localSignature = placementSnapshot();
    const candidate = clone(state.draft);
    candidate.panels.pixel_mapper = placementMapper();
    candidate.panels.confirmed = false;
    state.placementBusy = true;
    updateAvailability();
    try {
      const result = await request('/api/panels/validate', { method: 'POST', body: JSON.stringify({ config: candidate }) });
      if (signature !== JSON.stringify(state.draft.panels) || localSignature !== placementSnapshot()) throw new ApiError('The draft or layout changed during validation. Review the editor and try again.');
      state.draft.panels.pixel_mapper = result.config.panels.pixel_mapper;
      state.draft.panels.confirmed = false;
      editor.baseSignature = JSON.stringify(state.draft.panels);
      editor.initial = placementSnapshot();
      state.placementMessage = 'Layout copied into your panel draft. Review the preview, confirm the hardware, then Save & apply when ready.';
      populateDraftFields(); setDirty();
      toast('Layout copied into the draft. Physical output is unchanged.');
    } catch (error) {
      if (error.status === 401 || error.status === 403) handleFailure(error);
      else { state.placementMessage = error.message; toast(error.message, true); }
    } finally { state.placementBusy = false; updateAvailability(); }
  }

  function fieldValue(field) {
    if (field.type === 'checkbox') return field.checked;
    if (field.type === 'number' || field.type === 'range' || field.dataset.number) return field.value === '' ? null : Number(field.value);
    return field.value;
  }

  function setDirty() {
    state.dirty = Boolean(state.draft && JSON.stringify(state.draft) !== JSON.stringify(state.saved));
    state.panelValidationError = '';
    updateDraftSummary();
    updateAvailability();
    queuePanelValidation();
  }

  function updateAvailability() {
    const ready = Boolean(state.draft);
    const applying = state.panelApplyBusy || ['queued', 'applying'].includes(state.panelState?.apply?.state);
    const editingBlocked = state.saving || state.loading || applying || state.placementBusy;
    $('configFields').disabled = !ready || editingBlocked;
    $('saveButton').disabled = !ready || !state.connected || !state.dirty || editingBlocked || state.conflict;
    $('reloadButton').disabled = !ready || !state.connected || editingBlocked;
    $('exportButton').disabled = !ready || state.saving;
    $('importButton').disabled = !ready || !state.connected || editingBlocked;
    $('addSceneButton').disabled = !ready || editingBlocked || state.draft.scenes.length >= 32;
    $('addSceneButton').title = ready && state.draft.scenes.length >= 32 ? 'A playlist can contain up to 32 scenes' : 'Add a scene to the playlist';
    $('saveBar').hidden = !state.dirty && !state.conflict;
    renderWifiJoin();
    $('refreshNetworkButton').disabled = !state.connected || state.networkLoading;
    setText('refreshNetworkLabel', state.networkLoading ? 'Checking…' : 'Refresh');
    $('diagnosticsButton').disabled = !state.connected || state.diagnosticsBusy;
    setText('diagnosticsLabel', state.diagnosticsBusy ? 'Preparing diagnostics…' : 'Download diagnostics');
    for (const id of ['pauseButton', 'nextButton', 'testButton', 'stopTestButton', 'testAppliedPanelsButton']) {
      $(id).disabled = !ready || !state.connected || state.controlBusy || editingBlocked;
    }
    $('testAppliedPanelsButton').disabled ||= !state.status?.power;
    $('testAppliedPanelsButton').title = !state.status?.power ? 'Turn output on and save before running a test' : 'Show chain and panel orientation on the active output for 10 seconds';
    $('retryPanelOptionsButton').disabled = !state.connected || state.panelOptionsLoading || applying;
    $('previewPanelsButton').disabled = !ready || !state.connected || editingBlocked || state.panelPreviewBusy;
    setText('previewPanelsButton', state.panelPreviewBusy ? 'Rendering preview…' : 'Preview setup');
    const capabilities = state.panelOptions?.capabilities;
    const nativeMissing = ready && state.draft.panels.backend === 'hub75' && (!capabilities?.native_available || !capabilities?.board_supported);
    const needsConfirmation = ready && state.draft.panels.backend === 'hub75' && !state.draft.panels.confirmed;
    $('applyPanelsButton').disabled = !ready || !state.connected || editingBlocked || state.conflict || !capabilities?.apply_available || nativeMissing || needsConfirmation;
    setText('applyPanelsLabel', applying ? 'Applying…' : state.dirty ? 'Save & apply' : 'Apply saved setup');
    $('useActivePanelsButton').disabled = !ready || !state.connected || editingBlocked || !state.panelState?.active?.panels;
    $('reviewAttemptButton').disabled = editingBlocked;
    for (const id of ['mapperChoice', 'mapperStage', 'addMapperButton']) $(id).disabled = !state.panelOptions || editingBlocked;
    $('buildRemapButton').disabled = !ready || editingBlocked;
    $('stopTestButton').disabled ||= !state.status?.test_pattern;
    $('testButton').disabled ||= !state.status?.power;
    updateCommissioningAvailability(editingBlocked);
    $('lockButton').disabled = applying || !state.connected;
    $('saveButton').firstChild.textContent = state.saving ? 'Saving…' : 'Save changes';
    $('saveBar').classList.toggle('dirty', state.dirty || state.conflict || placementChanged());
    if (state.conflict) {
      $('saveTitle').textContent = 'Saved settings changed elsewhere';
      $('saveDescription').textContent = 'Export your edits if needed, then reload the latest settings.';
    } else if (applying) {
      $('saveTitle').textContent = 'Applying panel setup';
      $('saveDescription').textContent = 'This page will verify the result after the display reconnects.';
    } else if (state.saving) {
      $('saveTitle').textContent = 'Saving to the Pi';
      $('saveDescription').textContent = 'Please wait for confirmation.';
    } else if (state.loading) {
      $('saveTitle').textContent = 'Loading saved settings';
      $('saveDescription').textContent = 'Reading the device configuration.';
    } else if (state.dirty) {
      $('saveTitle').textContent = 'Unsaved changes';
      $('saveDescription').textContent = placementChanged() ? 'Choose Use this layout to include the panel editor changes, then save the draft.' : 'Save scene and display edits here. Panel changes also need Apply in Panel setup.';
    } else if (placementChanged()) {
      $('saveTitle').textContent = 'Layout editor has changes';
      $('saveDescription').textContent = 'Choose Use this layout to copy the arrangement into your draft.';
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
      show.disabled = !state.connected || state.controlBusy || editingBlocked || !scene?.enabled || !saved?.enabled || unsaved;
      show.title = unsaved ? 'Save this scene before showing it' : !scene?.enabled ? 'Enable and save this scene first' : 'Show this scene now';
      const duplicate = card.querySelector('.scene-duplicate');
      duplicate.disabled = !ready || editingBlocked || state.draft.scenes.length >= 32;
      duplicate.title = ready && state.draft.scenes.length >= 32 ? 'A playlist can contain up to 32 scenes' : 'Create a separate copy of this scene';
    });
  }

  function updateDraftSummary() {
    if (!state.draft) return;
    const { sensor, display, scenes } = state.draft;
    $('brightnessOutput').value = `${display.brightness ?? '—'}%`;
    $('powerLabel').textContent = display.power ? 'Output on' : 'Output off';
    $('nightSummary').textContent = display.night.enabled ? `${display.night.brightness}% cap` : 'Off';
    const activeScenes = scenes.filter((scene) => scene.enabled);
    const seconds = activeScenes.reduce((total, scene) => total + (Number(scene.duration) || 0), 0);
    $('playlistSummary').textContent = `${activeScenes.length} active · ${seconds}s loop`;
    $('sensorSetupSummary').textContent = sensorNames[sensor.backend] || 'Unknown source';
    $('sensorStale').min = String(Math.max(3, (Number(sensor.poll_seconds) || 1) * 2));
    $('transitionMs').disabled = display.transition === 'none';
    $('revisionLabel').textContent = `Revision ${String(state.revision ?? '—').slice(0, 12)}`;
    updatePanelBasics();
    renderPanelReview();
    updateRestartNotice();
  }

  function updateRestartNotice() {
    const unsavedPanels = state.draft && state.saved && JSON.stringify(state.draft.panels) !== JSON.stringify(state.saved.panels);
    const visible = state.restartRequired || Boolean(unsavedPanels);
    $('restartNotice').hidden = !visible;
    if (!visible) return;
    const applying = state.panelApplyBusy || ['queued', 'applying'].includes(state.panelState?.apply?.state);
    const capabilities = state.panelOptions?.capabilities;
    setText('restartTitle', applying ? 'Panel setup is being applied' : unsavedPanels ? 'Panel setup has unsaved changes' : 'Saved setup is waiting to be applied');
    setText('restartDetail', applying ? 'The display is loading its new settings. This page will reconnect and verify the result.' : capabilities && !capabilities.apply_available ? capabilities.reason || 'This installation can save and preview settings; managed setup apply needs the one-time Pi installation.' : 'The live preview still uses the active hardware settings. Open Panel setup to review the draft and use Save & apply when ready.');
    setText('restartTag', applying ? 'APPLYING' : unsavedPanels ? 'REVIEW SETUP' : 'APPLY NEEDED');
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
    populateDraftFields();
    renderScenes();
    updateDraftSummary();
    updateAvailability();
    updateRestartNotice();
    queuePanelValidation(0);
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

  function renderActivePanelGrid(layout) {
    const key = JSON.stringify(layout || null);
    if (state.gridKey === key) return;
    state.gridKey = key;
    const grid = $('panelGrid');
    grid.replaceChildren();
    setText('panelGridLabel', layout?.approximate ? 'Panel bounds · approximate' : 'Panel boundaries');
    if (!layout || !(layout.width > 0 && layout.height > 0)) {
      setText('panelCount', 'Panel layout unavailable');
      return;
    }
    const discarded = (layout.panels || []).filter((panel) => panel.discarded).length;
    setText('panelCount', `${layout.physical_panel_count} physical panels${discarded ? ` · ${discarded} omitted` : ''}${layout.approximate ? ' · approximate bounds' : ''}`);
    for (const panel of layout.panels || []) {
      if (panel.discarded || ![panel.x, panel.y, panel.width, panel.height].every(Number.isFinite) || panel.width <= 0 || panel.height <= 0) continue;
      const cell = document.createElement('span');
      cell.className = `physical-panel-cell${panel.approximate ? ' approximate' : ''}`;
      cell.style.left = `${panel.x / layout.width * 100}%`;
      cell.style.top = `${panel.y / layout.height * 100}%`;
      cell.style.width = `${panel.width / layout.width * 100}%`;
      cell.style.height = `${panel.height / layout.height * 100}%`;
      cell.title = `Chain ${panel.chain + 1}, panel ${panel.index + 1}${panel.rotation != null ? ` · ${panel.rotation}°` : ''}${panel.mirrored ? ' · mirrored' : ''}`;
      grid.append(cell);
    }
  }

  function renderStatus(status) {
    const previousTest = state.status?.test_pattern;
    state.status = status;
    state.restartRequired = Boolean(status.restart_required);
    const isSimulator = status.mode === 'simulator';
    $('modePill').textContent = isSimulator ? 'SIMULATOR' : status.mode === 'hub75' ? 'HUB75 OUTPUT' : String(status.mode || 'DEVICE');
    $('modePill').className = `mode-pill ${isSimulator ? 'simulator' : 'hardware'}`;
    $('deviceTime').textContent = typeof status.local_time === 'string' ? status.local_time.replace('T', ' ').replace(/\.\d+/, '').replace(/(?:[+-]\d{2}:\d{2}|Z)$/, '') : '—';
    const piTime = Date.parse(status.local_time);
    const clockDifference = Math.abs(piTime - Date.now()) / 1000;
    const clockMismatch = Number.isFinite(clockDifference) && clockDifference > 90;
    $('clockNotice').hidden = !clockMismatch;
    if (clockMismatch) {
      const minutes = Math.max(2, Math.round(clockDifference / 60));
      setText('clockDetail', `The Pi’s clock differs from this device by about ${minutes} minutes. Check both clocks before relying on the displayed time; this comparison does not establish which clock is correct.`);
    }
    const width = Number(status.width);
    const height = Number(status.height);
    if (width > 0 && height > 0) {
      $('resolution').textContent = `${width} × ${height} px`;
      $('displayStage').style.aspectRatio = `${width} / ${height}`;
      $('displayStage').style.setProperty('--frame-aspect', String(width / height));
    }
    renderActivePanelGrid(status.panel_layout);
    const testName = status.test_pattern ? `${diagnosticName(status.diagnostic?.current_pattern || status.test_pattern)} panel test` : null;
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
    renderDiagnosticStatus(status, previousTest);
    const warnings = Array.isArray(status.warnings) ? status.warnings.filter((warning) => warning !== 'Saved hardware settings require a service restart') : [];
    $('warningNotice').hidden = warnings.length === 0;
    $('warningDetail').textContent = warnings.join(' · ');
    const uptime = Math.max(0, Number(status.uptime_seconds) || 0);
    $('uptime').textContent = `Uptime ${Math.floor(uptime / 3600)}h ${Math.floor(uptime / 60) % 60}m`;
    renderPreviewHealth();
    renderPanelReview();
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
        state.previewProblem = '';
        renderPreviewHealth();
        if (oldUrl) URL.revokeObjectURL(oldUrl);
      }
    } catch (error) {
      state.previewProblem = 'Preview unavailable · last received frame; retrying';
      renderPreviewHealth();
      if (error.status === 401 || error.status === 403) handleFailure(error);
    } finally { state.frameBusy = false; state.frameTimer = setTimeout(pollFrame, 500); }
  }

  async function control(body) {
    if (!state.connected || state.controlBusy || state.panelApplyBusy || ['queued', 'applying'].includes(state.panelState?.apply?.state)) return;
    state.controlBusy = true;
    updateAvailability();
    try {
      renderStatus(await request('/api/control', { method: 'POST', body: JSON.stringify(body) }));
      if (body.action === 'test' && !state.status?.test_pattern) $('testFeedback').textContent = `${diagnosticName(body.pattern)} test requested for ${body.seconds}s. Normal scene output returns automatically.`;
      if (body.action === 'stop_test') $('testFeedback').textContent = 'Test stopped. Normal scene output restored.';
    } catch (error) { handleFailure(error, true); }
    finally { state.controlBusy = false; updateAvailability(); }
  }

  function showInvalidField() {
    const invalid = $('configForm').querySelector('[data-path]:invalid,.scene-card input:invalid,.scene-card select:invalid,.scene-card textarea:invalid');
    if (!invalid) return false;
    revealField(invalid);
    let node = invalid.parentElement;
    while (node) { if (node.tagName === 'DETAILS') node.open = true; node = node.parentElement; }
    invalid.scrollIntoView({ block: 'center', behavior: 'smooth' });
    invalid.focus({ preventScroll: true });
    invalid.reportValidity();
    return true;
  }

  async function saveConfiguration(event) {
    event.preventDefault();
    if (!state.draft || state.saving || state.panelApplyBusy || !state.connected || !state.dirty) return;
    if (showInvalidField()) return;
    if (!state.draft.scenes.some((scene) => scene.enabled)) { toast('Enable at least one scene before saving.', true); return; }
    state.saving = true;
    updateAvailability();
    try {
      const data = await request('/api/config', { method: 'PUT', body: JSON.stringify({ config: state.draft, revision: state.revision }) });
      populateForm(data);
      toast(data.restart_required ? 'Settings saved. Review Panel setup and apply the saved hardware or sensor connection changes.' : 'Settings saved to your Pi.');
    } catch (error) {
      if (isRevisionConflict(error)) { state.conflict = true; toast('Settings changed in another session. Your edits are kept here. Export them if needed, then reload saved settings.', true); }
      else { state.saving = false; updateAvailability(); focusPanelError(error); handleFailure(error, true); }
      if (error.status === 409) await refreshPanelState();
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

  function newSceneId(kind) {
    let id;
    do { id = `${kind}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`; }
    while (state.draft.scenes.some((scene) => scene.id === id));
    return id;
  }

  function focusScene(id, selector = 'summary') {
    const card = [...document.querySelectorAll('.scene-card')].find((item) => item.dataset.sceneId === id);
    if (!card) return;
    let target = card.querySelector(selector);
    if (!target || target.disabled) target = card.querySelector('summary');
    target?.focus({ preventScroll: true });
    card.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  function editPanelDraft(change) {
    if (!state.draft || state.saving || state.loading || state.panelApplyBusy) return;
    change(state.draft.panels);
    state.panelApplyError = '';
    populateDraftFields();
    setDirty();
  }

  $('panelProfileSelect').addEventListener('change', () => renderPanelProfileDetail(true));
  for (const id of ['panelProfilesSection', 'placementWorkspace']) {
    $(id).addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && event.target.matches('input')) event.preventDefault();
    });
  }
  $('reloadPanelProfilesButton').addEventListener('click', loadPanelProfiles);
  $('savePanelProfileButton').addEventListener('click', () => writePanelProfile());
  $('updatePanelProfileButton').addEventListener('click', () => writePanelProfile(true));
  $('loadPanelProfileButton').addEventListener('click', loadSelectedPanelProfile);
  $('deletePanelProfileButton').addEventListener('click', deleteSelectedPanelProfile);
  $('openPlacementButton').addEventListener('click', openPlacementEditor);
  $('usePlacementButton').addEventListener('click', usePlacement);
  $('rotatePlacementButton').addEventListener('click', rotatePlacement);
  $('resetPlacementButton').addEventListener('click', async () => {
    if (!canEditPlacement()) return;
    if (placementChanged() && !await confirmReplace('Reset the layout editor?', 'Restore the arrangement last loaded from or copied to the draft? Changes in this editor will be discarded.', 'Reset editor')) return;
    Object.assign(state.placement, JSON.parse(state.placement.initial));
    placementEdited();
  });
  for (const [id, property] of [['placementWidth', 'width'], ['placementHeight', 'height'], ['placementX', 'x'], ['placementY', 'y'], ['placementRotation', 'rotation']]) {
    $(id).addEventListener('input', () => {
      if (!canEditPlacement()) return;
      const owner = ['width', 'height'].includes(property) ? state.placement : state.placement.tiles[state.placement.selected];
      owner[property] = $(id).value === '' ? null : Number($(id).value);
      placementEdited();
    });
  }
  $('placementVisible').addEventListener('change', () => {
    if (!canEditPlacement()) return;
    state.placement.tiles[state.placement.selected].visible = $('placementVisible').checked;
    placementEdited();
  });
  $('placementSnap').addEventListener('change', () => { if (canEditPlacement()) renderPlacementEditor(); });
  $('placementPanelList').addEventListener('click', (event) => {
    const button = event.target.closest('[data-placement-index]');
    if (!button || !canEditPlacement()) return;
    state.placement.selected = Number(button.dataset.placementIndex);
    renderPlacementEditor();
  });
  $('placementPanelList').addEventListener('keydown', placementKeydown);
  $('placementCanvas').addEventListener('keydown', placementKeydown);
  $('placementCanvas').addEventListener('pointerdown', (event) => {
    if (event.button !== 0 || !canEditPlacement()) return;
    const target = event.target.closest('[data-placement-index]');
    if (!target || !Number.isInteger(state.placement.width) || !Number.isInteger(state.placement.height)) return;
    const point = placementPointer(event);
    if (!point) return;
    event.preventDefault();
    state.placement.selected = Number(target.dataset.placementIndex);
    const tile = state.placement.tiles[state.placement.selected];
    state.placementDrag = { pointerId: event.pointerId, point, x: tile.x, y: tile.y };
    renderPlacementEditor();
    $('placementCanvas').querySelector(`[data-placement-index="${state.placement.selected}"]`)?.focus({ preventScroll: true });
    $('placementCanvas').setPointerCapture(event.pointerId);
  });
  $('placementCanvas').addEventListener('pointermove', (event) => {
    const drag = state.placementDrag;
    if (!drag || drag.pointerId !== event.pointerId || !canEditPlacement()) return;
    const point = placementPointer(event);
    if (!point) return;
    const snap = placementSnap();
    movePlacement(Math.round((drag.x + point.x - drag.point.x) / snap.x) * snap.x, Math.round((drag.y + point.y - drag.point.y) / snap.y) * snap.y);
  });
  const endPlacementDrag = () => { state.placementDrag = null; };
  for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) $('placementCanvas').addEventListener(event, endPlacementDrag);

  $('joyItPresetButton').addEventListener('click', () => {
    if (!state.draft) return;
    editPanelDraft((panels) => {
      Object.assign(panels, {
        rows: 64, cols: 64, chain_length: 1, parallel: 1, mapping: 'regular',
        pixel_mapper: '', gpio_slowdown: 2, multiplexing: 0, row_address_type: 0,
        scan_mode: 0, panel_type: '', rgb_sequence: 'RGB', confirmed: false,
        pwm_bits: 7, pwm_lsb_nanoseconds: 130, pwm_dither_bits: 0, inverse_colors: false,
      });
    });
  });
  document.querySelectorAll('[data-panel-preset]').forEach((button) => {
    button.addEventListener('click', () => {
      if (!state.draft) return;
      const preset = button.dataset.panelPreset;
      if (preset === 'custom') {
        $('panelAdvanced').open = true;
        $('chainLength').focus();
        toast('Edit the chain counts and mapper pipeline to describe your custom arrangement.');
        return;
      }
      editPanelDraft((panels) => {
        const maxParallel = state.panelOptions?.choices?.mapping?.find((item) => item.value === panels.mapping)?.max_parallel || 1;
        const values = {
          single: [1, 1, ''],
          two_horizontal: [2, 1, ''],
          two_vertical: [2, 1, 'V-mapper'],
          wall: maxParallel >= 2 ? [7, 2, ''] : [14, 1, 'U-mapper'],
        }[preset];
        [panels.chain_length, panels.parallel, panels.pixel_mapper] = values;
      });
    });
  });
  $('panelResolutionPreset').addEventListener('change', () => {
    const value = $('panelResolutionPreset').value;
    if (value === 'custom') { $('panelCols').focus(); return; }
    const [cols, rows] = value.split('x').map(Number);
    editPanelDraft((panels) => { panels.cols = cols; panels.rows = rows; });
  });
  $('panelWiring').addEventListener('change', () => {
    const value = $('panelWiring').value;
    if (value === 'advanced') { $('panelAdvanced').open = true; $('pixelMapper').focus(); return; }
    editPanelDraft((panels) => {
      const preset = panelPreset(panels);
      if (preset === 'two_vertical') {
        if (value === 'direct') { panels.chain_length = 1; panels.parallel = 2; }
        else if (value === 'vertical') { panels.chain_length = 2; panels.parallel = 1; }
      } else if (preset === 'wall') {
        if (value === 'direct') { panels.chain_length = 7; panels.parallel = 2; }
        else if (value === 'u') { panels.chain_length = 14; panels.parallel = 1; }
      }
      panels.pixel_mapper = { direct: '', vertical: 'V-mapper', u: 'U-mapper' }[value];
    });
  });
  $('mapperChoice').addEventListener('change', () => updateMapperHelp(true));
  $('addMapperButton').addEventListener('click', () => {
    const stage = $('mapperStage').value.trim();
    if (!stage) { $('mapperStage').focus(); toast('Enter a mapper stage and its parameters.', true); return; }
    editPanelDraft((panels) => { panels.pixel_mapper = [panels.pixel_mapper.trim(), stage].filter(Boolean).join(';'); });
  });
  $('buildRemapButton').addEventListener('click', () => {
    const width = Number($('remapWidth').value), height = Number($('remapHeight').value);
    if (![width, height].every((value) => Number.isInteger(value) && value >= 1 && value <= 4096)) {
      toast('Enter a canvas width and height between 1 and 4096 pixels.', true); $('remapWidth').focus(); return;
    }
    const placements = $('remapPlacements').value.split(/[\n|]/).map((value) => value.trim()).filter(Boolean);
    const count = state.draft.panels.chain_length * state.draft.panels.parallel;
    if (placements.length !== count || placements.some((value) => !/^\d+,\d+[neswx]$/i.test(value))) {
      toast(`Enter ${count} placements, one per physical panel, using X,Y followed by n, e, s, w or x.`, true); $('remapPlacements').focus(); return;
    }
    editPanelDraft((panels) => {
      const stages = panels.pixel_mapper.split(';').map((stage) => stage.trim()).filter(Boolean);
      const index = stages.findIndex((stage) => /^Remap\s*:/i.test(stage));
      const remap = `Remap:${width},${height}|${placements.map((value) => value.toLowerCase()).join('|')}`;
      if (index < 0) stages.push(remap); else stages[index] = remap;
      panels.pixel_mapper = stages.join(';');
    });
    $('pixelMapper').focus();
  });
  $('previewPanelsButton').addEventListener('click', previewPanelSetup);
  $('applyPanelsButton').addEventListener('click', applyPanelSetup);
  $('retryPanelOptionsButton').addEventListener('click', loadPanelOptions);
  $('useActivePanelsButton').addEventListener('click', () => {
    const panels = state.panelState?.active?.panels;
    if (!panels) return;
    editPanelDraft((draft) => { Object.keys(draft).forEach((key) => delete draft[key]); Object.assign(draft, clone(panels)); });
    toast('Active panel settings copied into your draft. Other edited settings are kept.');
  });
  $('testAppliedPanelsButton').addEventListener('click', () => {
    control({ action: 'test', pattern: 'grid', seconds: 10 });
    $('testHeading').scrollIntoView({ block: 'center', behavior: 'smooth' });
  });
  $('reviewAttemptButton').addEventListener('click', async () => {
    if (!state.panelAttemptedConfig || state.panelApplyBusy) return;
    if (state.dirty && !await confirmReplace('Review the attempted setup?', 'This replaces the current draft with the settings from the last apply attempt. The running display is unchanged.', 'Review attempt')) return;
    state.draft = clone(state.panelAttemptedConfig);
    state.panelApplyError = '';
    populateDraftFields();
    renderScenes();
    setDirty();
    $('panelCols').focus();
  });

  async function updatePiClock(unixSeconds) {
    const setButton = $('setClockButton');
    const syncButton = $('syncClockButton');
    setButton.disabled = true;
    syncButton.disabled = true;
    setText('manualClockStatus', 'Updating the Pi clock…');
    try {
      const result = await request('/api/clock', {
        method: 'POST', body: JSON.stringify({ unix_seconds: unixSeconds }),
      });
      setText('manualClockStatus', result.automatic ? 'Automatic time sync enabled.' : 'Pi time set. Automatic sync is paused.');
    } catch (error) {
      setText('manualClockStatus', error.message);
    } finally {
      setButton.disabled = false;
      syncButton.disabled = false;
    }
  }

  $('manualClockForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const field = $('manualClock');
    const instant = new Date(field.value);
    const local = new Date(instant.getTime() - instant.getTimezoneOffset() * 60000);
    if (!Number.isFinite(local.getTime()) || local.toISOString().slice(0, field.value.length) !== field.value) {
      setText('manualClockStatus', 'Enter a valid date and time in your time zone.');
      return;
    }
    updatePiClock(Math.floor(instant.getTime() / 1000));
  });
  $('syncClockButton').addEventListener('click', () => updatePiClock(null));

  $('configForm').addEventListener('submit', saveConfiguration);
  $('configForm').addEventListener('input', (event) => {
    const field = event.target;
    if (!state.draft) return;
    if (field.dataset.path) {
      field.removeAttribute('aria-invalid');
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
    let focusId = card.dataset.sceneId, focusTarget = 'summary', expandedId = null;
    if (button.classList.contains('scene-up') && index > 0) {
      [state.draft.scenes[index - 1], state.draft.scenes[index]] = [state.draft.scenes[index], state.draft.scenes[index - 1]];
      focusTarget = '.scene-up';
    } else if (button.classList.contains('scene-down') && index < state.draft.scenes.length - 1) {
      [state.draft.scenes[index + 1], state.draft.scenes[index]] = [state.draft.scenes[index], state.draft.scenes[index + 1]];
      focusTarget = '.scene-down';
    } else if (button.classList.contains('scene-delete') && state.draft.scenes.length > 1) {
      state.draft.scenes.splice(index, 1);
      focusId = state.draft.scenes[Math.min(index, state.draft.scenes.length - 1)].id;
    } else if (button.classList.contains('scene-duplicate') && state.draft.scenes.length < 32) {
      const duplicate = clone(state.draft.scenes[index]);
      duplicate.id = newSceneId(duplicate.kind);
      state.draft.scenes.splice(index + 1, 0, duplicate);
      focusId = expandedId = duplicate.id;
      focusTarget = duplicate.kind === 'text' ? '[data-field="text"]' : '[data-field="duration"]';
      toast('Scene duplicated. Save changes to add the copy to your playlist.');
    } else return;
    renderScenes(expandedId);
    setDirty();
    focusScene(focusId, focusTarget);
  });

  $('addSceneButton').addEventListener('click', () => {
    if (!state.draft || state.draft.scenes.length >= 32) return;
    const kind = $('newSceneKind').value;
    const id = newSceneId(kind);
    state.draft.scenes.push({ id, kind, enabled: true, duration: 10, color: kind === 'humidity' ? '#00d4ff' : kind === 'temperature' ? '#ff9500' : '#ff2d55', text: kind === 'text' ? 'LUMIGRID' : '', font: 'sans', show_seconds: false, format_24h: true, temperature_unit: 'C', date_format: '%d.%m.%Y' });
    renderScenes(id);
    setDirty();
    focusScene(id);
  });

  $('pauseButton').addEventListener('click', () => control({ action: state.status?.paused ? 'resume' : 'pause' }));
  $('nextButton').addEventListener('click', () => control({ action: 'next' }));
  $('testButton').addEventListener('click', () => {
    if (!$('testSeconds').reportValidity()) return;
    if (!state.status?.power) { toast('Turn output on and save before running a panel test.', true); return; }
    const target = $('testTarget').value;
    const [chain, index] = target.split(':').map(Number);
    control({ action: 'test', pattern: $('testPattern').value, seconds: Number($('testSeconds').value), panel: target ? { chain, index } : null });
  });
  $('testPattern').addEventListener('change', updateDiagnosticPattern);
  $('stopTestButton').addEventListener('click', () => control({ action: 'stop_test' }));
  $('showGrid').addEventListener('change', () => { $('panelGrid').hidden = !$('showGrid').checked; });
  $('refreshNetworkButton').addEventListener('click', refreshNetwork);
  $('copySsidButton').addEventListener('click', () => copyText(state.networkSsid, 'Wi-Fi network name'));
  $('copyAddressButton').addEventListener('click', () => copyText(state.networkUrl, 'Control address'));
  $('copyNetworkButton').addEventListener('click', () => {
    const details = [];
    if (state.networkSsid) details.push(`Wi-Fi: ${state.networkSsid}`);
    if (state.networkUrl) details.push(`Control address: ${state.networkUrl}`);
    if (state.networkStale || !state.connected || !state.network?.available || state.network?.hotspot?.state === 'unavailable') details.push('Last known details — reconnect and refresh to verify availability.');
    if (details.length) copyText(details.join('\n'), 'Connection details');
  });
  $('closeCopyButton').addEventListener('click', () => $('copyDialog').close());
  $('retryButton').addEventListener('click', () => { state.failures = 0; connect(); });
  $('lockButton').addEventListener('click', () => $('accessDialog').showModal());
  $('closeAccessButton').addEventListener('click', () => $('accessDialog').close());
  $('accessDialog').addEventListener('cancel', (event) => {
    if (state.accessSaving) event.preventDefault();
  });
  $('accessDialog').addEventListener('close', () => {
    $('accessForm').reset();
    $('accessError').textContent = '';
  });
  $('signOutButton').addEventListener('click', () => {
    state.token = '';
    rememberToken('');
    openAuth();
  });
  $('accessForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    if (state.accessSaving) return;
    const token = $('newAccessToken').value.trim();
    const password = $('newWebPassword').value;
    const error = $('accessError');
    if (password !== $('confirmWebPassword').value) {
      error.textContent = 'The web passwords must match.';
      return;
    }
    if (!token && !password) {
      error.textContent = 'Enter a new access token or web password.';
      return;
    }
    error.textContent = '';
    state.accessSaving = true;
    const actions = ['saveAccessButton', 'closeAccessButton', 'signOutButton'];
    for (const id of actions) $(id).disabled = true;
    try {
      const change = {};
      if (token) change.token = token;
      if (password) change.password = password;
      const { session } = await request('/api/access', { method: 'PATCH', body: JSON.stringify(change) });
      state.token = session;
      rememberToken(session);
      $('accessDialog').close();
      toast('Dashboard access updated.');
    } catch (failure) {
      error.textContent = failure.message;
    } finally {
      state.accessSaving = false;
      for (const id of actions) $(id).disabled = false;
    }
  });
  $('authDialog').addEventListener('cancel', (event) => { event.preventDefault(); });
  $('authForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const credential = $('controlKey').value;
    if (!credential) return;
    $('authSubmit').disabled = true;
    $('authSubmit').textContent = 'Connecting…';
    $('authError').textContent = '';
    try {
      const { session } = await request('/api/access/login', {
        method: 'POST', publicRequest: true, body: JSON.stringify({ credential }),
      });
      state.token = session;
      if (!state.saved) await loadConfiguration();
      renderStatus(await request('/api/status'));
      rememberToken(session);
      $('controlKey').value = '';
      $('authDialog').close();
      state.failures = 0;
      setConnection(true);
    } catch (error) {
      if (error.status === 401 || error.status === 403) { state.token = ''; rememberToken(''); }
      $('authError').textContent = error.status === 401 || error.status === 403 ? 'The web password or access token was not accepted.' : error.message;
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
    downloadJson(state.draft, 'lumigrid-matrix-config.json');
    toast(state.dirty ? 'Exported your current settings, including unsaved edits.' : 'Settings exported. The control key is not included.');
  });
  $('diagnosticsButton').addEventListener('click', async () => {
    if (!state.connected || state.diagnosticsBusy) return;
    state.diagnosticsBusy = true;
    updateAvailability();
    try {
      const diagnostics = await request('/api/diagnostics');
      const stamp = new Date().toISOString().replace(/[:.]/g, '-');
      downloadJson(diagnostics, `lumigrid-diagnostics-${stamp}.json`);
      toast('Diagnostics downloaded. Settings and access keys are excluded.');
    } catch (error) {
      if (error.status === 401 || error.status === 403) handleFailure(error);
      else toast(error.message, true);
    } finally { state.diagnosticsBusy = false; updateAvailability(); }
  });
  $('importButton').addEventListener('click', () => $('importFile').click());
  $('importFile').addEventListener('change', async () => {
    const file = $('importFile').files[0];
    $('importFile').value = '';
    if (!file || !state.connected || state.panelApplyBusy) return;
    try {
      if (file.size > 65536) throw new Error('Settings file is too large (maximum 64 KB).');
      const parsed = JSON.parse(await file.text());
      const candidate = parsed.config || parsed;
      if (candidate.schema_version !== 1 || !candidate.panels || !candidate.sensor || !candidate.display?.night || !Array.isArray(candidate.scenes) || candidate.scenes.length < 1 || candidate.scenes.length > 32) throw new Error('This is not a supported LumiGrid Matrix settings file.');
      if (candidate.scenes.some((scene) => !scene || typeof scene.id !== 'string' || !names[scene.kind])) throw new Error('The file contains an invalid scene.');
      if (new Set(candidate.scenes.map((scene) => scene.id)).size !== candidate.scenes.length) throw new Error('Each scene in the settings file must have a unique ID.');
      if (state.dirty && !await confirmReplace('Replace your current edits?', 'The imported file replaces the unsaved settings in this tab. It will not apply to the Pi until you save.', 'Import settings')) return;
      state.loading = true;
      updateAvailability();
      const validated = await request('/api/panels/validate', { method: 'POST', body: JSON.stringify({ config: candidate }) });
      state.draft = clone(validated.config);
      state.panelValidation = validated;
      state.panelValidationSignature = JSON.stringify(state.draft);
      state.panelLayoutSignature = JSON.stringify(state.draft.panels);
      state.panelValidationError = '';
      populateDraftFields();
      renderScenes();
      setDirty();
      toast('Settings imported and validated for review. Save them, or use Save & apply for a panel change.');
    } catch (error) {
      if (error.status === 401 || error.status === 403) handleFailure(error);
      else toast(error instanceof SyntaxError ? 'The file is not valid JSON.' : error.message, true);
    } finally { state.loading = false; updateAvailability(); }
  });

  window.addEventListener('beforeunload', (event) => {
    if (state.dirty || placementChanged()) { event.preventDefault(); event.returnValue = ''; }
  });
  window.addEventListener('pagehide', () => {
    clearTimeout(state.statusTimer);
    clearTimeout(state.frameTimer);
    clearTimeout(state.networkTimer);
    clearTimeout(state.panelStateTimer);
    clearTimeout(state.panelValidationTimer);
    if (state.frameUrl) URL.revokeObjectURL(state.frameUrl);
    if (state.panelPreviewUrl) URL.revokeObjectURL(state.panelPreviewUrl);
    state.panelPreviewUrl = null;
    state.panelPreviewSignature = '';
  });
  renderView();
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) { state.networkStale = true; renderPanelReview(); pollStatus(); pollFrame(); pollNetwork(); pollPanelState(); queuePanelValidation(); }
  });
  $('frame').addEventListener('error', () => {
    state.previewProblem = 'Preview could not be decoded · retrying';
    renderPreviewHealth();
  });

  pollStatus();
  pollFrame();
  pollNetwork();
})();
