import { useRef, useState } from "react";

export interface PickedFile {
  path: string; // relative path, e.g. "advanced/states.csv"
  file: File;
}

async function walk(entry: FileSystemEntry, out: PickedFile[]): Promise<void> {
  if (entry.isFile) {
    const file = await new Promise<File>((ok, err) => (entry as FileSystemFileEntry).file(ok, err));
    out.push({ path: entry.fullPath.replace(/^\//, ""), file });
  } else if (entry.isDirectory) {
    const reader = (entry as FileSystemDirectoryEntry).createReader();
    // readEntries returns results in batches until it yields an empty array.
    for (;;) {
      const batch = await new Promise<FileSystemEntry[]>((ok, err) => reader.readEntries(ok, err));
      if (!batch.length) break;
      for (const child of batch) await walk(child, out);
    }
  }
}

const onlyCsv = (files: PickedFile[]) => files.filter((f) => f.path.toLowerCase().endsWith(".csv"));

/** Drop files or whole folders (e.g. basic/S01 and advanced at once), or pick them with buttons. */
export function DropZone({ onFiles }: { onFiles: (files: PickedFile[], skipped: number) => void }) {
  const [over, setOver] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const dirInput = useRef<HTMLInputElement>(null);

  const emit = (all: PickedFile[]) => {
    const csv = onlyCsv(all);
    onFiles(csv, all.length - csv.length);
  };

  const onDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    setOver(false);
    const out: PickedFile[] = [];
    // Entries must be taken synchronously, before the first await.
    const entries = Array.from(e.dataTransfer.items ?? [])
      .map((i) => i.webkitGetAsEntry())
      .filter((x): x is FileSystemEntry => x !== null);
    const plain = Array.from(e.dataTransfer.files);
    if (entries.length) {
      for (const entry of entries) await walk(entry, out);
    } else {
      for (const f of plain) out.push({ path: f.name, file: f });
    }
    emit(out);
  };

  const fromInput = (list: FileList | null) => {
    if (!list) return;
    emit(Array.from(list).map((f) => ({
      path: (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name,
      file: f,
    })));
  };

  return (
    <div
      className={`dropzone ${over ? "is-over" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => void onDrop(e)}
      data-tour="dropzone"
    >
      <div className="dropzone__icon" aria-hidden>⇪</div>
      <div><b>Перетащите CSV-файлы или целые папки</b> (например, <code>basic/S01</code> и <code>advanced</code> вместе)</div>
      <div className="muted small">
        Таблица определяется по имени файла: shifts, planned_breaks, states, messages, notes, cycles, quality
      </div>
      <div className="actions">
        <button type="button" className="btn" onClick={() => fileInput.current?.click()}>Выбрать файлы</button>
        <button type="button" className="btn" onClick={() => dirInput.current?.click()}>Выбрать папку</button>
      </div>
      <input ref={fileInput} type="file" accept=".csv,text/csv" multiple hidden aria-label="Выбрать CSV-файлы"
             onChange={(e) => { fromInput(e.target.files); e.target.value = ""; }} />
      <input ref={dirInput} type="file" multiple hidden aria-label="Выбрать папку"
             {...{ webkitdirectory: "", directory: "" }}
             onChange={(e) => { fromInput(e.target.files); e.target.value = ""; }} />
    </div>
  );
}
