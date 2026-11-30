const paths: Record<string, string> = {
  grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  shift: "M3 6h18 M3 12h18 M3 18h11 M7 4v4 M15 10v4 M11 16v4",
  live: "M2 12h5l3-7 4 14 3-7h5",
  dispatch: "M3 5h6v6H3z M15 13h6v6h-6z M6 11v5h9 M18 13V8H9",
  chart: "M3 3v18h18 M8 16v-5 M13 16V6 M18 16v-7",
  box: "M3 7l9-4 9 4v10l-9 4-9-4z M3 7l9 4 9-4 M12 11v10 M7.5 5L17 9",
  tool: "M4 8l4-4h8l4 4v8l-4 4H8l-4-4z M9 9h6v6H9z",
  upload: "M12 16V3 M7 8l5-5 5 5 M4 15v5h16v-5",
  audit: "M5 3h14v18H5z M8 8h8 M8 12h8 M8 16h5",
  pilot: "M3 21V9l6 3V8l6 3V4h4l2 17z M7 17h1 M12 17h1 M17 17h1",
  logout: "M9 21H4V3h5 M8 12h13 M17 8l4 4-4 4",
  menu: "M3 6h18 M3 12h18 M3 18h18",
};

export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]} /></svg>;
}
