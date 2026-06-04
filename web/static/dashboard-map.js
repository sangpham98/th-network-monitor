(() => {
  const mapElement = document.getElementById("dashboard-map");
  const summaryElement = document.getElementById("dashboard-map-summary");
  if (!mapElement) return;

  const colors = {
    DOWN: "#ef4444",
    UP: "#22c55e",
    WAN_DOWN: "#f59e0b",
    TUNNEL_DOWN: "#8b5cf6",
    UNKNOWN: "#94a3b8",
  };

  const escapeHtml = (value) => String(value ?? "-").replace(/[&<>'"]/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    "'": "&#39;",
    '"': "&quot;",
  }[char]));

  const setSummary = (text) => {
    if (summaryElement) summaryElement.textContent = text;
  };

  if (!window.L) {
    mapElement.classList.add("dashboard-map-error");
    mapElement.textContent = "Không tải được thư viện bản đồ.";
    setSummary("Map library lỗi");
    return;
  }

  const map = L.map(mapElement, { scrollWheelZoom: false }).setView([16.0, 106.0], 5);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);

  const endpoint = mapElement.dataset.mapUrl || "/api/dashboard-map";

  fetch(endpoint, { headers: { Accept: "application/json" } })
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    })
    .then((payload) => {
      const stores = payload.stores || [];
      const counts = payload.counts || {};
      setSummary(
        `Đã map ${counts.mapped || 0} CH; chờ geocode ${counts.pending_geocode || 0}; lỗi ${counts.failed_geocode || 0}; thiếu địa chỉ ${counts.missing_address || 0}`
      );

      if (!stores.length) {
        mapElement.classList.add("dashboard-map-empty");
        return;
      }

      const bounds = [];
      stores.forEach((store) => {
        const status = store.overall_status || "UNKNOWN";
        const color = colors[status] || colors.UNKNOWN;
        const marker = L.circleMarker([store.lat, store.lng], {
          radius: 7,
          color,
          fillColor: color,
          fillOpacity: 0.82,
          weight: 2,
        }).addTo(map);
        marker.bindPopup(`
          <strong><a href="${escapeHtml(store.url)}">${escapeHtml(store.store_code)}</a></strong><br>
          Status: <b>${escapeHtml(status)}</b><br>
          PC: ${escapeHtml(store.pc_name)}<br>
          Khu vực: ${escapeHtml(store.area)}<br>
          Miền: ${escapeHtml(store.region)}<br>
          Địa chỉ: ${escapeHtml(store.address)}<br>
          Last check: ${escapeHtml(store.last_check_at)}
        `);
        bounds.push([store.lat, store.lng]);
      });

      if (bounds.length) map.fitBounds(bounds, { padding: [24, 24], maxZoom: 13 });
    })
    .catch((error) => {
      mapElement.classList.add("dashboard-map-error");
      setSummary("Không tải được dữ liệu bản đồ");
      const notice = document.createElement("div");
      notice.className = "dashboard-map-message";
      notice.textContent = `Không tải được dữ liệu bản đồ: ${error.message}`;
      mapElement.appendChild(notice);
    });
})();
