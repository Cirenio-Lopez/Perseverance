import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Branch, Repo, RepoChoice } from "../types";

export function RepoBranchPicker({
  choices,
  onChange,
}: {
  choices: RepoChoice[];
  onChange: (choices: RepoChoice[]) => void;
}) {
  const [query, setQuery] = useState("");
  const [repos, setRepos] = useState<Repo[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [branches, setBranches] = useState<Record<string, Branch[]>>({});

  const search = async () => {
    setLoading(true);
    setError(null);
    try {
      setRepos(await api.listRepos(query || undefined));
    } catch (e) {
      setError(String(e instanceof Error ? e.message : e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void search();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const isSelected = (slug: string) => choices.some((c) => c.repo.slug === slug);

  const toggle = async (repo: Repo) => {
    if (isSelected(repo.slug)) {
      onChange(choices.filter((c) => c.repo.slug !== repo.slug));
      return;
    }
    let suggested = "develop";
    try {
      const bl = await api.listBranches(repo.slug);
      setBranches((b) => ({ ...b, [repo.slug]: bl.branches }));
      suggested = bl.suggested || bl.branches[0]?.name || "develop";
    } catch (e) {
      setError(String(e instanceof Error ? e.message : e));
    }
    onChange([...choices, { repo, branch: suggested, buildCommand: "" }]);
  };

  const update = (slug: string, patch: Partial<RepoChoice>) =>
    onChange(choices.map((c) => (c.repo.slug === slug ? { ...c, ...patch } : c)));

  return (
    <section className="step">
      <h2>2 · Select Bitbucket repos &amp; branches</h2>
      <p className="muted">Include the target repo and any dependency repos that need changes.</p>
      <div className="row">
        <input
          className="grow"
          placeholder="Filter repositories…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && search()}
        />
        <button onClick={search} disabled={loading}>
          {loading ? "Loading…" : "Search"}
        </button>
      </div>
      {error && <p className="error">{error}</p>}

      <div className="two-col">
        <ul className="list">
          {repos.map((repo) => (
            <li
              key={repo.slug}
              className={isSelected(repo.slug) ? "selected" : ""}
              onClick={() => toggle(repo)}
            >
              <input type="checkbox" readOnly checked={isSelected(repo.slug)} />
              <span className="key">{repo.slug}</span>
              {!repo.clone_url && <span className="badge warn">no clone url</span>}
            </li>
          ))}
          {!loading && repos.length === 0 && <li className="muted">No repositories found.</li>}
        </ul>

        <div className="selected-repos">
          <h3>Selected ({choices.length})</h3>
          {choices.length === 0 && <p className="muted">Pick one or more repos.</p>}
          {choices.map((c) => (
            <div className="repo-config" key={c.repo.slug}>
              <div className="repo-config-head">
                <strong>{c.repo.slug}</strong>
                <button className="link" onClick={() => toggle(c.repo)}>
                  remove
                </button>
              </div>
              <label>
                branch
                <select
                  value={c.branch}
                  onChange={(e) => update(c.repo.slug, { branch: e.target.value })}
                >
                  {(branches[c.repo.slug] || [{ name: c.branch, is_default: false }]).map((b) => (
                    <option key={b.name} value={b.name}>
                      {b.name}
                      {b.is_default ? " (default)" : ""}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                build/test command (optional)
                <input
                  placeholder="e.g. mvn -q verify"
                  value={c.buildCommand}
                  onChange={(e) => update(c.repo.slug, { buildCommand: e.target.value })}
                />
              </label>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
