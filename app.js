const monthSelect = document.querySelector("#month-select");
const monthMeta = document.querySelector("#month-meta");
const activeMonth = document.querySelector("#active-month");
const uploadMonth = document.querySelector("#upload-month");
const workbookFile = document.querySelector("#workbook-file");
const fileName = document.querySelector("#file-name");
const uploadButton = document.querySelector("#upload-button");
const searchButton = document.querySelector("#search-button");
const searchForm = document.querySelector("#search-form");
const results = document.querySelector("#results");
const resultCount = document.querySelector("#result-count");
const calculationProgress = document.querySelector("#calculation-progress");
const compareButton = document.querySelector("#compare-button");
const refreshButton = document.querySelector("#refresh-button");
const notice = document.querySelector("#notice");
const countryOptions = document.querySelector("#country-options");
const workspace = document.querySelector("#workspace");
const dataSourceRail = document.querySelector("#data-source-rail");
const dataSourceToggle = document.querySelector("#data-source-toggle");
const archivePath = document.querySelector("#archive-path");
const pageTitle = document.querySelector("#page-title");
const shipmentNote = document.querySelector("#shipment-note");
const tntService = document.querySelector("#tnt-service");
const maerskEquipment = document.querySelector("#maersk-equipment");
const cargoWeightInput = document.querySelector("#cargo-weight");
const volumetricWeightInput = document.querySelector("#volumetric-weight");
const sourceOptions = [...document.querySelectorAll(".source-sheet-tab")];
const fuelRatesPanel = document.querySelector(".fuel-rates-panel");
const supplyFlow = document.querySelector(".supply-flow");
const flowOriginCode = document.querySelector("#flow-origin-code");
const flowDestinationCode = document.querySelector("#flow-destination-code");
const fuelRatesForm = document.querySelector("#fuel-rates-form");
const fuelWeek = document.querySelector("#fuel-week");
const fuelRateInputs = [...document.querySelectorAll("[data-rate]")];
const fuelRatesNotice = document.querySelector("#fuel-rates-notice");
const saveFuelRatesButton = document.querySelector("#save-fuel-rates");
const issueReportForm = document.querySelector("#issue-report-form");
const reportMenuButton = document.querySelector("#report-menu-button");
const themeMenuWrap = document.querySelector(".theme-menu-wrap");
const themeToggle = document.querySelector("#theme-toggle");
const themePanel = document.querySelector("#theme-panel");
const themeSaveButton = document.querySelector("#theme-save");
const themeStatus = document.querySelector("#theme-status");
const themeOptions = [...document.querySelectorAll(".theme-option")];
const currencyMenuWrap = document.querySelector(".currency-menu-wrap");
const currencyToggle = document.querySelector("#currency-toggle");
const currencyPanel = document.querySelector("#currency-panel");
const currencyCloseButton = document.querySelector("#currency-close");
const currencyAmount = document.querySelector("#currency-amount");
const currencyPairs = [1, 2, 3].map((number) => ({
  from: document.querySelector(`#currency-from-${number}`),
  to: document.querySelector(`#currency-to-${number}`),
  result: document.querySelector(`#currency-result-${number}`),
  equivalent: document.querySelector(`#currency-equivalent-${number}`),
}));
const currencyOptions = document.querySelector("#currency-options");
const currencyRateStatus = document.querySelector("#currency-rate-status");
const currencySaveButton = document.querySelector("#currency-save");
const zoneFinderToggle = document.querySelector("#zone-finder-toggle");
const zoneFinderPanel = document.querySelector("#zone-finder-panel");
const zoneFinderCloseButton = document.querySelector("#zone-finder-close");
const zoneFinderSwapButton = document.querySelector("#zone-finder-swap");
const zoneFinderCountryOptions = document.querySelector("#zone-finder-country-options");
const zoneFinderReferenceStatus = document.querySelector("#zone-finder-status");
const zoneFinderEntries = ["from", "to"].map((direction) => ({
  country: document.querySelector(`#zone-finder-${direction}-country`),
  postal: document.querySelector(`#zone-finder-${direction}-postal`),
  reset: document.querySelector(`#zone-finder-${direction}-reset`),
  status: document.querySelector(`#zone-finder-${direction}-status`),
  results: document.querySelector(`#zone-finder-${direction}-results`),
  lookupTimer: 0,
  requestId: 0,
  controller: null,
}));
const searchModeToggle = document.querySelector("#search-mode-toggle");
const zoneModeButton = document.querySelector("#zone-mode-button");
const routeModeButton = document.querySelector("#route-mode-button");
const zoneSearchSection = document.querySelector("#zone-search-section");
const routeFields = document.querySelector(".route-fields");
const searchActions = document.querySelector("#search-actions");
const fromZoneInput = document.querySelector("#from-zone");
const toZoneInput = document.querySelector("#to-zone");
const zoneSearchSwapButton = document.querySelector("#zone-search-swap");
const zoneCodeOptions = document.querySelector("#zone-code-options");
const zoneSearchButton = document.querySelector("#zone-search-button");

let activeSource = "TNT";
let supportsZoneSearch = false;
let isZoneSearchMode = false;
let isCompareMode = false;
let showAllOptions = false;
const comparisonResults = new Map();
let calculationGeneration = 0;
let activeCalculationController = null;
let zoneSearchRequested = false;
let currencyRatesData = null;
let currencyRateRequestId = 0;
let zoneFinderCountriesLoaded = false;
let currencyPreferenceWarning = "";
const currencyPreferencesStorageKey = "mrs-currency-calc-preferences";
const displayThemeStorageKey = "mrs-display-theme";
const displayThemes = new Set(["light", "dark", "ocean", "forest", "lavender", "graystyle", "eye-safe"]);
let displayThemePreferenceWarning = "";

const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[character]));

function setReportMenuOpen(isOpen) {
  issueReportForm.hidden = !isOpen;
  reportMenuButton.setAttribute("aria-expanded", String(isOpen));
  if (isOpen) document.querySelector("#report-issue").focus();
}

function applyDisplayTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeOptions.forEach((option) => {
    option.setAttribute("aria-pressed", String(option.dataset.themeOption === theme));
  });
}

function setThemeStatus(message, kind = "") {
  themeStatus.textContent = message;
  themeStatus.classList.toggle("error", kind === "error");
  themeStatus.classList.toggle("success", kind === "success");
}

function restoreDisplayTheme() {
  try {
    const savedTheme = window.localStorage.getItem(displayThemeStorageKey);
    if (savedTheme === null) return;
    if (!displayThemes.has(savedTheme)) throw new Error("the saved theme is not supported.");
    applyDisplayTheme(savedTheme);
  } catch (error) {
    displayThemePreferenceWarning = `Could not restore saved theme: ${error.message}`;
  }
}

function setThemePanelOpen(isOpen) {
  themePanel.hidden = !isOpen;
  themeToggle.setAttribute("aria-expanded", String(isOpen));
  if (isOpen && displayThemePreferenceWarning) {
    setThemeStatus(displayThemePreferenceWarning, "error");
  }
}

function saveDisplayTheme() {
  const theme = document.documentElement.dataset.theme || "light";
  try {
    window.localStorage.setItem(displayThemeStorageKey, theme);
  } catch (error) {
    setThemeStatus(`Could not save theme: ${error.message}`, "error");
    return;
  }
  displayThemePreferenceWarning = "";
  setThemeStatus("Theme saved on this device.", "success");
}

function setCurrencyPanelOpen(isOpen) {
  currencyPanel.hidden = !isOpen;
  currencyToggle.setAttribute("aria-expanded", String(isOpen));
  if (isOpen) loadCurrencyRates();
}

function setZoneFinderReferenceStatus(message, state = "") {
  zoneFinderReferenceStatus.textContent = message;
  zoneFinderReferenceStatus.classList.toggle("error", state === "error");
}

function setZoneFinderEntryStatus(entry, message, state = "") {
  entry.status.textContent = message;
  entry.status.classList.toggle("error", state === "error");
  entry.status.classList.toggle("success", state === "success");
}

function renderZoneFinderMatches(entry, matches, country, postalCode) {
  const rows = matches.length
    ? matches.map((match) => {
        const zoneId = match.idZone || match.activeZone || "";
        const copyButton = zoneId
          ? `<button class="zone-result-copy" type="button" data-zone-id="${escapeHtml(zoneId)}" aria-label="Copy zone ID ${escapeHtml(zoneId)}" title="Copy zone ID"><svg viewBox="0 0 16 16" aria-hidden="true"><rect x="5" y="2" width="9" height="10" rx="1"/><path d="M11 13v1H2V5h1"/></svg></button>`
          : "";
        return `
          <tr>
            <td>${escapeHtml(country)}</td>
            <td>${escapeHtml(postalCode)}</td>
            <td><span class="zone-result-id">${escapeHtml(zoneId || "—")}</span>${copyButton}</td>
            <td>${match.existingPowerZone ? "1" : "0"}</td>
          </tr>`;
      }).join("")
    : '<tr><td class="zone-no-result" colspan="4">no result found</td></tr>';
  entry.results.innerHTML = `
    <div class="zone-results-table-wrap">
      <table class="zone-results-table">
        <thead><tr><th>Search Country</th><th>Search Postal Code</th><th>ZONE</th><th>Power Zone Exist</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
}

async function loadZoneFinderCountries() {
  setZoneFinderReferenceStatus("Loading zone reference…");
  try {
    const response = await fetch("/api/zone-finder?countries=1");
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not load the permanent zone reference.");
    zoneFinderCountryOptions.replaceChildren(...payload.countries.map((country) => {
      const option = document.createElement("option");
      option.value = country;
      return option;
    }));
    zoneFinderCountriesLoaded = true;
    setZoneFinderReferenceStatus("");
    return true;
  } catch (error) {
    setZoneFinderReferenceStatus(error.message, "error");
    return false;
  }
}

function setZoneFinderPanelOpen(isOpen) {
  zoneFinderPanel.hidden = !isOpen;
  zoneFinderToggle.setAttribute("aria-expanded", String(isOpen));
  if (isOpen) {
    setCurrencyPanelOpen(false);
    setReportMenuOpen(false);
    if (!zoneFinderCountriesLoaded) {
      loadZoneFinderCountries().then((loaded) => {
        if (loaded && !zoneFinderPanel.hidden) {
          zoneFinderEntries.forEach(scheduleZoneFinderLookup);
        }
      });
    } else {
      zoneFinderEntries.forEach(scheduleZoneFinderLookup);
    }
  } else {
    zoneFinderEntries.forEach((entry) => {
      clearTimeout(entry.lookupTimer);
      entry.controller?.abort();
      entry.requestId += 1;
    });
  }
}

function scheduleZoneFinderLookup(entry) {
  clearTimeout(entry.lookupTimer);
  entry.controller?.abort();
  const requestId = ++entry.requestId;
  entry.results.replaceChildren();
  const country = entry.country.value.trim().toUpperCase();
  const postalCode = entry.postal.value.trim().toUpperCase();
  if (!country || !postalCode) {
    setZoneFinderEntryStatus(entry, "");
    return;
  }
  if (!/^[A-Z]{2}$/.test(country)) {
    setZoneFinderEntryStatus(entry, "Country code must contain two letters.", "error");
    return;
  }
  setZoneFinderEntryStatus(entry, "Searching…");
  entry.lookupTimer = window.setTimeout(async () => {
    const controller = new AbortController();
    entry.controller = controller;
    try {
      const query = new URLSearchParams({ country, postal: postalCode });
      const response = await fetch(`/api/zone-finder?${query}`, { signal: controller.signal });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "Zone Finder search failed.");
      if (requestId !== entry.requestId) return;
      renderZoneFinderMatches(entry, payload.matches, country, postalCode);
      setZoneFinderEntryStatus(entry, "");
    } catch (error) {
      if (error.name === "AbortError" || requestId !== entry.requestId) return;
      setZoneFinderEntryStatus(entry, error.message, "error");
    }
  }, 250);
}

function resetZoneFinderEntry(entry) {
  clearTimeout(entry.lookupTimer);
  entry.controller?.abort();
  entry.requestId += 1;
  entry.country.value = "";
  entry.postal.value = "";
  entry.results.replaceChildren();
  setZoneFinderEntryStatus(entry, "");
}

function setDataSourceRailOpen(isOpen) {
  workspace.classList.toggle("is-rail-collapsed", !isOpen);
  dataSourceRail.inert = !isOpen;
  dataSourceRail.setAttribute("aria-hidden", String(!isOpen));
  dataSourceToggle.setAttribute("aria-expanded", String(isOpen));
  dataSourceToggle.setAttribute("aria-label", `${isOpen ? "Hide" : "Show"} data sources`);
  dataSourceToggle.title = `${isOpen ? "Hide" : "Show"} data sources`;
}

reportMenuButton.addEventListener("click", () => {
  const isOpen = reportMenuButton.getAttribute("aria-expanded") !== "true";
  if (isOpen) {
    setCurrencyPanelOpen(false);
    setZoneFinderPanelOpen(false);
  }
  setReportMenuOpen(isOpen);
});

themeToggle.addEventListener("click", () => {
  const isOpen = themeToggle.getAttribute("aria-expanded") !== "true";
  if (isOpen) {
    setCurrencyPanelOpen(false);
    setZoneFinderPanelOpen(false);
    setReportMenuOpen(false);
  }
  setThemePanelOpen(isOpen);
});

themeOptions.forEach((option) => {
  option.addEventListener("click", () => {
    applyDisplayTheme(option.dataset.themeOption);
    setThemeStatus(`Previewing ${option.textContent} theme. Save to keep it on this device.`);
  });
});

themeSaveButton.addEventListener("click", saveDisplayTheme);

dataSourceToggle.addEventListener("click", () => {
  setDataSourceRailOpen(dataSourceToggle.getAttribute("aria-expanded") !== "true");
});

currencyToggle.addEventListener("click", () => {
  const isOpen = currencyToggle.getAttribute("aria-expanded") !== "true";
  if (isOpen) {
    setZoneFinderPanelOpen(false);
    setReportMenuOpen(false);
  }
  setCurrencyPanelOpen(isOpen);
});

currencyCloseButton.addEventListener("click", () => {
  setCurrencyPanelOpen(false);
  currencyToggle.focus();
});

zoneFinderToggle.addEventListener("click", () => {
  setZoneFinderPanelOpen(zoneFinderToggle.getAttribute("aria-expanded") !== "true");
});

zoneFinderCloseButton.addEventListener("click", () => {
  setZoneFinderPanelOpen(false);
  zoneFinderToggle.focus();
});

zoneFinderEntries.forEach((entry) => {
  entry.country.addEventListener("input", () => scheduleZoneFinderLookup(entry));
  entry.postal.addEventListener("input", () => scheduleZoneFinderLookup(entry));
  entry.country.addEventListener("change", () => scheduleZoneFinderLookup(entry));
  entry.postal.addEventListener("change", () => scheduleZoneFinderLookup(entry));
  entry.reset.addEventListener("click", () => resetZoneFinderEntry(entry));
  entry.results.addEventListener("click", async (event) => {
    const button = event.target.closest(".zone-result-copy");
    if (!button) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard access is unavailable in this browser.");
      await navigator.clipboard.writeText(button.dataset.zoneId);
      setZoneFinderEntryStatus(entry, `Copied zone ID ${button.dataset.zoneId}.`, "success");
    } catch (error) {
      setZoneFinderEntryStatus(entry, `Could not copy zone ID: ${error.message}`, "error");
    }
  });
});

zoneFinderSwapButton.addEventListener("click", () => {
  const [fromEntry, toEntry] = zoneFinderEntries;
  [fromEntry.country.value, toEntry.country.value] = [toEntry.country.value, fromEntry.country.value];
  [fromEntry.postal.value, toEntry.postal.value] = [toEntry.postal.value, fromEntry.postal.value];
  zoneFinderEntries.forEach(scheduleZoneFinderLookup);
});

zoneSearchSwapButton.addEventListener("click", () => {
  [fromZoneInput.value, toZoneInput.value] = [toZoneInput.value, fromZoneInput.value];
  updateFlowEndpoints(isZoneSearchMode);
});

document.addEventListener("pointerdown", (event) => {
  if (!event.target.closest(".theme-menu-wrap")) {
    setThemePanelOpen(false);
  }
  if (!event.target.closest(".report-menu-wrap")) {
    setReportMenuOpen(false);
  }
  if (!event.target.closest(".currency-menu-wrap") && !currencyPanel.hidden) {
    setCurrencyPanelOpen(false);
  }
  if (!event.target.closest("#zone-finder-panel") && !event.target.closest("#zone-finder-toggle") && !zoneFinderPanel.hidden) {
    setZoneFinderPanelOpen(false);
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !themePanel.hidden) {
    setThemePanelOpen(false);
    themeToggle.focus();
  }
  if (event.key === "Escape" && !issueReportForm.hidden) {
    setReportMenuOpen(false);
    reportMenuButton.focus();
  }
  if (event.key === "Escape" && !currencyPanel.hidden) {
    setCurrencyPanelOpen(false);
    currencyToggle.focus();
  }
  if (event.key === "Escape" && !zoneFinderPanel.hidden) {
    setZoneFinderPanelOpen(false);
    zoneFinderToggle.focus();
  }
});

issueReportForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!issueReportForm.reportValidity()) return;
  const issue = document.querySelector("#report-issue").value.trim();
  const recipient = issueReportForm.dataset.recipient;
  const subject = encodeURIComponent("MRS Lane Finder issue report");
  const body = encodeURIComponent(`Issue:\n${issue}`);
  window.location.href = `mailto:${recipient}?subject=${subject}&body=${body}`;
  setReportMenuOpen(false);
});

const displayMonth = (month) => {
  if (!month) return "NO MONTH SELECTED";
  const [year, number] = month.split("-").map(Number);
  return new Intl.DateTimeFormat("en", { month: "long", year: "numeric" }).format(new Date(year, number - 1, 1)).toUpperCase();
};

function updateFlowEndpoints(useZones = false) {
  flowOriginCode.textContent = (useZones && fromZoneInput.value.trim().toUpperCase())
    || document.querySelector("#from-country").value.trim().toUpperCase()
    || fromZoneInput.value.trim().toUpperCase()
    || "PICKUP";
  flowDestinationCode.textContent = (useZones && toZoneInput.value.trim().toUpperCase())
    || document.querySelector("#to-country").value.trim().toUpperCase()
    || toZoneInput.value.trim().toUpperCase()
    || "DELIVERY";
}

function updateSearchFieldRequirements(isZoneSearch = false) {
  document.querySelector("#from-country").required = !isZoneSearch;
  document.querySelector("#to-country").required = !isZoneSearch;
  const usesPostcode = ["DSV", "MAERSK_AIR", "MAERSK_OCEAN"].includes(activeSource);
  document.querySelector("#from-postal").required = usesPostcode && !isZoneSearch;
  document.querySelector("#to-postal").required = usesPostcode && !isZoneSearch;
}

function setZoneSearchMode(isZoneMode) {
  isZoneSearchMode = supportsZoneSearch && isZoneMode;
  searchModeToggle.hidden = !supportsZoneSearch;
  zoneSearchSection.hidden = !isZoneSearchMode;
  routeFields.hidden = isZoneSearchMode;
  searchButton.hidden = isZoneSearchMode;
  searchActions.hidden = isZoneSearchMode && activeSource !== "DSV";
  zoneModeButton.setAttribute("aria-pressed", String(isZoneSearchMode));
  routeModeButton.setAttribute("aria-pressed", String(!isZoneSearchMode));
  zoneSearchButton.disabled = !monthSelect.value || !isZoneSearchMode;
  updateSearchFieldRequirements(isZoneSearchMode);
  updateFlowEndpoints(isZoneSearchMode);
}

function setNotice(message, kind = "") {
  notice.textContent = message;
  notice.className = `notice ${kind}`;
}

function formatCurrencyAmount(value, currency) {
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(value);
}

function updateCurrencyConversion() {
  if (!currencyRatesData) return;
  const amountText = currencyAmount.value.trim();
  const amount = Number(amountText);
  const rates = currencyRatesData.rates;
  if (!amountText || !Number.isFinite(amount) || amount < 0) {
    currencyPairs.forEach((pair) => {
      pair.result.textContent = "Enter a valid non-negative amount.";
      pair.equivalent.textContent = "";
    });
    return;
  }
  currencyPairs.forEach((pair) => {
    const from = pair.from.value.trim().toUpperCase();
    const to = pair.to.value.trim().toUpperCase();
    if (!rates[from] || !rates[to]) {
      pair.result.textContent = "Choose supported currencies from the list.";
      pair.equivalent.textContent = "";
      return;
    }
    const exchangeRate = rates[to] / rates[from];
    const converted = amount * exchangeRate;
    if (!Number.isFinite(converted)) {
      pair.result.textContent = "The converted amount is outside the supported range.";
      pair.equivalent.textContent = "";
      return;
    }
    pair.result.textContent = formatCurrencyAmount(converted, to);
    pair.equivalent.textContent = `${formatCurrencyAmount(amount, from)} = ${formatCurrencyAmount(converted, to)} · 1 ${from} = ${new Intl.NumberFormat(undefined, { maximumSignificantDigits: 8 }).format(exchangeRate)} ${to}`;
  });
}

function populateCurrencyOptions(rates) {
  const displayNames = typeof Intl.DisplayNames === "function"
    ? new Intl.DisplayNames(["en"], { type: "currency" })
    : null;
  currencyOptions.replaceChildren(...Object.keys(rates).sort().map((code) => {
    const option = document.createElement("option");
    option.value = code;
    option.label = displayNames?.of(code) || code;
    return option;
  }));
}

function setCurrencyStatus(message, kind = "") {
  currencyRateStatus.textContent = message;
  currencyRateStatus.classList.toggle("error", kind === "error");
  currencyRateStatus.classList.toggle("success", kind === "success");
}

function restoreCurrencyPreferences() {
  let serialized;
  try {
    serialized = window.localStorage.getItem(currencyPreferencesStorageKey);
  } catch (error) {
    currencyPreferenceWarning = `Could not read saved currency settings: ${error.message}`;
    return;
  }
  if (serialized === null) return;

  try {
    const saved = JSON.parse(serialized);
    const amount = String(saved?.amount ?? "");
    const pairs = saved?.pairs;
    if (!amount.trim() || !Number.isFinite(Number(amount)) || Number(amount) < 0) {
      throw new Error("the saved amount is invalid.");
    }
    if (!Array.isArray(pairs) || pairs.length !== currencyPairs.length) {
      throw new Error("the saved currency pairs are incomplete.");
    }
    const normalizedPairs = pairs.map((pair) => {
      const from = typeof pair?.from === "string" ? pair.from.trim().toUpperCase() : "";
      const to = typeof pair?.to === "string" ? pair.to.trim().toUpperCase() : "";
      if (!/^[A-Z]{3}$/.test(from) || !/^[A-Z]{3}$/.test(to)) {
        throw new Error("a saved currency code is invalid.");
      }
      return { from, to };
    });
    currencyAmount.value = amount;
    currencyPairs.forEach((pair, index) => {
      pair.from.value = normalizedPairs[index].from;
      pair.to.value = normalizedPairs[index].to;
    });
  } catch (error) {
    currencyPreferenceWarning = `Could not restore saved currency settings: ${error.message}`;
  }
}

function saveCurrencyPreferences() {
  const amount = currencyAmount.value.trim();
  const numericAmount = Number(amount);
  const pairs = currencyPairs.map((pair) => ({
    from: pair.from.value.trim().toUpperCase(),
    to: pair.to.value.trim().toUpperCase(),
  }));
  if (!amount || !Number.isFinite(numericAmount) || numericAmount < 0) {
    setCurrencyStatus("Enter a valid non-negative amount before saving.", "error");
    return;
  }
  if (pairs.some((pair) => !/^[A-Z]{3}$/.test(pair.from) || !/^[A-Z]{3}$/.test(pair.to))) {
    setCurrencyStatus("Enter a valid 3-letter currency code in every pair before saving.", "error");
    return;
  }
  if (currencyRatesData && pairs.some((pair) => !currencyRatesData.rates[pair.from] || !currencyRatesData.rates[pair.to])) {
    setCurrencyStatus("Choose supported currencies in every pair before saving.", "error");
    return;
  }
  try {
    window.localStorage.setItem(currencyPreferencesStorageKey, JSON.stringify({ amount, pairs }));
  } catch (error) {
    setCurrencyStatus(`Could not save currency settings: ${error.message}`, "error");
    return;
  }
  currencyPreferenceWarning = "";
  setCurrencyStatus("Saved amount and pairs on this device.", "success");
}

restoreCurrencyPreferences();
restoreDisplayTheme();

async function loadCurrencyRates() {
  const requestId = ++currencyRateRequestId;
  currencyPairs.forEach((pair) => {
    pair.result.textContent = "Loading exchange rates…";
    pair.equivalent.textContent = "";
  });
  setCurrencyStatus(currencyPreferenceWarning, currencyPreferenceWarning ? "error" : "");
  try {
    const response = await fetch("/api/currency-rates", { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not load exchange rates.");
    if (payload.base !== "USD" || !payload.rates || !Number.isFinite(payload.rates.USD) || payload.rates.USD !== 1) {
      throw new Error("The exchange-rate response was incomplete.");
    }
    const rates = Object.fromEntries(Object.entries(payload.rates).filter(
      ([code, rate]) => /^[A-Z]{3}$/.test(code) && Number.isFinite(rate) && rate > 0,
    ));
    if (!rates.INR || !Object.keys(rates).length) throw new Error("The exchange-rate response did not include supported currencies.");
    if (requestId !== currencyRateRequestId) return;
    currencyRatesData = { ...payload, rates };
    populateCurrencyOptions(rates);
    updateCurrencyConversion();
  } catch (error) {
    if (requestId !== currencyRateRequestId) return;
    currencyRatesData = null;
    currencyPairs.forEach((pair) => {
      pair.result.textContent = "Exchange rate unavailable.";
      pair.equivalent.textContent = "";
    });
    setCurrencyStatus(error.message, "error");
  }
}

currencyAmount.addEventListener("input", updateCurrencyConversion);
currencySaveButton.addEventListener("click", saveCurrencyPreferences);
currencyPairs.forEach((pair) => {
  pair.from.addEventListener("input", updateCurrencyConversion);
  pair.to.addEventListener("input", updateCurrencyConversion);
});

function setFuelRatesNotice(message, kind = "") {
  fuelRatesNotice.textContent = message;
  fuelRatesNotice.className = `fuel-rates-notice ${kind}`;
}

function populateFuelRates(payload) {
  fuelWeek.value = payload.weekOf || "";
  fuelRateInputs.forEach((input) => {
    input.value = payload.rates?.[input.dataset.rate] ?? "";
  });
  setFuelRatesNotice(payload.updatedAt ? `Last saved ${new Date(payload.updatedAt).toLocaleString()}.` : "Rates are ready to update.");
}

async function loadFuelRates() {
  try {
    const response = await fetch("/api/fuel-rates");
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not load weekly fuel rates.");
    populateFuelRates(payload);
  } catch (error) {
    setFuelRatesNotice(error.message, "error");
  }
}

fuelRatesForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!fuelRatesForm.reportValidity()) return;
  const rates = Object.fromEntries(fuelRateInputs.map((input) => [input.dataset.rate, Number(input.value)]));
  saveFuelRatesButton.disabled = true;
  setFuelRatesNotice("Saving weekly rates…");
  try {
    const response = await fetch("/api/fuel-rates", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ weekOf: fuelWeek.value, rates }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not save weekly fuel rates.");
    populateFuelRates(payload);
    setFuelRatesNotice(`Rates saved for the week of ${payload.weekOf}.`, "success");
  } catch (error) {
    setFuelRatesNotice(error.message, "error");
  } finally {
    saveFuelRatesButton.disabled = false;
  }
});

function updateArchivePath() {
  const sourcePath = activeSource === "DSV" ? "data/monthly" : `data/monthly/${activeSource}`;
  archivePath.textContent = `${sourcePath}/${uploadMonth.value || "YYYY-MM"}/`;
}

function renderMonths(months) {
  const previous = monthSelect.value;
  monthSelect.replaceChildren();
  for (const item of months) {
    const option = document.createElement("option");
    option.value = item.month;
    option.textContent = `${item.month}  ·  ${Number(item.laneCount).toLocaleString()} lanes`;
    monthSelect.append(option);
  }
  monthSelect.disabled = months.length === 0;
  const selected = months.find((item) => item.month === previous) ?? months[0];
  if (selected) monthSelect.value = selected.month;
  updateMonthDetails(months);
}

function updateMonthDetails(months) {
  const selected = months.find((item) => item.month === monthSelect.value);
  const serviceNames = selected?.services?.length
    ? selected.services
    : activeSource === "TNT" ? ["Cost Sensitive", "Time Sensitive"] : [];
  const currentService = tntService.value;
  const uniqueServices = [...new Map(serviceNames.map((service) => [service.toLowerCase(), service])).values()];
  tntService.replaceChildren(...uniqueServices.map((service) => {
    const option = document.createElement("option");
    option.value = service;
    option.textContent = service;
    return option;
  }));
  tntService.disabled = !uniqueServices.length;
  if (uniqueServices.includes(currentService)) tntService.value = currentService;
  updateMaerskOceanFields();
  activeMonth.textContent = displayMonth(selected?.month);
  searchButton.disabled = !selected;
  zoneSearchButton.disabled = !selected || zoneSearchSection.hidden;
  if (!selected) {
    monthMeta.textContent = `Import a ${activeSource} workbook to create its first month.`;
    countryOptions.replaceChildren();
    return;
  }
  const imported = selected.importedAt ? new Date(selected.importedAt).toLocaleString() : "date unavailable";
  monthMeta.textContent = `${Number(selected.laneCount).toLocaleString()} lanes · imported ${imported}`;
  countryOptions.replaceChildren(...(selected.countries ?? []).map((country) => {
    const option = document.createElement("option");
    option.value = country;
    return option;
  }));
}

function updateMaerskOceanFields() {
  const isMaerskOcean = activeSource === "MAERSK_OCEAN";
  const isFcl = isMaerskOcean && tntService.value === "FCL";
  document.querySelector('label[for="tnt-service"] span').textContent = isMaerskOcean ? "Calculator type" : "Service type";
  document.querySelector("#maersk-equipment-field").hidden = !isFcl;
  maerskEquipment.disabled = !isFcl;
  maerskEquipment.required = isFcl;
  document.querySelector("#cargo-weight-field").hidden = isFcl;
  document.querySelector("#volumetric-weight-field").hidden = isFcl;
  cargoWeightInput.disabled = isFcl;
  volumetricWeightInput.disabled = isFcl;
  cargoWeightInput.required = !isFcl;
  volumetricWeightInput.required = !isFcl;
  if (isMaerskOcean) {
    shipmentNote.textContent = isFcl
      ? "FCL is priced per container; the base quote includes the first 10 customs lines."
      : "LCL chargeable volume is the greater of volume or weight ÷ 1,000; the base quote includes the first 10 customs lines.";
  }
}

tntService.addEventListener("change", updateMaerskOceanFields);

async function loadMonths(preferredMonth = "") {
  const response = await fetch(`/api/months?source=${encodeURIComponent(activeSource)}`);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Could not load monthly files.");
  renderMonths(payload.months ?? []);
  if (preferredMonth && [...monthSelect.options].some((option) => option.value === preferredMonth)) {
    monthSelect.value = preferredMonth;
  }
  updateMonthDetails(payload.months ?? []);
  await loadZoneOptions();
  return payload.months ?? [];
}

async function loadZoneOptions() {
  zoneCodeOptions.replaceChildren();
  if (!supportsZoneSearch || !monthSelect.value) return;
  const query = new URLSearchParams({ source: activeSource, month: monthSelect.value });
  const response = await fetch(`/api/zones?${query}`);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Could not load zone suggestions.");
  zoneCodeOptions.replaceChildren(...payload.zones.map((zone) => {
    const option = document.createElement("option");
    option.value = zone;
    return option;
  }));
}

async function selectSource(source) {
  activeSource = source;
  isCompareMode = false;
  supplyFlow.dataset.source = source;
  const isTnt = source === "TNT";
  const isDhl = source === "DHL";
  const isMaerskAir = source === "MAERSK_AIR";
  const isMaerskOcean = source === "MAERSK_OCEAN";
  const isCountrySearch = source !== "DSV";
  supportsZoneSearch = ["DSV", "MAERSK_AIR", "MAERSK_OCEAN"].includes(source);
  if (!supportsZoneSearch) {
    fromZoneInput.value = "";
    toZoneInput.value = "";
    zoneCodeOptions.replaceChildren();
  }
  const serviceChoices = isMaerskOcean
    ? [["LCL", "LCL"], ["FCL", "FCL"]]
    : [["Cost Sensitive", "Cost Sensitive"], ["Time Sensitive", "Time Sensitive"]];
  const selectedService = serviceChoices.some(([value]) => value === tntService.value)
    ? tntService.value
    : serviceChoices[0][0];
  tntService.replaceChildren(...serviceChoices.map(([value, label]) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    return option;
  }));
  tntService.value = selectedService;
  sourceOptions.forEach((option) => {
    const selected = option.dataset.source === source;
    option.classList.toggle("is-active", selected);
    option.setAttribute("aria-selected", String(selected));
    option.tabIndex = selected ? 0 : -1;
  });
  document.querySelector("#search-form").dataset.source = source;
  document.querySelectorAll(".dsv-only").forEach((element) => { element.hidden = isCountrySearch; });
  document.querySelectorAll(".route-postal-field").forEach((element) => { element.hidden = source === "TNT" || source === "DHL"; });
  document.querySelectorAll(".country-service-only").forEach((element) => { element.hidden = !isCountrySearch; });
  fuelRatesPanel.hidden = !isDhl;
  const usesPostcode = source === "DSV" || isMaerskAir || isMaerskOcean;
  document.querySelector("#from-postal").disabled = !usesPostcode;
  document.querySelector("#to-postal").disabled = !usesPostcode;
  document.querySelector("#from-postal-label").textContent = isMaerskAir || isMaerskOcean ? "Origin ZIP / postcode" : "DSV postcode";
  document.querySelector("#to-postal-label").textContent = isMaerskAir || isMaerskOcean ? "Destination ZIP / postcode" : "DSV postcode";
  document.querySelector("#loading-meter").disabled = isCountrySearch;
  document.querySelector("#loading-meter").required = !isCountrySearch;
  tntService.required = isCountrySearch;
  document.querySelector("#from-country").closest("label").querySelector("span").textContent = isCountrySearch ? "Origin country" : "Country code";
  document.querySelector("#to-country").closest("label").querySelector("span").textContent = isCountrySearch ? "Destination country" : "Country code";
  setZoneSearchMode(false);
  pageTitle.textContent = "Find a lane";
  shipmentNote.textContent = isTnt
    ? "Enter shipment weight and volume for the per-consignment quote."
    : isDhl
      ? "Enter shipment weight and volume to calculate DHL freight and fuel surcharge."
      : isMaerskAir
        ? "Enter shipment weight and volume to calculate Maersk AIR freight, surcharges and transit."
      : "Enter the shipment values to calculate lane costs.";
  updateMaerskOceanFields();
  const usesXlsb = isTnt || isMaerskAir || isMaerskOcean;
  workbookFile.accept = usesXlsb ? ".xlsb,application/vnd.ms-excel.sheet.binary.macroEnabled.12" : ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  fileName.textContent = `Choose a ${usesXlsb ? ".xlsb" : ".xlsx"} file`;
  workbookFile.value = "";
  uploadButton.disabled = true;
  updateArchivePath();
  setNotice("");
  renderCachedResults();
  try {
    await loadMonths();
  } catch (error) {
    setNotice(error.message, "error");
  }
}

sourceOptions.forEach((option) => {
  option.addEventListener("click", () => selectSource(option.dataset.source));
  option.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      const nextIndex = sourceOptions.findIndex((item) => item.dataset.source === activeSource) + (event.key === "ArrowRight" ? 1 : -1);
      const wrappedIndex = (nextIndex + sourceOptions.length) % sourceOptions.length;
      sourceOptions[wrappedIndex].focus();
      selectSource(sourceOptions[wrappedIndex].dataset.source);
    }
  });
});

function getField(lane, label) {
  return lane.fields?.find((field) => field.label === label)?.value ?? "";
}

function formatNumber(value) {
  return Number(value ?? 0).toLocaleString("en", { maximumFractionDigits: 2 });
}

function formatMoney(value, currency) {
  return `${Number(value ?? 0).toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${escapeHtml(currency || "EUR")}`;
}

function renderLane(lane) {
  const quote = lane.quote;
  const status = lane.status || "Status unavailable";
  const isActive = status.trim().toLowerCase() === "active";
  const currency = quote.currency || "EUR";
  const rows = [
    ["Freight cost", quote.ltl.freight, quote.ftl.freight],
    ["Fuel Charges %", quote.ltl.fuel, quote.ftl.fuel],
    ["MAUT&ETS%Trucking (Surcharge)", quote.ltl.maut, quote.ftl.maut],
    ["(Export) Custom Fee (incl 10 lines)", quote.ltl.custom, quote.ftl.custom],
    ["ETS % Trucking (Surcharge)", quote.ltl.ets, quote.ftl.ets],
    ["Total cost in " + currency, quote.ltl.total, quote.ftl.total],
  ];
  const costRows = rows.map(([label, ltl, ftl], index) => `<tr class="${index === rows.length - 1 ? "total-row" : ""}"><th scope="row">${escapeHtml(label)}</th><td>${formatMoney(ltl, currency)}</td><td>${formatMoney(ftl, currency)}</td></tr>`).join("");
  const facts = [
    ["Comments", getField(lane, "Comments") || getField(lane, "DSV Commnets")],
    ["Service", lane.service],
    ["Truck Type", getField(lane, "Truck Type")],
  ].filter(([, value]) => value);
  const factRows = facts.map(([label, value]) => `<div class="lane-fact"><strong>${escapeHtml(label)}</strong><span>${escapeHtml(value)}</span></div>`).join("");
  const scheduleRows = [
    ["Transit time (working days)", [
      ["Groupage < 2500 kgs", getField(lane, "Transit time Groupage < 2500 kgs (working days)")],
      ["Part load > 2501 kgs", getField(lane, "Transit time Part load > 2501 kgs (working days)")],
      ["FTL", getField(lane, "Transit time, working days (FTL)")],
    ]],
    ["Pick up days", [
      ["Groupage", getField(lane, "Pick up days (1,2,3,4,5) (Groupage)")],
      ["Part load", getField(lane, "Pick up days  (1,2,3,4,5) (Part Load)")],
      ["Full load", getField(lane, "Pick up days  (1,2,3,4,5) (Full Load)")],
    ]],
  ];
  const schedules = scheduleRows.map(([title, columns]) => `<section class="schedule-section"><h4>${escapeHtml(title)}</h4><div class="schedule-grid">${columns.map(([label, value]) => `<div class="schedule-item"><small>${escapeHtml(label)}</small><strong>${escapeHtml(value || "—")}</strong></div>`).join("")}</div></section>`).join("");

  return `<article class="calculator-card">
    <header class="calculator-title">
      <div><span class="eyebrow">LANE ID</span><h3>${escapeHtml(lane.id || "—")}</h3></div>
      <span class="status-pill ${isActive ? "" : "inactive"}">${escapeHtml(status)}</span>
    </header>
    <div class="calculator-overview">
      <div class="lane-overview">
        <div class="zone-route"><span>${escapeHtml(lane.fromZone)}</span><b>to</b><span>${escapeHtml(lane.toZone)}</span></div>
        <div class="lane-route">
          <div class="place"><small>Origin</small><strong>${escapeHtml(lane.fromCity || "—")}</strong><span>${escapeHtml(lane.fromCountry)} · ${escapeHtml(lane.fromPostal)}</span></div>
          <span class="route-arrow" aria-hidden="true">→</span>
          <div class="place"><small>Destination</small><strong>${escapeHtml(lane.toCity || "—")}</strong><span>${escapeHtml(lane.toCountry)} · ${escapeHtml(lane.toPostal)}</span></div>
        </div>
      </div>
      <div class="shipment-readout-wrap">
        <div class="readout-heading"><span class="eyebrow">SHIPMENT CALCULATION</span><strong>${formatNumber(quote.chargeableWeight)} KG CHARGEABLE</strong></div>
        <table class="shipment-readout">
          <thead><tr><th scope="col">Category</th><th scope="col">Input</th><th scope="col">Weight kg</th></tr></thead>
          <tbody>
            <tr><th scope="row">Cargo weight</th><td>${formatNumber(quote.cargoWeight)} KG</td><td>${formatNumber(quote.cargoEquivalent)}</td></tr>
            <tr><th scope="row">Loading meter</th><td>${formatNumber(quote.loadingMeter)} LDM</td><td>${formatNumber(quote.loadingEquivalent)}</td></tr>
            <tr><th scope="row">Volumetric weight</th><td>${formatNumber(quote.volumetricWeight)} M³</td><td>${formatNumber(quote.volumeEquivalent)}</td></tr>
            <tr class="chargeable-row"><th scope="row">Chargeable weight</th><td colspan="2">${formatNumber(quote.chargeableWeight)} KG</td></tr>
          </tbody>
        </table>
      </div>
    </div>
    <table class="cost-table">
      <thead><tr><th scope="col">Cost item</th><th scope="col">LTL</th><th scope="col">FTL</th></tr></thead>
      <tbody>${costRows}</tbody>
    </table>
    <details class="lane-more"><summary>Lane details · service, transit and pickup</summary><div class="lane-more-content"><div class="lane-facts">${factRows}</div>${schedules}</div></details>
  </article>`;
}

function renderTntLane(lane) {
  const quote = lane.quote;
  const currency = quote.currency || "EUR";
  const fuelPercent = `${formatNumber(quote.fuelRate * 100)}%`;
  const details = lane.fields
    .filter((field) => field.value && !["Combi", "ID", "Service", "Currency"].includes(field.label) && !field.label.toLowerCase().includes("fuel surcharge"))
    .map((field) => `<div class="detail-item"><small>${escapeHtml(field.label)}</small><span>${escapeHtml(field.value)}</span></div>`)
    .join("");

  return `<article class="calculator-card">
    <header class="calculator-title">
      <div><span class="eyebrow">TNT GLOBAL PER CON</span><h3>${escapeHtml(lane.id || lane.laneKey)}</h3></div>
      <span class="status-pill">${escapeHtml(lane.service)}</span>
    </header>
    <div class="calculator-overview">
      <div class="lane-overview">
        <div class="zone-route"><span>${escapeHtml(lane.fromCountry)}</span><b>to</b><span>${escapeHtml(lane.toCountry)}</span></div>
        <div class="lane-route">
          <div class="place"><small>Origin country</small><strong>${escapeHtml(lane.fromCountry)}</strong><span>${escapeHtml(lane.fromZone)}</span></div>
          <span class="route-arrow" aria-hidden="true">→</span>
          <div class="place"><small>Destination country</small><strong>${escapeHtml(lane.toCountry)}</strong><span>${escapeHtml(lane.toZone)}</span></div>
        </div>
      </div>
      <div class="shipment-readout-wrap">
        <div class="readout-heading"><span class="eyebrow">SHIPMENT CALCULATION</span><strong>${formatNumber(quote.chargeableWeight)} KG CHARGEABLE</strong></div>
        <table class="shipment-readout">
          <thead><tr><th scope="col">Category</th><th scope="col">Input</th><th scope="col">Weight kg</th></tr></thead>
          <tbody>
            <tr><th scope="row">Shipment weight</th><td>${formatNumber(quote.cargoWeight)} KG</td><td>${formatNumber(quote.cargoWeight)}</td></tr>
            <tr><th scope="row">Volume</th><td>${formatNumber(quote.volume)} M³</td><td>${formatNumber(quote.volumeEquivalent)}</td></tr>
            <tr class="chargeable-row"><th scope="row">Chargeable weight</th><td colspan="2">${formatNumber(quote.chargeableWeight)} KG</td></tr>
          </tbody>
        </table>
      </div>
    </div>
    <table class="cost-table tnt-cost-table">
      <thead><tr><th scope="col">Cost item</th><th scope="col">Per consignment</th></tr></thead>
      <tbody>
        <tr><th scope="row">Freight cost</th><td>${formatMoney(quote.freight, currency)}</td></tr>
        <tr><th scope="row">Fuel surcharge (${fuelPercent})</th><td>${formatMoney(quote.fuel, currency)}</td></tr>
        <tr class="total-row"><th scope="row">Total per consignment</th><td>${formatMoney(quote.total, currency)}</td></tr>
      </tbody>
    </table>
    <details class="lane-more"><summary>TNT lane information and fees</summary><div class="lane-more-content"><div class="detail-grid">${details || "<span>No additional lane information.</span>"}</div></div></details>
  </article>`;
}

function renderMaerskAirLane(lane) {
  const quote = lane.quote;
  const currency = quote.currency || "USD";
  const formatGroupTotal = (value) => `${Math.round(value).toLocaleString("en")} ${escapeHtml(currency)}`;
  const formatCharge = (value) => value ? formatMoney(value, currency) : "—";
  return `<article class="calculator-card maersk-air-card">
    <header class="calculator-title">
      <div><span class="eyebrow">MAERSK AIR FREIGHT COST</span><h3>${escapeHtml(lane.id || lane.laneKey)}</h3></div>
      <span class="status-pill">${escapeHtml(lane.service)}</span>
    </header>
    <div class="calculator-overview">
      <div class="lane-overview">
        <div class="zone-route"><span>${escapeHtml(lane.fromZone)}</span><b>to</b><span>${escapeHtml(lane.toZone)}</span></div>
        <div class="lane-route">
          <div class="place"><small>Origin</small><strong>${escapeHtml(lane.fromCity || lane.fromCountry)}</strong><span>${escapeHtml(lane.fromCountry)} · ${escapeHtml(lane.fromPostal)}</span></div>
          <span class="route-arrow" aria-hidden="true">→</span>
          <div class="place"><small>Destination</small><strong>${escapeHtml(lane.toCity || lane.toCountry)}</strong><span>${escapeHtml(lane.toCountry)} · ${escapeHtml(lane.toPostal)}</span></div>
        </div>
      </div>
      <div class="shipment-readout-wrap">
        <div class="readout-heading"><span class="eyebrow">SHIPMENT CALCULATION</span><strong>${formatNumber(quote.chargeableWeight)} KG CHARGEABLE</strong></div>
        <table class="shipment-readout">
          <thead><tr><th scope="col">Category</th><th scope="col">Input</th><th scope="col">Weight kg</th></tr></thead>
          <tbody>
            <tr><th scope="row">Cargo weight</th><td>${formatNumber(quote.cargoWeight)} KG</td><td>${formatNumber(quote.cargoWeight)}</td></tr>
            <tr><th scope="row">Cargo volume</th><td>${formatNumber(quote.volume)} M³</td><td>${formatNumber(quote.volumeEquivalent)}</td></tr>
            <tr class="chargeable-row"><th scope="row">Chargeable weight</th><td colspan="2">${formatNumber(quote.chargeableWeight)} KG</td></tr>
          </tbody>
        </table>
      </div>
    </div>
    <table class="cost-table tnt-cost-table">
      <thead><tr><th scope="col">Cost item</th><th scope="col">Amount</th></tr></thead>
      <tbody>
        <tr class="maersk-section-row"><th colspan="2">Pre-carriage</th></tr>
        <tr><th scope="row">Pickup</th><td>${formatCharge(quote.pre.pickup)}</td></tr>
        <tr><th scope="row">Fuel surcharge</th><td>${formatCharge(quote.pre.fuel)}</td></tr>
        <tr><th scope="row">Export handling</th><td>${formatCharge(quote.pre.handling)}</td></tr>
        <tr><th scope="row">Export documents</th><td>${formatCharge(quote.pre.documents)}</td></tr>
        <tr><th scope="row">Export customs</th><td>${formatCharge(quote.pre.customs)}</td></tr>
        <tr><th scope="row">Extra entry per line (${formatMoney(quote.pre.extraEntry, currency)} each)</th><td>—</td></tr>
        <tr><th scope="row">ENS/ICS fee</th><td>${formatCharge(quote.pre.ens)}</td></tr>
        <tr class="maersk-subtotal"><th scope="row">Pre-carriage total</th><td>${formatGroupTotal(quote.pre.total)}</td></tr>
        <tr class="maersk-section-row"><th colspan="2">Air port to air port</th></tr>
        <tr><th scope="row">Air freight</th><td>${formatCharge(quote.main.freight)}</td></tr>
        <tr><th scope="row">Fuel surcharge</th><td>${formatCharge(quote.main.fuel)}</td></tr>
        <tr><th scope="row">Screening fee</th><td>${formatCharge(quote.main.screening)}</td></tr>
        <tr class="maersk-subtotal"><th scope="row">Air port to air port total</th><td>${formatGroupTotal(quote.main.total)}</td></tr>
        <tr class="maersk-section-row"><th colspan="2">On-carriage</th></tr>
        <tr><th scope="row">Delivery</th><td>${formatCharge(quote.on.freight)}</td></tr>
        <tr><th scope="row">Fuel surcharge</th><td>${formatCharge(quote.on.fuel)}</td></tr>
        <tr><th scope="row">Import handling</th><td>${formatCharge(quote.on.handling)}</td></tr>
        <tr><th scope="row">Import documents</th><td>${formatCharge(quote.on.documents)}</td></tr>
        <tr><th scope="row">Customs clearance</th><td>${formatCharge(quote.on.customsClearance)}</td></tr>
        <tr><th scope="row">Extra entry per line (${formatMoney(quote.on.extraEntryRate, currency)} each)</th><td>—</td></tr>
        <tr class="maersk-subtotal"><th scope="row">On-carriage total</th><td>${formatGroupTotal(quote.on.total)}</td></tr>
        <tr class="total-row"><th scope="row">Total charges</th><td>${formatGroupTotal(quote.total)}</td></tr>
      </tbody>
    </table>
    <details class="lane-more"><summary>Maersk lane, airport and transit details</summary><div class="lane-more-content"><div class="detail-grid">
      ${[
        ["Airline", lane.airline], ["Origin airport", lane.airportFrom], ["Destination airport", lane.airportTo],
        ["Pickup to airport", lane.transitPickup], ["Airport to airport", lane.transitAirport],
        ["Airport to delivery", lane.transitDestination], ["Total transit", lane.totalTransit],
        ["From region", lane.fromRegion], ["To region", lane.toRegion],
      ].filter(([, value]) => value).map(([label, value]) => `<div class="detail-item"><small>${escapeHtml(label)}</small><span>${escapeHtml(value)}</span></div>`).join("")}
    </div></div></details>
  </article>`;
}

function renderMaerskOceanLane(route) {
  const service = route.service;
  const currency = route.quote.currency || "USD";
  const transitDays = (value) => value ? `${escapeHtml(value)} days` : "—";
  const formatCharge = (value) => {
    if (!value) return "—";
    return service === "FCL"
      ? `${Math.round(Number(value)).toLocaleString("en")} ${escapeHtml(currency)}`
      : formatMoney(value, currency);
  };
  const legCards = route.legs.map((lane, index) => {
    const quote = lane.quote;
    const rows = [
      ["PRE-CARRIAGE", [
        ["Pickup", quote.pre.pickup],
        ["Fuel surcharge", quote.pre.fuel],
        ["THC", quote.pre.thc],
        ["Export customs (incl. 10 lines)", quote.pre.customs],
        [`Customs per line (after 10 lines · ${formatMoney(quote.pre.extraEntryRate, currency)} each)`, quote.pre.extraEntries],
        ["VGM administration fee", quote.pre.vgm],
        ["Weighing fee", quote.pre.weighing],
        ["Handling", quote.pre.handling],
      ], quote.pre.total],
      ["MAIN-CARRIAGE", [
        ["Ocean freight", quote.main.freight],
        ["Low sulfur surcharge", quote.main.lowSulfur],
        ["BAF", quote.main.baf],
        ["ETS", quote.main.ets],
        ["Import service charge", quote.main.importService],
        ["Bill of lading", quote.main.billOfLading],
        ["SCM", quote.main.scm],
      ], quote.main.total],
      ["ON-CARRIAGE", [
        ["Delivery", quote.on.delivery],
        ["Fuel surcharge", quote.on.fuel],
        ["THC", quote.on.thc],
        ["Customs clearance (incl. 10 lines)", quote.on.customsClearance],
        [`Extra entry per line (after 10 lines · ${formatMoney(quote.on.extraEntryRate, currency)} each)`, quote.on.extraEntries],
        ["Handling", quote.on.handling],
      ], quote.on.total],
    ];
    const costRows = rows.map(([section, charges, subtotal]) => `
      <tr class="maersk-section-row"><th colspan="2">${section}</th></tr>
      ${charges.map(([label, amount]) => `<tr><th scope="row">${label}</th><td>${formatCharge(amount)}</td></tr>`).join("")}
      <tr class="maersk-subtotal"><th scope="row">${section === "PRE-CARRIAGE" ? "Pre-carriage" : section === "MAIN-CARRIAGE" ? "Port to port" : "On-carriage"} total</th><td>${formatCharge(subtotal)}</td></tr>`).join("");
    const location = `${lane.fromCity || lane.fromCountry} → ${lane.toCity || lane.toCountry}`;
    return `<section class="maersk-ocean-leg">
      <header class="calculator-title">
        <div><span class="eyebrow">${escapeHtml(service)}${service === "FCL" ? ` · ${escapeHtml(lane.equipmentType)}` : ""}</span><h4>Lane ${escapeHtml(lane.id)}</h4></div>
        <span class="status-pill">${escapeHtml(lane.fromPort || "—")} → ${escapeHtml(lane.toPort || "—")}</span>
      </header>
      <div class="maersk-ocean-route"><strong>${escapeHtml(location)}</strong><span>${escapeHtml(lane.fromCountry)} ${escapeHtml(lane.fromPostal)} → ${escapeHtml(lane.toCountry)} ${escapeHtml(lane.toPostal)}</span></div>
      <table class="cost-table tnt-cost-table">
        <thead><tr><th scope="col">Cost item · Leg ${index + 1}</th><th scope="col">Total cost</th></tr></thead>
        <tbody>${costRows}<tr class="total-row"><th scope="row">Total charges</th><td>${formatCharge(quote.total)}</td></tr></tbody>
      </table>
      <div class="maersk-ocean-transit" aria-label="Transit days">
        <div><small>Pre-carriage</small><strong>${transitDays(lane.preTransit)}</strong></div>
        <div><small>Port to port</small><strong>${transitDays(lane.portTransit)}</strong></div>
        <div><small>On-carriage</small><strong>${transitDays(lane.onTransit)}</strong></div>
        <div class="transit-total"><small>Door to door</small><strong>${transitDays(lane.totalTransit)}</strong></div>
      </div>
    </section>`;
  }).join("");
  const shipmentSummary = service === "LCL"
    ? `<div class="maersk-ocean-summary"><span>Chargeable CBM</span><strong>${formatNumber(route.quote.chargeableCBM)} M³</strong><small>Shipment: ${formatNumber(route.quote.cargoWeight)} kg · ${formatNumber(route.quote.volume)} m³</small><small>Uses the greater of volume or weight ÷ 1,000.</small></div>`
    : `<div class="maersk-ocean-summary"><span>Equipment type</span><strong>${escapeHtml(route.quote.equipmentType)}</strong><small>FCL charges are calculated per container.</small></div>`;
  return `<article class="calculator-card maersk-ocean-card">
    <header class="calculator-title">
      <div><span class="eyebrow">MAERSK OCEAN ${escapeHtml(service)}</span><h3>${escapeHtml(route.fromCity || route.fromCountry)} → ${escapeHtml(route.toCity || route.toCountry)}</h3></div>
      <span class="status-pill">${route.legs.length} leg${route.legs.length === 1 ? "" : "s"}</span>
    </header>
    <div class="maersk-ocean-summary-row">
      <div class="zone-route"><span>${escapeHtml(route.fromZone)}</span><b>to</b><span>${escapeHtml(route.toZone)}</span></div>
      ${shipmentSummary}
    </div>
    ${legCards}
  </article>`;
}

function renderDhlLane(lane) {
  const quote = lane.quote;
  const currency = quote.currency || "EUR";
  const fuelPercent = `${formatNumber(quote.fuelRate * 100)}%`;
  const details = lane.fields
    .filter((field) => field.value && !["ID", "Service", "Currency"].includes(field.label) && !field.label.toLowerCase().includes("fuel surcharge"))
    .map((field) => `<div class="detail-item"><small>${escapeHtml(field.label)}</small><span>${escapeHtml(field.value)}</span></div>`)
    .join("");

  return `<article class="calculator-card">
    <header class="calculator-title">
      <div><span class="eyebrow">DHL EXPRESS</span><h3>${escapeHtml(lane.id || lane.laneKey)}</h3></div>
      <span class="status-pill">${escapeHtml(lane.service)}</span>
    </header>
    <div class="calculator-overview">
      <div class="lane-overview">
        <div class="zone-route"><span>${escapeHtml(lane.fromCountry)}</span><b>to</b><span>${escapeHtml(lane.toCountry)}</span></div>
        <div class="lane-route">
          <div class="place"><small>Origin country</small><strong>${escapeHtml(lane.fromCountry)}</strong><span>${escapeHtml(lane.fromZone)}</span></div>
          <span class="route-arrow" aria-hidden="true">→</span>
          <div class="place"><small>Destination country</small><strong>${escapeHtml(lane.toCountry)}</strong><span>${escapeHtml(lane.toZone)}</span></div>
        </div>
      </div>
      <div class="shipment-readout-wrap">
        <div class="readout-heading"><span class="eyebrow">SHIPMENT CALCULATION</span><strong>${formatNumber(quote.chargeableWeight)} KG CHARGEABLE</strong></div>
        <table class="shipment-readout">
          <thead><tr><th scope="col">Category</th><th scope="col">Input</th><th scope="col">Weight kg</th></tr></thead>
          <tbody>
            <tr><th scope="row">Shipment weight</th><td>${formatNumber(quote.cargoWeight)} KG</td><td>${formatNumber(quote.cargoWeight)}</td></tr>
            <tr><th scope="row">Volume</th><td>${formatNumber(quote.volume)} M³</td><td>${formatNumber(quote.volumeEquivalent)}</td></tr>
            <tr class="chargeable-row"><th scope="row">Chargeable weight</th><td colspan="2">${formatNumber(quote.chargeableWeight)} KG</td></tr>
          </tbody>
        </table>
      </div>
    </div>
    <table class="cost-table tnt-cost-table">
      <thead><tr><th scope="col">Cost item</th><th scope="col">Per shipment</th></tr></thead>
      <tbody>
        <tr><th scope="row">Freight cost</th><td>${formatMoney(quote.freight, currency)}</td></tr>
        <tr><th scope="row">Custom clearance</th><td>${formatMoney(quote.custom, currency)}</td></tr>
        <tr><th scope="row">Fuel surcharge (${fuelPercent})</th><td>${formatMoney(quote.fuel, currency)}</td></tr>
        <tr class="total-row"><th scope="row">Total per shipment</th><td>${formatMoney(quote.total, currency)}</td></tr>
      </tbody>
    </table>
    <details class="lane-more"><summary>DHL lane information</summary><div class="lane-more-content"><div class="detail-grid">${details || "<span>No additional lane information.</span>"}</div></div></details>
  </article>`;
}

function renderResults(payload, source, includeAllOptions = false) {
  const matchedLanes = payload.lanes ?? [];
  const lanes = includeAllOptions ? matchedLanes : matchedLanes.slice(0, 1);
  const providerName = { TNT: "TNT / FedEx", DHL: "DHL Express", DSV: "DSV Road", MAERSK_AIR: "Maersk AIR", MAERSK_OCEAN: "Maersk Sea" }[source];
  let content;
  if (!lanes.length) {
    const zonesKnown = payload.originZone && payload.destinationZone;
    const emptyText = source === "TNT"
      ? "No Global per con lane matches these countries and service."
      : source === "DHL"
        ? "No DHL lane matches these countries and service."
        : source === "MAERSK_AIR"
          ? payload.zoneSearch ? "No Maersk AIR lane matches this zone pair and service." : "No Maersk AIR lane matches these countries and service."
          : source === "MAERSK_OCEAN"
            ? payload.zoneSearch ? "No Maersk Ocean route matches this zone pair, service, and equipment." : "No Maersk Ocean route matches these countries, postcodes, service and equipment."
        : payload.zoneSearch
          ? "No active DSV lane was found for this zone pair."
          : zonesKnown ? "No active lane was found for these postcode zones." : "No matching lane or postcode-zone mapping was found.";
    content = `<div class="empty-state provider-empty"><p>${emptyText}</p></div>`;
  } else if (source === "TNT") {
    content = `<div class="match-banner"><span>Country and service match in the TNT Global per con sheet.</span><span class="match-tag">Global lane</span></div>${lanes.map(renderTntLane).join("")}`;
  } else if (source === "DHL") {
    content = `<div class="match-banner"><span>Country and service match in the DHL Express sheet. The displayed fuel rate is from the active week.</span><span class="match-tag">DHL lane</span></div>${lanes.map(renderDhlLane).join("")}`;
  } else if (source === "MAERSK_AIR") {
    const message = payload.zoneSearch
      ? "Zone pair and service match in the Maersk AIR Rate sheet."
      : "Country and service match in the Maersk AIR Rate sheet.";
    content = `<div class="match-banner"><span>${message}</span><span class="match-tag">${payload.zoneSearch ? "Zone match" : "Maersk AIR lane"}</span></div>${lanes.map(renderMaerskAirLane).join("")}`;
  } else if (source === "MAERSK_OCEAN") {
    const matchDescription = payload.zoneSearch
      ? `Zone pair matched in the Maersk Ocean rate sheet: ${escapeHtml(payload.originZone)} → ${escapeHtml(payload.destinationZone)}.`
      : payload.matchType === "zone"
      ? "No exact postcode route; showing routes matched by postcode zones."
      : "Postcode route matched in the Maersk Ocean rate sheet.";
    content = `<div class="match-banner"><span>${matchDescription}</span><span class="match-tag ${payload.matchType === "zone" ? "zone" : ""}">${payload.matchType === "zone" ? "Zone match" : "Exact postcode"}</span></div>${lanes.map(renderMaerskOceanLane).join("")}`;
  } else {
    const isZone = payload.matchType === "zone";
    const explanation = payload.zoneSearch
      ? `Zone pair matched: ${escapeHtml(payload.originZone)} → ${escapeHtml(payload.destinationZone)}.`
      : isZone
        ? `No exact postcode lane. Showing lanes for ${escapeHtml(payload.originZone)} → ${escapeHtml(payload.destinationZone)}.`
      : "Both country and postcode match the lane record.";
    content = `<div class="match-banner"><span>${explanation}</span><span class="match-tag ${isZone ? "zone" : ""}">${isZone ? "Zone match" : "Exact postcode"}</span></div>${lanes.map(renderLane).join("")}`;
  }
  return content;
}

function renderCompareLane(lane, source) {
  const quote = lane.quote;
  const currency = quote.currency || "EUR";
  const origin = lane.fromCity || lane.fromCountry || "—";
  const destination = lane.toCity || lane.toCountry || "—";
  const locationDetails = source === "DSV"
    ? `<span>${escapeHtml(lane.fromCountry)} · ${escapeHtml(lane.fromPostal)} → ${escapeHtml(lane.toCountry)} · ${escapeHtml(lane.toPostal)}</span>`
    : `<span>${escapeHtml(lane.fromZone || "")} → ${escapeHtml(lane.toZone || "")}</span>`;
  const weight = source === "MAERSK_OCEAN"
    ? quote.service === "LCL"
      ? `<div class="compare-metric"><span>Chargeable volume</span><strong>${formatNumber(quote.chargeableCBM)} M³</strong></div>`
      : `<div class="compare-metric"><span>Equipment</span><strong>${escapeHtml(quote.equipmentType)}</strong></div>`
    : `<div class="compare-metric"><span>Chargeable weight</span><strong>${formatNumber(quote.chargeableWeight)} KG</strong></div>`;
  let rates;
  if (source === "DSV") {
    rates = `<div class="compare-rate-row"><span>LTL fuel included</span><strong>${formatMoney(quote.ltl.fuel, currency)}</strong></div><div class="compare-rate-row compare-total"><span>LTL total</span><strong>${formatMoney(quote.ltl.total, currency)}</strong></div><div class="compare-rate-row"><span>FTL fuel included</span><strong>${formatMoney(quote.ftl.fuel, currency)}</strong></div><div class="compare-rate-row compare-total"><span>FTL total</span><strong>${formatMoney(quote.ftl.total, currency)}</strong></div>`;
  } else if (source === "TNT") {
    rates = `<div class="compare-rate-row"><span>Freight</span><strong>${formatMoney(quote.freight, currency)}</strong></div><div class="compare-rate-row"><span>Fuel included</span><strong>${formatMoney(quote.fuel, currency)}</strong></div><div class="compare-rate-row compare-total"><span>Total per consignment</span><strong>${formatMoney(quote.total, currency)}</strong></div>`;
  } else if (source === "DHL") {
    rates = `<div class="compare-rate-row"><span>Freight</span><strong>${formatMoney(quote.freight, currency)}</strong></div><div class="compare-rate-row"><span>Custom clearance</span><strong>${formatMoney(quote.custom, currency)}</strong></div><div class="compare-rate-row"><span>Fuel (${formatNumber(quote.fuelRate * 100)}%)</span><strong>${formatMoney(quote.fuel, currency)}</strong></div><div class="compare-rate-row compare-total"><span>Total per shipment</span><strong>${formatMoney(quote.total, currency)}</strong></div>`;
  } else if (source === "MAERSK_AIR") {
    rates = `<div class="compare-rate-row"><span>Pre-carriage</span><strong>${formatMoney(quote.pre.total, currency)}</strong></div><div class="compare-rate-row"><span>Air port to air port (fuel included)</span><strong>${formatMoney(quote.main.total, currency)}</strong></div><div class="compare-rate-row"><span>On-carriage</span><strong>${formatMoney(quote.on.total, currency)}</strong></div><div class="compare-rate-row compare-total"><span>Total charges</span><strong>${formatMoney(quote.total, currency)}</strong></div>`;
  } else if (source === "MAERSK_OCEAN") {
    rates = `<div class="compare-rate-row"><span>Pre-carriage</span><strong>${formatMoney(quote.pre.total, currency)}</strong></div><div class="compare-rate-row"><span>Port to port</span><strong>${formatMoney(quote.main.total, currency)}</strong></div><div class="compare-rate-row"><span>On-carriage</span><strong>${formatMoney(quote.on.total, currency)}</strong></div><div class="compare-rate-row compare-total"><span>Total charges · all legs</span><strong>${formatMoney(quote.total, currency)}</strong></div>`;
  } else {
    rates = `<div class="compare-rate-row"><span>Total per consignment</span><strong>${formatMoney(quote.total, currency)}</strong></div>`;
  }
  const service = lane.service ? `<span class="compare-lane-service">${escapeHtml(lane.service)}</span>` : "";
  return `<article class="compare-lane"><header><div><small>LANE ${escapeHtml(lane.id || lane.laneKey || "")}</small><strong>${escapeHtml(origin)} → ${escapeHtml(destination)}</strong></div>${service}</header>${locationDetails}${weight}<div class="compare-rates">${rates}</div></article>`;
}

function calculationRouteLabel(source, request) {
  if (request.from_zone || request.to_zone) {
    return `Zone ${request.from_zone || "—"} → ${request.to_zone || "—"}`;
  }
  const origin = source === "DSV" || source === "MAERSK_OCEAN"
    ? `${request.from_country} ${request.from_postal}`
    : request.from_country;
  const destination = source === "DSV" || source === "MAERSK_OCEAN"
    ? `${request.to_country} ${request.to_postal}`
    : request.to_country;
  return `${origin} → ${destination}`;
}

function renderCompareProvider(source, calculations, includeAllOptions = false) {
  const providerName = { TNT: "TNT / FedEx", DHL: "DHL Express", DSV: "DSV Road", MAERSK_AIR: "Maersk AIR", MAERSK_OCEAN: "Maersk Sea" }[source];
  const resultLabel = source === "MAERSK_OCEAN" ? "route" : "lane";
  const laneCount = calculations.reduce((total, calculation) => total + (includeAllOptions ? (calculation.payload.lanes?.length ?? 0) : Math.min(1, calculation.payload.lanes?.length ?? 0)), 0);
  const calculationCards = calculations.map((calculation, index) => {
    const route = calculation.request;
    const lanes = calculation.payload.lanes ?? [];
    return `<section class="compare-calculation"><h4><span>Calculation ${index + 1}</span><strong>${escapeHtml(calculationRouteLabel(source, route))}</strong></h4>${(includeAllOptions ? lanes : lanes.slice(0, 1)).map((lane) => renderCompareLane(lane, source)).join("")}</section>`;
  }).join("");
  const optionButton = `<button class="show-options-button" type="button" data-show-all="${source}" aria-pressed="${includeAllOptions}">${includeAllOptions ? `Show one ${resultLabel}` : `Show all ${resultLabel}s`}</button>`;
  return `<section class="compare-provider" data-provider="${source}"><header class="compare-provider-heading"><h3>${providerName}</h3><span>${laneCount} ${resultLabel}${laneCount === 1 ? "" : "s"} · ${calculations.length} calculation${calculations.length === 1 ? "" : "s"}</span>${optionButton}</header>${calculationCards}</section>`;
}

function renderCachedResults() {
  const providerOrder = ["TNT", "DHL", "MAERSK_AIR", "MAERSK_OCEAN", "DSV"];
  const savedProviders = providerOrder.filter((source) => comparisonResults.get(source)?.length);
  const providers = isCompareMode ? savedProviders : savedProviders.filter((source) => source === activeSource);
  results.classList.toggle("is-compare-view", isCompareMode);
  compareButton.disabled = savedProviders.length === 0;
  compareButton.setAttribute("aria-pressed", String(isCompareMode));
  compareButton.textContent = isCompareMode ? "Back to lane" : "Compare";
  if (!providers.length) {
    const providerName = { TNT: "TNT / FedEx", DHL: "DHL Express", DSV: "DSV Road", MAERSK_AIR: "Maersk AIR", MAERSK_OCEAN: "Maersk Sea" }[activeSource];
    const intro = savedProviders.length
      ? `No ${providerName} result yet. Calculate this lane or compare saved results.`
      : activeSource === "TNT"
        ? "Calculate a route to compare TNT, DHL, and DSV results."
        : activeSource === "DHL" ? "Import a DHL Express workbook to search."
          : activeSource === "MAERSK_OCEAN" ? "Import a Maersk Ocean workbook to calculate LCL or FCL charges."
            : "Import a monthly workbook to start searching.";
    resultCount.textContent = "";
    results.innerHTML = `<div class="empty-state"><span class="empty-mark" aria-hidden="true">↗</span><p>${intro}</p></div>`;
    return;
  }
  const displayedCalculationCount = providers.length;
  const displayedLaneCount = providers.reduce((total, source) => {
    const calculations = comparisonResults.get(source);
    return total + calculations.reduce((count, calculation) => {
      const countInCalculation = calculation.payload.lanes?.length ?? 0;
      return count + (showAllOptions ? countInCalculation : Math.min(1, countInCalculation));
    }, 0);
  }, 0);
  resultCount.textContent = `${displayedLaneCount.toLocaleString()} lane${displayedLaneCount === 1 ? "" : "s"} · ${displayedCalculationCount} calculation${displayedCalculationCount === 1 ? "" : "s"}`;
  const compareHeading = isCompareMode
    ? `<header class="compare-view-heading"><h3>COMPARE</h3><span>${providers.length} calculated carrier${providers.length === 1 ? "" : "s"}</span></header>`
    : "";
  if (isCompareMode) {
    const providerSections = providers.map((source) => {
      const calculations = comparisonResults.get(source);
      if (!calculations.length) return "";
      return renderCompareProvider(source, calculations, showAllOptions);
    }).join("");
    results.innerHTML = `${compareHeading}<div class="compare-provider-grid">${providerSections || '<div class="empty-state"><p>No previous calculations yet.</p></div>'}</div>`;
    return;
  }
  const providerContent = providers.map((source) => {
    const calculations = comparisonResults.get(source);
    const laneCount = calculations.reduce((total, calculation) => total + (showAllOptions ? (calculation.payload.lanes?.length ?? 0) : Math.min(1, calculation.payload.lanes?.length ?? 0)), 0);
    const providerName = { TNT: "TNT / FedEx", DHL: "DHL Express", DSV: "DSV Road", MAERSK_AIR: "Maersk AIR", MAERSK_OCEAN: "Maersk Sea" }[source];
    const resultLabel = source === "MAERSK_OCEAN" ? "route" : "lane";
    const items = calculations.map((calculation, index) => {
      const request = calculation.request;
      const service = request.service ? ` · ${request.service}` : "";
      return `<div class="provider-calculation"><h4 class="provider-calculation-route"><span>Calculation ${index + 1}</span><span>${escapeHtml(calculationRouteLabel(source, request))}${escapeHtml(service)}</span></h4>${renderResults(calculation.payload, source, showAllOptions)}</div>`;
    }).join("");
    const optionButton = `<button class="show-options-button" type="button" data-show-all="${source}" aria-pressed="${showAllOptions}">${showAllOptions ? `Show one ${resultLabel}` : `Show all ${resultLabel}s`}</button>`;
    return `<section class="provider-results" data-provider="${source}"><header class="provider-results-heading"><h3>${providerName}</h3><span>${laneCount.toLocaleString()} ${resultLabel}${laneCount === 1 ? "" : "s"} · ${calculations.length} calculation${calculations.length === 1 ? "" : "s"}</span>${optionButton}</header>${items || '<div class="empty-state provider-empty"><p>No previous calculations yet.</p></div>'}</section>`;
  }).join("");
  results.innerHTML = compareHeading + providerContent;
}

results.addEventListener("click", (event) => {
  const button = event.target.closest("[data-show-all]");
  if (!button) return;
  showAllOptions = button.getAttribute("aria-pressed") !== "true";
  renderCachedResults();
});

compareButton.addEventListener("click", () => {
  if (!comparisonResults.size) return;
  isCompareMode = !isCompareMode;
  renderCachedResults();
});

monthSelect.addEventListener("change", async () => {
  try {
    await loadMonths(monthSelect.value);
  } catch (error) {
    setNotice(error.message, "error");
  }
});

uploadMonth.addEventListener("change", updateArchivePath);
workbookFile.addEventListener("change", () => {
  const file = workbookFile.files?.[0];
  const usesXlsb = ["TNT", "MAERSK_AIR", "MAERSK_OCEAN"].includes(activeSource);
  fileName.textContent = file?.name || `Choose a ${usesXlsb ? ".xlsb" : ".xlsx"} file`;
  uploadButton.disabled = !file;
});

document.querySelector("#swap-button").addEventListener("click", () => {
  const fromCountry = document.querySelector("#from-country");
  const fromPostal = document.querySelector("#from-postal");
  const toCountry = document.querySelector("#to-country");
  const toPostal = document.querySelector("#to-postal");
  [fromCountry.value, toCountry.value] = [toCountry.value, fromCountry.value];
  [fromPostal.value, toPostal.value] = [toPostal.value, fromPostal.value];
  updateFlowEndpoints();
});

document.querySelector("#from-country").addEventListener("input", () => updateFlowEndpoints(false));
document.querySelector("#to-country").addEventListener("input", () => updateFlowEndpoints(false));
fromZoneInput.addEventListener("input", () => {
  updateFlowEndpoints(true);
});
toZoneInput.addEventListener("input", () => {
  updateFlowEndpoints(true);
});
zoneModeButton.addEventListener("click", () => setZoneSearchMode(true));
routeModeButton.addEventListener("click", () => setZoneSearchMode(false));
zoneSearchButton.addEventListener("click", () => {
  updateSearchFieldRequirements(true);
  if (!searchForm.checkValidity()) {
    searchForm.reportValidity();
    return;
  }
  zoneSearchRequested = true;
  searchForm.requestSubmit(searchButton);
});
for (const zoneInput of [fromZoneInput, toZoneInput]) {
  zoneInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      zoneSearchButton.click();
    }
  });
}
searchButton.addEventListener("click", () => updateSearchFieldRequirements(false));

uploadButton.addEventListener("click", async () => {
  const file = workbookFile.files?.[0];
  const month = uploadMonth.value;
  const usesXlsb = ["TNT", "MAERSK_AIR", "MAERSK_OCEAN"].includes(activeSource);
  const extension = usesXlsb ? ".xlsb" : ".xlsx";
  if (!file || !month) {
    setNotice(`Choose a month and a ${extension} workbook first.`, "error");
    return;
  }
  if (!file.name.toLowerCase().endsWith(extension)) {
    setNotice(`${activeSource} imports require a ${extension} workbook.`, "error");
    return;
  }
  if (file.size > 20 * 1024 * 1024) {
    setNotice("This file exceeds the 20 MB limit.", "error");
    return;
  }
  const existing = [...monthSelect.options].some((option) => option.value === month);
  if (existing && !window.confirm(`Replace the saved ${month} lane file? The previous upload for this month will be overwritten.`)) return;

  uploadButton.disabled = true;
  setNotice("Reading workbook and saving this month's snapshot…");
  try {
    const usesXlsb = ["TNT", "MAERSK_AIR", "MAERSK_OCEAN"].includes(activeSource);
    const contentType = usesXlsb
      ? "application/vnd.ms-excel.sheet.binary.macroEnabled.12"
      : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    const response = await fetch(`/api/import?source=${activeSource}&month=${encodeURIComponent(month)}`, {
      method: "POST",
      headers: { "Content-Type": contentType, "X-File-Name": encodeURIComponent(file.name) },
      body: file,
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Import failed.");
    await loadMonths(month);
    workbookFile.value = "";
    fileName.textContent = `Choose a ${extension} file`;
    setNotice(`${payload.laneCount.toLocaleString()} ${activeSource} lanes saved for ${month}.`, "success");
    renderCachedResults();
  } catch (error) {
    setNotice(error.message, "error");
  } finally {
    uploadButton.disabled = !workbookFile.files?.length;
  }
});

searchForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!monthSelect.value) return;
  const calculationSource = activeSource;
  const form = new FormData(searchForm);
  const isMaerskFcl = calculationSource === "MAERSK_OCEAN" && tntService.value === "FCL";
  const isZoneSearch = zoneSearchRequested;
  zoneSearchRequested = false;
  updateSearchFieldRequirements(isZoneSearch);
  const fromZone = fromZoneInput.value.trim().toUpperCase();
  const toZone = toZoneInput.value.trim().toUpperCase();
  if (isZoneSearch && !(fromZone && toZone)) {
    calculationProgress.dataset.source = calculationSource;
    calculationProgress.classList.add("has-error");
    calculationProgress.hidden = false;
    calculationProgress.innerHTML = "<p>Enter both a From Zone and a To Zone.</p>";
    return;
  }
  if (!isZoneSearch && !searchForm.checkValidity()) {
    searchForm.reportValidity();
    return;
  }
  const values = {
    source: calculationSource,
    month: monthSelect.value,
  };
  if (isZoneSearch) {
    values.from_zone = fromZone;
    values.to_zone = toZone;
  } else {
    values.from_country = form.get("from_country").trim().toUpperCase();
    values.to_country = form.get("to_country").trim().toUpperCase();
  }
  if (!isMaerskFcl) {
    values.cargo_weight = form.get("cargo_weight");
    values.volumetric_weight = form.get("volumetric_weight");
  }
  if (!isZoneSearch && ["DSV", "MAERSK_AIR", "MAERSK_OCEAN"].includes(calculationSource)) {
    values.from_postal = form.get("from_postal").trim();
    values.to_postal = form.get("to_postal").trim();
  }
  if (calculationSource === "TNT" || calculationSource === "DHL" || calculationSource === "MAERSK_AIR" || calculationSource === "MAERSK_OCEAN") {
    values.service = tntService.value;
    if (calculationSource === "MAERSK_OCEAN") {
      if (isMaerskFcl) values.equipment_type = maerskEquipment.value;
    }
  } else {
    values.loading_meter = form.get("loading_meter");
    values.include_inactive = document.querySelector("#include-inactive").checked ? "true" : "false";
    if (!isZoneSearch) {
      values.from_postal = form.get("from_postal").trim();
      values.to_postal = form.get("to_postal").trim();
    }
  }
  const query = new URLSearchParams(values);
  const calculationId = ++calculationGeneration;
  activeCalculationController?.abort();
  const controller = new AbortController();
  activeCalculationController = controller;
  const animationStartedAt = performance.now();
  let calculationSucceeded = false;
  let calculationPayload;
  let calculationError = "";
  updateFlowEndpoints(isZoneSearch);
  searchButton.disabled = true;
  zoneSearchButton.disabled = true;
  if (isZoneSearch) zoneSearchButton.textContent = "Searching…";
  else searchButton.textContent = "Calculating…";
  supplyFlow.classList.add("is-calculating");
  calculationProgress.dataset.source = calculationSource;
  calculationProgress.classList.remove("has-error");
  calculationProgress.hidden = false;
  calculationProgress.innerHTML = `<div class="calculation-state" role="status">
    <div class="result-route-scene" aria-hidden="true">
      <div class="result-stop result-origin"><span class="result-stop-icon"></span><small>ORIGIN</small><strong>${escapeHtml(values.from_zone || values.from_country)}</strong></div>
      <div class="result-road"><span></span></div>
      <div class="result-stop result-destination"><span class="result-stop-icon"></span><small>DESTINATION</small><strong>${escapeHtml(values.to_zone || values.to_country)}</strong></div>
      <span class="result-truck">
        <svg class="aircraft-icon" viewBox="0 0 96 48">
          <path class="plane-shadow" d="M92 24 55 31 39 45 32 45 36 32 14 38 10 43 5 43 6 34 1 24 6 14 5 5 10 5 14 10 36 16 32 3 39 3 55 17Z" transform="translate(0 2)"/>
          <path class="plane-body" d="M92 24 55 31 39 45 32 45 36 32 14 38 10 43 5 43 6 34 1 24 6 14 5 5 10 5 14 10 36 16 32 3 39 3 55 17Z"/>
          <path class="plane-wing-detail" d="m35 18 20 6-20 6M16 21l17 3-17 3"/>
          <path class="plane-cockpit" d="m75 22 9 2-9 2z"/>
        </svg>
        <svg class="container-ship-icon" viewBox="0 0 128 64">
          <path class="ship-wake" d="M2 54c7-4 14 4 21 0s14 4 21 0 14 4 21 0 14 4 21 0 14 4 21 0 14 4 19 0"/>
          <rect class="ship-container container-coral" x="25" y="23" width="23" height="17" rx="1"/>
          <rect class="ship-container container-gold" x="50" y="23" width="23" height="17" rx="1"/>
          <rect class="ship-container container-teal" x="75" y="23" width="23" height="17" rx="1"/>
          <rect class="ship-container container-blue" x="37" y="5" width="23" height="17" rx="1"/>
          <rect class="ship-container container-violet" x="62" y="5" width="23" height="17" rx="1"/>
          <rect class="ship-container container-orange" x="87" y="5" width="18" height="17" rx="1"/>
          <path class="container-ribs" d="M30 25v13m5-13v13m5-13v13m15-13v13m5-13v13m5-13v13m15-13v13m5-13v13m5-13v13M42 7v13m5-13v13m5-13v13m15-13v13m5-13v13m5-13v13m15-13v13m5-13v13"/>
          <path class="ship-hull" d="M8 41h114l-11 14H24Q14 52 8 41Z"/>
          <path class="ship-hull-stripe" d="M17 47h101l-5 6H22Z"/>
          <path class="ship-bridge" d="M105 24h12v17h-17V31Z"/>
          <path class="ship-windows" d="M106 28h3v3h-3zm5 0h3v3h-3zm-5 5h3v3h-3zm5 0h3v3h-3z"/>
          <path class="ship-water" d="M4 59h119"/>
        </svg>
        <i></i><b></b><em></em>
      </span>
    </div>
    <div class="calculation-message"><span class="calculation-pulse" aria-hidden="true"></span><p>Checking lanes and calculating shipment cost…</p></div>
  </div>`;
  try {
    const response = await fetch(`/api/search?${query}`, { signal: controller.signal });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Search failed.");
    calculationPayload = payload;
    calculationSucceeded = true;
  } catch (error) {
    calculationError = error.message;
  } finally {
    if (calculationId !== calculationGeneration) return;
    const animationTimeRemaining = Math.max(0, 3000 - (performance.now() - animationStartedAt));
    if (animationTimeRemaining) await new Promise((resolve) => window.setTimeout(resolve, animationTimeRemaining));
    if (calculationId !== calculationGeneration) return;
    if (calculationSucceeded && calculationPayload.lanes?.length) {
      const newCalculation = { payload: calculationPayload, request: values };
      comparisonResults.set(calculationSource, [newCalculation]);
      showAllOptions = false;
      renderCachedResults();
      calculationProgress.hidden = true;
    } else if (calculationSucceeded) {
      comparisonResults.clear();
      isCompareMode = false;
      showAllOptions = false;
      renderCachedResults();
      results.replaceChildren();
      calculationProgress.classList.add("has-error");
      calculationProgress.innerHTML = "<p>No matching lane was found; there is no result to compare.</p>";
    } else {
      calculationProgress.classList.add("has-error");
      calculationProgress.innerHTML = `<p>${escapeHtml(calculationError)}</p>`;
    }
    supplyFlow.classList.remove("is-calculating");
    activeCalculationController = null;
    searchButton.innerHTML = 'Calculate cost <span aria-hidden="true">→</span>';
    searchButton.disabled = !monthSelect.value;
    zoneSearchButton.innerHTML = 'Search by zone <span aria-hidden="true">→</span>';
    zoneSearchButton.disabled = !monthSelect.value;
  }
});

refreshButton.addEventListener("click", () => {
  calculationGeneration += 1;
  activeCalculationController?.abort();
  activeCalculationController = null;
  comparisonResults.clear();
  isCompareMode = false;
  showAllOptions = false;
  searchForm.reset();
  zoneSearchRequested = false;
  updateSearchFieldRequirements(isZoneSearchMode);
  calculationProgress.hidden = true;
  calculationProgress.classList.remove("has-error");
  calculationProgress.replaceChildren();
  supplyFlow.classList.remove("is-calculating");
  renderCachedResults();
  updateFlowEndpoints();
  searchButton.disabled = !monthSelect.value;
});

const now = new Date();
uploadMonth.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
loadFuelRates();
selectSource(activeSource);