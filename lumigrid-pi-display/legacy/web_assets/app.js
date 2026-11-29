const byId = (id) => document.getElementById(id);
const form = byId("settings");
const fields = [...form.querySelectorAll("input")];
const connection = byId("connection");
const frame = byId("frame");
const testButton = byId("test");
let testing = false;
let changingTest = false;

async function api(path, data) {
  const options = data === undefined ? {} : {
    method: "PUT",
    headers: {"Content-Type": "application/json", "X-Lumigrid-Request": "1"},
    body: JSON.stringify(data),
  };
  const response = await fetch(path, {...options, signal: AbortSignal.timeout(4000)});
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.error || `Request failed (${response.status}).`);
  }
  return response.json();
}

async function loadSettings() {
  try {
    const {settings, warning} = await api("/api/settings");
    for (const field of fields) {
      if (field.type === "checkbox") field.checked = settings[field.name];
      else field.value = settings[field.name];
    }
    byId("rotation").disabled = byId("light").disabled = byId("save").disabled = false;
    if (warning) byId("feedback").textContent = "Saved settings could not be read. Saving replaces them with the values shown.";
  } catch (error) {
    byId("feedback").textContent = error.message;
  }
}

function paint(state) {
  testing = state.mode === "test";
  testButton.disabled = !state.online || changingTest;
  testButton.textContent = testing ? "Stop panel test" : "Run panel test";
  connection.dataset.state = !state.online ? "offline" : state.simulated ? "simulate" : "online";
  connection.textContent = !state.online ? "Display offline" : state.simulated ? "Simulated" : "Display online";
  frame.hidden = !state.online;
  byId("standby").hidden = state.online;
  byId("geometry").textContent = state.online ? state.size.join(" × ") + " px" : "—";
  byId("scene").textContent = state.text ?? "—";
  byId("reading").textContent = !state.online ? "—" :
    state.temperature_c == null ? "Unavailable" : state.temperature_c.toFixed(1) + " °C";
  byId("output-brightness").textContent = state.online ? state.brightness + "%" : "—";
  byId("diagnostics").textContent = [
    !state.online ? "Waiting for the display service." : "",
    state.sensor_error ? "Sensor: " + state.sensor_error : "",
    state.settings_error ? "Display is using its last valid settings." : "",
    testing ? "Panel test stops automatically after 30 seconds." : "",
  ].filter(Boolean).join(" ");
  if (state.online) {
    const source = "data:image/png;base64," + state.preview;
    if (frame.getAttribute("src") !== source) frame.src = source;
  }
}

async function poll() {
  try {
    paint(await api("/api/status"));
  } catch {
    paint({online: false});
  } finally {
    setTimeout(poll, 1000);
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const save = byId("save");
  save.disabled = true;
  const settings = Object.fromEntries(fields.map((field) => [
    field.name,
    field.type === "checkbox" ? field.checked : field.type === "number" ? field.valueAsNumber : field.value,
  ]));
  try {
    await api("/api/settings", settings);
    byId("feedback").textContent = "Settings saved.";
  } catch (error) {
    byId("feedback").textContent = error.message;
  } finally {
    save.disabled = false;
  }
});

testButton.addEventListener("click", async () => {
  changingTest = true;
  testButton.disabled = true;
  try {
    await api("/api/test", {active: !testing});
    // Wait until the renderer reports the applied state before enabling another test command.
    await new Promise((resolve) => setTimeout(resolve, 600));
    paint(await api("/api/status"));
  } catch (error) {
    byId("feedback").textContent = error.message;
  } finally {
    changingTest = false;
  }
});

loadSettings();
poll();
