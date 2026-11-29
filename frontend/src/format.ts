// Formatting helpers. Timestamps arrive as ISO strings with +05:00; we show the
// plant's local wall-clock time by slicing the string, independent of the browser TZ.

const nf0 = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const hhmm = (iso: string | null | undefined) => (iso ? iso.slice(11, 16) : "—");
export const hhmmss = (iso: string | null | undefined) => (iso ? iso.slice(11, 19) : "—");
export const dateRu = (iso: string) => `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}`;

export const int = (v: number | null | undefined) => (v === null || v === undefined ? "—" : nf0.format(v));
export const num1 = (v: number | null | undefined) => (v === null || v === undefined ? "—" : nf1.format(v));
export const pct = (v: number | null | undefined, digits = 1) =>
  v === null || v === undefined
    ? "—"
    : `${(v * 100).toLocaleString("ru-RU", { minimumFractionDigits: digits, maximumFractionDigits: digits })} %`;
export const pct2 = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${nf2.format(v * 100)} %`);
export const minutes = (seconds: number) => `${num1(seconds / 60)} мин`;

/** Minutes since shift start for an ISO timestamp (both carry the same offset). */
export const offsetMin = (iso: string, startIso: string) => (Date.parse(iso) - Date.parse(startIso)) / 60_000;

/** Wall-clock time at the plant (UTC+05:00) for a server-side UTC timestamp. */
export const plantTime = (iso: string) => new Date(Date.parse(iso) + 5 * 3_600_000).toISOString().slice(11, 19);
