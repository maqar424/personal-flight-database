import { useEffect, useState } from "react";

const MESSAGES = {
  checking: "Checking the database …",
  ok: "The database is connected.",
  failed: "The database does not answer.",
};

export function App() {
  const [status, setStatus] = useState<keyof typeof MESSAGES>("checking");

  useEffect(() => {
    fetch("/api/health").then(
      (response) => setStatus(response.ok ? "ok" : "failed"),
      () => setStatus("failed"),
    );
  }, []);

  return (
    <main>
      <h1>Flight log</h1>
      <p role="status">{MESSAGES[status]}</p>
    </main>
  );
}
