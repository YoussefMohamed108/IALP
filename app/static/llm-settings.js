/* Model discovery, provider selection and credential controls.
 * Load after app.js, which supplies state, api(), toast() and DOM helpers.
 */
function updateLLMOptions() {
  const ollama = $("#llmProvider").value === "ollama";
  const gemini = $("#llmProvider").value === "gemini";
  const localVision = $("#visionProvider").value === "ollama";
  const geminiVision = $("#visionProvider").value === "gemini";
  const locked = llmSettingsLocked && !geminiCanManage;
  $("#configureGeminiBtn").classList.toggle("hidden", !geminiCanManage);
  $("#llmOwnerHint").textContent = geminiCanManage
    ? "You are the private owner. Choose text and vision separately, or Configure Gemini API. Your API key is kept encrypted when switching text to local. Gemini text and the vision selection apply to all accounts; local text applies to your tools."
    : "Gemini API keys are managed by the private owner account, not the demo Admin. Sign out and sign in with your private owner login to configure Gemini. Local presets remain fixed for this account.";
  if (typeof llmPersonalMode !== "undefined" && llmPersonalMode) {
    $("#llmOwnerHint").textContent = "These settings belong to your account on this PC. Choose text and vision separately. Configure Gemini API with your own key; switching to local keeps your encrypted key for later.";
  }
  $("#geminiOptions").classList.toggle("hidden", !gemini);
  $("#geminiAdminOptions").classList.toggle("hidden", !geminiCanManage);
  $("#ollamaOptions").classList.toggle("hidden", !ollama);
  $("#qwenModelHint").classList.toggle("hidden", ollama || gemini);
  $("#localVisionOptions").classList.toggle("hidden", !localVision);
  $("#geminiVisionOptions").classList.toggle("hidden", !geminiVision);
  $("#visionProvider").disabled = !geminiCanManage;
  $("#localVisionModel").disabled = !localVision || !geminiCanManage;
  $("#localVisionModel").required = localVision && geminiCanManage;
  $("#refreshVisionModels").disabled = !geminiCanManage;
  $("#geminiVisionModel").disabled = !geminiCanManage || !geminiVision;
  $("#llmProvider").disabled = !geminiCanManage && (geminiEnabled || locked);
  $("#llmModel").disabled = !ollama || locked;
  $("#llmModel").required = ollama && !locked;
  $("#refreshLLMModels").disabled = locked;
  $("#saveLLMSettings").disabled = gemini ? !geminiCanManage : locked;
  $("#saveLLMSettings").textContent = geminiCanManage ? "Save text and vision settings" : "Apply to all my LLM tools";
}

async function refreshVisionModels(selected = "") {
  const button = $("#refreshVisionModels");
  button.disabled = true;
  $("#llmSettingsStatus").textContent = "Checking vision models on the backend PC...";
  try {
    const {models} = await api("/api/llm/vision-models");
    $("#localVisionModel").innerHTML = '<option value="">Choose a local vision model</option>' + models.map(model => `<option value="${escapeHtml(model)}">${escapeHtml(model)}</option>`).join("");
    if (models.includes(selected)) $("#localVisionModel").value = selected;
    else if (selected) {
      // Preserve the saved name without claiming it is currently available.
      $("#localVisionModel").add(new Option(`${selected} (not verified — refresh before saving)`, selected));
      $("#localVisionModel").value = selected;
    }
    $("#llmSettingsStatus").textContent = models.length ? "" : "No verified local vision models found. Install a vision-capable model in Ollama on the backend PC, then refresh.";
  } catch (error) {
    $("#localVisionModel").innerHTML = '<option value="">Vision models unavailable</option>';
    if (selected) {
      $("#localVisionModel").add(new Option(`${selected} (saved; connection unavailable)`, selected));
      $("#localVisionModel").value = selected;
    }
    $("#llmSettingsStatus").textContent = error.message;
  } finally { button.disabled = !geminiCanManage; }
}

async function refreshLLMModels(selected = "") {
  const button = $("#refreshLLMModels");
  button.disabled = true;
  $("#llmSettingsStatus").textContent = "Connecting to Ollama...";
  try {
    const { models } = await api("/api/llm/models");
    $("#llmModel").innerHTML = models.map((model) => `<option value="${escapeHtml(model)}">${escapeHtml(model)}</option>`).join("");
    if (models.includes(selected)) $("#llmModel").value = selected;
    $("#llmSettingsStatus").textContent = models.length ? "" : "No models found. Download a text/chat model in Ollama, then refresh.";
  } catch (error) {
    $("#llmModel").innerHTML = "";
    $("#llmSettingsStatus").textContent = error.message;
  } finally { button.disabled = llmSettingsLocked && !geminiCanManage; }
}

function setGeminiModelChoices(models, savedText, savedVision) {
  for (const [selector, saved] of [["#geminiTextModel", savedText], ["#geminiVisionModel", savedVision]]) {
    const select = $(selector);
    select.replaceChildren(...models.map(model => new Option(`${model.display_name} · ${model.id}`, model.id)));
    if (saved && !models.some(model => model.id === saved)) select.add(new Option(`${saved} (saved; access not verified)`, saved));
    if (saved) select.value = saved;
  }
}

let geminiDiscoveryRevision = 0;
async function refreshGeminiModels() {
  if (!geminiCanManage) return;
  const revision = ++geminiDiscoveryRevision;
  const button = $("#refreshGeminiModels");
  const key = $("#geminiApiKey").value.trim();
  button.disabled = true;
  $("#geminiDiscoveryStatus").textContent = "Loading model metadata from Google…";
  try {
    const response = await api("/api/llm/cloud-settings/models", {method: "POST", body: JSON.stringify(key ? {api_key: key} : {})});
    if (revision !== geminiDiscoveryRevision || !$("#llmSettingsDialog").open) return;
    setGeminiModelChoices(response.models, $("#geminiTextModel").value, $("#geminiVisionModel").value);
    $("#geminiDiscoveryStatus").textContent = response.models.length ? response.notice : "No compatible chat models were reported for this key.";
  } catch (error) {
    if (revision === geminiDiscoveryRevision) $("#geminiDiscoveryStatus").textContent = error.message;
  } finally { if (revision === geminiDiscoveryRevision) button.disabled = !geminiCanManage; }
}
$("#refreshGeminiModels").onclick = refreshGeminiModels;
$("#geminiApiKey").onchange = () => { if ($("#geminiApiKey").value.trim()) refreshGeminiModels(); };

$("#llmSettingsBtn").onclick = async () => {
  $("#llmSettingsStatus").textContent = "";
  $("#llmSettingsDialog").showModal();
  try {
    const [settings, cloud] = await Promise.all([api("/api/llm/settings"), api("/api/llm/cloud-settings")]);
    geminiCanManage = cloud.can_manage;
    geminiEnabled = cloud.enabled;
    llmPersonalMode = Boolean(cloud.personal_mode);
    setGeminiModelChoices([], cloud.text_model, cloud.vision_model);
    $("#visionProvider").value = cloud.vision_provider;
    $("#localVisionModel").innerHTML = "";
    if (cloud.local_vision_model) $("#localVisionModel").add(new Option(cloud.local_vision_model, cloud.local_vision_model));
    $("#geminiApiKey").value = "";
    $("#geminiKeyStatus").textContent = cloud.key_configured ? "A server-side Gemini key is configured." : "No Gemini key is configured yet. The private administrator can add one here.";
    llmSettingsLocked = Boolean(settings.locked);
    $("#llmProvider").value = settings.provider;
    updateLLMOptions();
    if (cloud.key_configured && geminiCanManage) await refreshGeminiModels();
    if (settings.provider === "ollama") await refreshLLMModels(settings.model);
    if (cloud.vision_provider === "ollama") await refreshVisionModels(cloud.local_vision_model);
    if (llmSettingsLocked && !geminiCanManage && settings.provider === "ollama") {
      if (![...$("#llmModel").options].some((option) => option.value === settings.model)) {
        $("#llmModel").add(new Option(settings.model, settings.model));
      }
      $("#llmModel").value = settings.model;
      const connectionMessage = $("#llmSettingsStatus").textContent;
      $("#llmSettingsStatus").textContent = `Fixed local model: ${settings.model}. ${connectionMessage}`.trim();
    }
  } catch (error) { $("#llmSettingsStatus").textContent = error.message; }
};
$("#llmProvider").onchange = async () => {
  $("#llmSettingsStatus").textContent = "";
  updateLLMOptions();
  if ($("#llmProvider").value === "ollama") await refreshLLMModels();
};
$("#configureGeminiBtn").onclick = () => {
  if (!geminiCanManage) return;
  $("#llmProvider").value = "gemini";
  $("#llmSettingsStatus").textContent = "";
  updateLLMOptions();
};
$("#llmSettingsDialog").addEventListener("close", () => { geminiDiscoveryRevision++; $("#geminiApiKey").value = ""; $("#refreshGeminiModels").disabled = false; });
$("#refreshLLMModels").onclick = () => refreshLLMModels($("#llmModel").value);
$("#visionProvider").onchange = async () => {
  $("#llmSettingsStatus").textContent = "";
  updateLLMOptions();
  if ($("#visionProvider").value === "ollama") await refreshVisionModels($("#localVisionModel").value);
};
$("#refreshVisionModels").onclick = () => refreshVisionModels($("#localVisionModel").value);
$("#testGeminiSettings").onclick = async () => {
  const button = $("#testGeminiSettings");
  button.disabled = true;
  try { const result = await api("/api/llm/cloud-settings/test", {method: "POST"}); $("#llmSettingsStatus").textContent = result.notice; }
  catch (error) { $("#llmSettingsStatus").textContent = error.message; }
  finally { button.disabled = !geminiCanManage; }
};
$("#llmSettingsForm").onsubmit = async (event) => {
  event.preventDefault();
  const button = $("#saveLLMSettings");
  button.disabled = true;
  try {
    const vision = geminiCanManage ? {vision_provider: $("#visionProvider").value,
      local_vision_model: $("#localVisionModel").value,
      vision_model: $("#geminiVisionModel").value.trim()} : {};
    if (vision.vision_provider === "ollama" && !vision.local_vision_model) throw new Error("Choose an installed local vision model first.");
    if ($("#llmProvider").value === "gemini") {
      const input = {text_model: $("#geminiTextModel").value.trim(), ...vision};
      if ($("#geminiApiKey").value.trim()) input.api_key = $("#geminiApiKey").value.trim();
      try { const cloud = await api("/api/llm/cloud-settings", {method: "PUT", body: JSON.stringify(input)}); geminiEnabled = cloud.enabled; }
      finally { $("#geminiApiKey").value = ""; }
      $("#llmSettingsDialog").close();
      toast(`Gemini text saved; vision: ${vision.vision_provider === "ollama" ? vision.local_vision_model + " on the backend PC" : vision.vision_provider}`);
      return;
    }
    const selection = { provider: $("#llmProvider").value, model: $("#llmProvider").value === "ollama" ? $("#llmModel").value : "", ...vision };
    if (selection.provider === "ollama" && !selection.model) throw new Error("Choose an installed Ollama model first.");
    const saved = await api("/api/llm/settings", { method: "PUT", body: JSON.stringify(selection) });
    llmSettingsLocked = Boolean(saved.locked);
    if (geminiCanManage) geminiEnabled = false;
    $("#llmSettingsDialog").close();
    toast(`Text: ${selection.provider === "ollama" ? selection.model : "Qwen"}${geminiCanManage ? `; vision: ${vision.vision_provider}; saved key retained` : ""}`);
  } catch (error) { $("#llmSettingsStatus").textContent = error.message; }
  finally { updateLLMOptions(); }
};
