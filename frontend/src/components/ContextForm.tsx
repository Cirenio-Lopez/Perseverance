export function ContextForm({
  extraContext,
  promptContext,
  onChange,
  onLaunch,
  launching,
  canLaunch,
  error,
}: {
  extraContext: string;
  promptContext: string;
  onChange: (field: "extraContext" | "promptContext", value: string) => void;
  onLaunch: () => void;
  launching: boolean;
  canLaunch: boolean;
  error: string | null;
}) {
  return (
    <section className="step">
      <h2>3 · Add context &amp; launch</h2>
      <label className="block">
        Additional context
        <textarea
          rows={4}
          placeholder="Background, links, constraints, acceptance details…"
          value={extraContext}
          onChange={(e) => onChange("extraContext", e.target.value)}
        />
      </label>
      <label className="block">
        Free-form instructions to Claude
        <textarea
          rows={5}
          placeholder="Anything you want to tell Claude before it starts (coding standards, gotchas, where to look first)…"
          value={promptContext}
          onChange={(e) => onChange("promptContext", e.target.value)}
        />
      </label>
      {error && <p className="error">{error}</p>}
      <button className="primary" onClick={onLaunch} disabled={!canLaunch || launching}>
        {launching ? "Cloning & launching…" : "Launch session"}
      </button>
      <p className="muted">
        Claude will read the story, post a plan to Jira and print it, then stop. Approve by typing
        in the terminal to let it implement, build/test, and open a PR.
      </p>
    </section>
  );
}
