import { useState } from "react";

import { EXPORT_NAME, fetchExport } from "../data/loadStatements";
import { downloadEnded, downloadStarted } from "../tracker";

/** Release 1.0 says nothing when the export fails: the visitor sees no change at all. */
export function DownloadButton() {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function download() {
    if (busy) return;
    setBusy(true);
    setMessage("");
    downloadStarted();
    const file = await fetchExport();
    downloadEnded(file !== null);
    if (file !== null) {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(file);
      link.download = EXPORT_NAME;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      setMessage(`Download started: ${EXPORT_NAME}`);
    }
    setBusy(false);
  }

  return (
    <div className="download">
      <button type="button" data-track-id="fin.download" onClick={() => void download()}>
        Download statements (CSV)
      </button>
      <p className="download-message" aria-live="polite">
        {message}
      </p>
    </div>
  );
}
