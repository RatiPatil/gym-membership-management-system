const range = document.querySelector("#range");
const total = document.querySelector("#revenue-total");
const caption = document.querySelector("#revenue-caption");
const columns = Array.from(document.querySelectorAll(".bar-column"));
const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const format = (paise) => currency.format(paise / 100);
let chosen = null;

function selectMonth(column) {
    if (chosen) chosen.querySelector("button").setAttribute("aria-pressed", "false");
    chosen = chosen === column ? null : column;
    if (chosen) {
        chosen.querySelector("button").setAttribute("aria-pressed", "true");
        total.textContent = format(Number(chosen.dataset.amount));
        caption.textContent = chosen.dataset.month;
    } else {
        const visible = columns.filter((item) => !item.hidden);
        total.textContent = format(visible.reduce((sum, item) => sum + Number(item.dataset.amount), 0));
        caption.textContent = range.selectedOptions[0].textContent;
    }
}

function updateChart() {
    const visible = columns.slice(-Number(range.value));
    const peak = Math.max(1, ...visible.map((column) => Number(column.dataset.amount)));
    for (const column of columns) {
        column.hidden = !visible.includes(column);
        column.querySelector(".bar").style.setProperty("--height", `${100 * Number(column.dataset.amount) / peak}%`);
    }
    selectMonth(null);
}

for (const column of columns) {
    column.querySelector("button").addEventListener("click", () => selectMonth(column));
}
range.addEventListener("change", updateChart);
range.hidden = false;
updateChart();
