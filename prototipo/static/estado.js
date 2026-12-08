const indicator = document.querySelector("[data-status-url]");
const summary = document.querySelector("[data-summary-url]");
if (summary) {
    async function updateSummary() {
        try {
            const response = await fetch(summary.dataset.summaryUrl);
            if (response.ok) {
                const result = await response.json();
                if (result.error) {
                    summary.textContent = result.error + " Actualiza la página para reintentar.";
                    return;
                }
                if (result.summary) {
                    summary.textContent = result.summary;
                    return;
                }
            }
        } catch { /* Retry when the local app is available again. */ }
        window.setTimeout(updateSummary, 2000);
    }
    window.setTimeout(updateSummary, 1500);
}

if (indicator) {
    async function refreshStatus() {
        try {
            const response = await fetch(indicator.dataset.statusUrl);
            if (response.ok) {
                const { status } = await response.json();
                if (status === "running") {
                    indicator.textContent = "Transcribiendo con IA local…";
                } else if (status !== "queued") {
                    window.location.reload();
                    return;
                }
            }
        } catch {
            indicator.textContent = "Reconectando con Segunda Memoria…";
        }
        window.setTimeout(refreshStatus, 1250);
    }
    window.setTimeout(refreshStatus, 1250);
}
