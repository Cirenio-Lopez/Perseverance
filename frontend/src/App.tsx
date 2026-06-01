import { useCallback, useEffect, useState } from "react";
import { api } from "./api/client";
import { ContextForm } from "./components/ContextForm";
import { IssuePicker } from "./components/IssuePicker";
import { RepoBranchPicker } from "./components/RepoBranchPicker";
import { SessionList } from "./components/SessionList";
import { TerminalView } from "./components/Terminal/Terminal";
import type { JiraIssueSummary, RepoChoice, SessionInfo } from "./types";

type View = "wizard" | "terminal";

export default function App() {
  const [view, setView] = useState<View>("wizard");
  const [activeId, setActiveId] = useState<string | null>(null);
  const [sessions, setSessions] = useState<SessionInfo[]>([]);

  // wizard state
  const [issue, setIssue] = useState<JiraIssueSummary | null>(null);
  const [repos, setRepos] = useState<RepoChoice[]>([]);
  const [extraContext, setExtraContext] = useState("");
  const [promptContext, setPromptContext] = useState("");
  const [launching, setLaunching] = useState(false);
  const [launchError, setLaunchError] = useState<string | null>(null);

  const refreshSessions = useCallback(async () => {
    try {
      setSessions(await api.listSessions());
    } catch {
      /* backend may be warming up */
    }
  }, []);

  useEffect(() => {
    void refreshSessions();
    const t = window.setInterval(refreshSessions, 4000);
    return () => window.clearInterval(t);
  }, [refreshSessions]);

  const resetWizard = () => {
    setIssue(null);
    setRepos([]);
    setExtraContext("");
    setPromptContext("");
    setLaunchError(null);
    setView("wizard");
    setActiveId(null);
  };

  const onChangeContext = (field: "extraContext" | "promptContext", value: string) =>
    field === "extraContext" ? setExtraContext(value) : setPromptContext(value);

  const launch = async () => {
    if (!issue || repos.length === 0) return;
    setLaunching(true);
    setLaunchError(null);
    try {
      const info = await api.createSession({
        issue_key: issue.key,
        extra_context: extraContext,
        prompt_context: promptContext,
        repos: repos.map((c) => ({
          repo_slug: c.repo.slug,
          clone_url: c.repo.clone_url || "",
          branch: c.branch,
          build_command: c.buildCommand || null,
        })),
      });
      await refreshSessions();
      setActiveId(info.session_id);
      setView("terminal");
    } catch (e) {
      setLaunchError(String(e instanceof Error ? e.message : e));
    } finally {
      setLaunching(false);
    }
  };

  const canLaunch =
    !!issue && repos.length > 0 && repos.every((c) => c.repo.clone_url);

  return (
    <div className="app">
      <header className="topbar">
        <h1>Perseverance</h1>
        <span className="tagline">Jira → Claude Code → Bitbucket PR</span>
      </header>
      <div className="body">
        <SessionList
          sessions={sessions}
          activeId={activeId}
          onOpen={(id) => {
            setActiveId(id);
            setView("terminal");
          }}
          onNew={resetWizard}
        />
        <main className="content">
          {view === "terminal" && activeId ? (
            <TerminalView key={activeId} sessionId={activeId} />
          ) : (
            <div className="wizard">
              <IssuePicker selectedKey={issue?.key} onPick={setIssue} />
              {issue && <RepoBranchPicker choices={repos} onChange={setRepos} />}
              {issue && repos.length > 0 && (
                <ContextForm
                  extraContext={extraContext}
                  promptContext={promptContext}
                  onChange={onChangeContext}
                  onLaunch={launch}
                  launching={launching}
                  canLaunch={canLaunch}
                  error={launchError}
                />
              )}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
