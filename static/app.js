const couponGrid = document.getElementById("coupon-grid");
const statusFilter = document.getElementById("status-filter");
const storeFilter = document.getElementById("store-filter");
const refreshButton = document.getElementById("refresh-btn");
const lastRefreshLabel = document.getElementById("last-refresh");
const couponTemplate = document.getElementById("coupon-template");

let couponPayload = [];

statusFilter.addEventListener("change", () => renderCoupons(couponPayload));
storeFilter.addEventListener("change", () => renderCoupons(couponPayload));
refreshButton.addEventListener("click", () => loadCoupons(true));

function relativeTime(iso) {
  if (!iso) return "kein Datum";
  const delta = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (delta < 60) return `${delta} s ago`;
  if (delta < 3600) return `${Math.floor(delta / 60)} min ago`;
  if (delta < 86400) return `${Math.floor(delta / 3600)} h ago`;
  return `${Math.floor(delta / 86400)} d ago`;
}

async function loadCoupons(force = false) {
  couponGrid.innerHTML = "<p class='metadata'>Lädt...</p>";
  try {
    const url = new URL("/api/coupons", window.location.origin);
    if (force) url.searchParams.append("refresh", "1");
    const response = await fetch(url);
    const { coupons, last_fetch } = await response.json();
    couponPayload = coupons;
    lastRefreshLabel.textContent = last_fetch
      ? `Letzter Abruf: ${new Date(last_fetch).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })}`
      : "Noch kein Abruf";
    populateStoreFilter(coupons);
    renderCoupons(coupons);
  } catch (error) {
    couponGrid.innerHTML = `
      <p class='metadata'>Fehler beim Laden der Coupons. Schau in die Konsole.</p>
    `;
    console.error(error);
  }
}

function populateStoreFilter(coupons) {
  const stores = new Set(["all", ...coupons.map((c) => c.store || "Sonstige")]);
  const previous = storeFilter.value || "all";
  storeFilter.innerHTML = "";
  stores.forEach((store) => {
    const option = document.createElement("option");
    option.value = store;
    option.textContent = store === "all" ? "Alle" : store;
    storeFilter.appendChild(option);
  });
  if ([...stores].includes(previous)) {
    storeFilter.value = previous;
  }
}

function renderCoupons(coupons) {
  const selectedStatus = statusFilter.value;
  const selectedStore = storeFilter.value;
  const filtered = coupons.filter((coupon) => {
    const matchesStatus = selectedStatus === "all" || coupon.status === selectedStatus;
    const matchesStore = selectedStore === "all" || coupon.store === selectedStore;
    return matchesStatus && matchesStore;
  });

  if (!filtered.length) {
    couponGrid.innerHTML = "<p class='metadata'>Keine Coupons für die gewählte Filterkombination.</p>";
    return;
  }

  couponGrid.innerHTML = "";
  filtered.forEach((coupon) => {
    const clone = couponTemplate.content.cloneNode(true);
    clone.getElementById("code").textContent = coupon.code || "Kein Code";
    clone.getElementById("discount").textContent = `${coupon.discount || "Rabatt"} · ${coupon.min_order ? `ab ${coupon.min_order.toFixed(0)} €` : "kein Mindestwert"}`;
    clone.getElementById("notes").textContent = coupon.notes || "Keine Notiz";
    clone.getElementById("expires").textContent = coupon.expires_on || "unbekannt";
    clone.getElementById("store-label").textContent = coupon.store || "Sonstige";
    clone.getElementById("store-label").className = `tag ${coupon.store || "Sonstige"}`;
    clone.getElementById("toggle-status").textContent = coupon.status === "new" ? "Als genutzt markieren" : "Als neu markieren";
    clone.getElementById("toggle-status").addEventListener("click", () => toggleStatus(coupon.code));
    clone.getElementById("discount").classList.add("metadata");
    const footerMetadata = clone.querySelector("footer p:last-child");
    if (footerMetadata) {
      footerMetadata.textContent = coupon.subject || "Newsletter";
    }
    couponGrid.appendChild(clone);
  });
}

async function toggleStatus(code) {
  try {
    await fetch(`/api/coupons/${encodeURIComponent(code)}/toggle`, {
      method: "POST",
    });
    loadCoupons();
  } catch (error) {
    console.error(error);
  }
}

loadCoupons();
