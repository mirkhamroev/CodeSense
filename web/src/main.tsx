import React, { lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  QueryClient,
  QueryCache,
  MutationCache,
  QueryClientProvider,
  useQuery,
  useMutation,
} from "@tanstack/react-query";
import {
  GitPullRequest,
  FileDiff,
  FolderGit2,
  ArrowUpRight,
  GitBranch,
  RefreshCw,
  ChevronRight,
} from "lucide-react";
import WaveSurfer from "wavesurfer.js";
import {
  deskState,
  notifyError,
  request,
  post,
  poll,
  showReview,
  guidance,
} from "../app.js";
import "./style.css";
import { Button } from "./components/ui/button";
const Editor = lazy(() => import("./editor"));
const client = new QueryClient({
  queryCache: new QueryCache({ onError: notifyError }),
  mutationCache: new MutationCache({ onError: notifyError }),
  defaultOptions: { queries: { retry: false, staleTime: 15000 } },
});
type Repo = {
  id: string;
  repository: string | null;
  revision: string;
  status: string;
  needs_refresh?: boolean;
};
type PR = {
  number: number;
  title: string;
  author: string;
  branch: string;
  base: string;
  head: string;
  url: string;
  draft: boolean;
  state: string;
};
const read = async (path: string) => (await request("/api/" + path)).json();
function Desk({ session }: { session: ReturnType<typeof deskState> }) {
  const [mode, setMode] = useState<"pr" | "diff">("pr"),
    [chosen, choose] = useState(session.selected),
    [state, filter] = useState("open"),
    [page, paginate] = useState(1),
    [selected, select] = useState<PR | null>(null),
    [diff, edit] = useState(""),
    [phase, progress] = useState(""),
    [filePage, setFilePage] = useState(1),
    [filePath, setFilePath] = useState("");
  const repos = useQuery<Repo[]>({
    queryKey: ["repos", session.scope, session.selected],
    queryFn: () => read("repositories"),
    enabled: session.signedIn,
  });
  const items = repos.data?.filter((r) => r.status === "done") ?? [];
  const repo = items.find((r) => r.id === chosen) ?? items[0];
  useEffect(() => {
    choose(session.selected);
  }, [session.selected]);
  useEffect(() => {
    select(null);
    paginate(1);
  }, [repo?.id, state]);
  const base = "repositories/" + repo?.id + "/pull-requests";
  const prs = useQuery<{ items: PR[]; next: boolean }>({
    queryKey: ["prs", session.scope, repo?.id, state, page],
    queryFn: () => read(base + "?state=" + state + "&page=" + page),
    enabled: session.signedIn && !!repo?.repository && mode === "pr",
  });
  const preview = useQuery<{ diff?: string; file_selection?: boolean }>({
    queryKey: [
      "diff",
      session.scope,
      repo?.id,
      selected?.number,
      selected?.head,
    ],
    queryFn: () => read(base + "/" + selected!.number + "/diff"),
    enabled: !!repo && !!selected && mode === "pr",
  });
  useEffect(() => {
    setFilePage(1);
    setFilePath("");
  }, [repo?.id, selected?.number]);
  const files = useQuery<{items: {path: string; diff: string | null}[]; next: boolean}>({
    queryKey: ["pr-files", session.scope, repo?.id, selected?.number, selected?.head, filePage],
    queryFn: () => read(base + "/" + selected!.number + "/files?page=" + filePage),
    enabled: mode === "pr" && !!selected && !!preview.data?.file_selection,
  });
  const fileDiff = files.data?.items.find(file => file.path === filePath)?.diff;
  const visibleDiff = preview.data?.diff ?? fileDiff;
  const run = useMutation({
    mutationFn: async () => {
      if (!repo) throw Error("Select a repository first.");
      let id = repo.id;
      if (repo.needs_refresh && (mode === "diff" || selected?.head === repo.revision)) {
        progress("Refreshing the selected snapshot…");
        const refreshed = await poll(
          await request("/api/repositories/" + id + "/refresh", post({})),
        );
        id = refreshed.id;
      }
      if (mode === "pr" && selected) {
        if (selected.head !== repo.revision) {
          progress("Indexing PR head…");
          const q = new URLSearchParams({
            repository: repo.repository!,
            ref: selected.head,
          });
          const index = await poll(
            await request("/api/repositories/github?" + q, post({})),
          );
          id = index.id;
        }
        if (preview.data?.file_selection && fileDiff) {
          progress("Reviewing selected file…");
          return poll(await request("/api/reviews", post({repository: id, diff: fileDiff, ...guidance()})));
        }
        progress("Reviewing pull request…");
        return poll(
          await request(
            "/api/repositories/" +
              id +
              "/pull-requests/" +
              selected.number +
              "/reviews",
            post(guidance()),
          ),
        );
      }
      progress("Reviewing diff…");
      return poll(
        await request(
          "/api/reviews",
          post({ repository: id, diff, ...guidance() }),
        ),
      );
    },
    onSuccess: (record) => {
      if (session.scope === deskState().scope) showReview(record);
    },
    onSettled: () => progress(""),
  });
  const busy = run.isPending;
  return (
    <>
      <div className="desk-heading flex items-center justify-between">
        <div>
          <h1>Code review</h1>
          <p>Select a pull request or submit a unified diff.</p>
        </div>
        <a href="#activity">
          Review history <ArrowUpRight size={15} />
        </a>
      </div>
      <fieldset disabled={busy} className="review-console">
        <div className="repo-line">
          <FolderGit2 size={20} />
          <label htmlFor="deskRepo">Repository</label>
          <select
            id="deskRepo"
            value={repo?.id ?? ""}
            onChange={(e) => choose(e.target.value)}
          >
            <option disabled value="">
              Select a snapshot
            </option>
            {items.map((r) => (
              <option key={r.id} value={r.id}>
                {r.repository ?? "Uploaded archive"} · {r.revision.slice(0, 8)}
              </option>
            ))}
          </select>
          <a href="#repositories" aria-label="Manage repositories">
            <ArrowUpRight size={17} />
          </a>
        </div>
        <div className="source-switch">
          {(
            [
              ["pr", GitPullRequest, "Pull requests"],
              ["diff", FileDiff, "Unified diff"],
            ] as const
          ).map(([key, Icon, label]) => (
            <button
              aria-pressed={mode === key}
              key={key}
              onClick={() => {
                setMode(key);
                run.reset();
              }}
            >
              <Icon size={16} />
              {label}
            </button>
          ))}
        </div>
        {mode === "pr" ? (
          <>
            <div className="pr-tools">
              <h2>Pull requests</h2>
              <select
                aria-label="Pull request status"
                value={state}
                onChange={(e) => filter(e.target.value)}
              >
                <option value="open">Open</option>
                <option value="closed">Closed</option>
                <option value="all">All states</option>
              </select>
              {repo?.repository && (
                <button
                  aria-label="Refresh pull requests"
                  onClick={() => prs.refetch()}
                >
                  <RefreshCw size={15} />
                </button>
              )}
            </div>
            {!session.signedIn ? (
              <Empty
                title="Connect your workspace"
                message="Sign in to browse your GitHub pull requests."
                href="#account"
                link="Sign in"
              />
            ) : repos.isLoading ? (
              <p>Loading repositories…</p>
            ) : !repo?.repository ? (
              <Empty
                title="Choose a GitHub repository"
                message="Index a GitHub repository to see its pull requests here."
                href="#repositories"
                link="Manage repositories"
              />
            ) : prs.isLoading ? (
              <p>Loading pull requests…</p>
            ) : prs.isError ? (
              <p role="alert">{prs.error.message}</p>
            ) : !prs.data?.items.length ? (
              <Empty
                title="No matching pull requests"
                message="Try another state or review a unified diff."
              />
            ) : (
              prs.data.items.map((pr) => (
                <button
                  className="pr-row"
                  key={pr.number}
                  aria-pressed={pr.number === selected?.number}
                  onClick={() => select(pr)}
                >
                  <GitPullRequest size={20} />
                  <span>
                    <strong>{pr.title}</strong>
                    <small>
                      #{pr.number} · {pr.author} ·{" "}
                      {pr.draft ? "Draft" : pr.state}
                    </small>
                  </span>
                  <ChevronRight size={15} />
                </button>
              ))
            )}
            {(page > 1 || prs.data?.next) && (
              <div className="pager">
                <button
                  disabled={page === 1}
                  onClick={() => {
                    select(null);
                    paginate(page - 1);
                  }}
                >
                  Previous
                </button>
                <span>Page {page}</span>
                <button
                  disabled={!prs.data?.next}
                  onClick={() => {
                    select(null);
                    paginate(page + 1);
                  }}
                >
                  Next
                </button>
              </div>
            )}
            {selected && (
              <div className="preview">
                <div>
                  <GitBranch size={15} /> {selected.branch} → {selected.base}{" "}
                  <a href={selected.url} target="_blank" rel="noreferrer">
                    #{selected.number} ↗
                  </a>
                </div>
                {preview.data?.file_selection && (
                  <section>
                    <p>This pull request exceeds the full-diff limit. Run review across its changed files, or select one file to preview and review.</p>
                    <select aria-label="Changed file" value={filePath} onChange={e => setFilePath(e.target.value)}>
                      <option value="">All changed files</option>
                      {files.data?.items.map(file => <option key={file.path} value={file.path} disabled={!file.diff}>
                        {file.path}{file.diff ? "" : " (patch unavailable)"}
                      </option>)}
                    </select>
                    <div className="pager">
                      <button disabled={filePage === 1} onClick={() => {setFilePath(""); setFilePage(filePage - 1)}}>Previous files</button>
                      <span>Page {filePage}</span>
                      <button disabled={!files.data?.next} onClick={() => {setFilePath(""); setFilePage(filePage + 1)}}>Next files</button>
                    </div>
                    {files.error && <p role="alert">{files.error.message}</p>}
                  </section>
                )}
                {visibleDiff ? (
                  <Suspense fallback="Loading editor…">
                    <Editor value={visibleDiff} readOnly />
                  </Suspense>
                ) : (
                  <p>{preview.error?.message ?? (preview.isLoading ? "Loading diff…" : "")}</p>
                )}
              </div>
            )}
          </>
        ) : (
          <>
            <div className="pr-tools">
              <h2>Unified diff</h2>
              <label className="file-button">
                Open file
                <input
                  type="file"
                  accept=".patch,.diff,.txt"
                  onChange={async (e) => {
                    const f = e.target.files?.[0];
                    if (f) edit(await f.text());
                  }}
                />
              </label>
            </div>
            <Suspense fallback="Loading editor…">
              <Editor value={diff} onChange={edit} />
            </Suspense>
          </>
        )}
        {repos.error && <p role="alert">{repos.error.message}</p>}
        {run.error && <p role="alert">{run.error.message}</p>}
        <div className="run-line">
          <span>
            {phase ||
              (repo
                ? "Snapshot " + repo.revision.slice(0, 8)
                : "No snapshot selected")}
          </span>
          <Button
            className="primary"
            disabled={
              !repo ||
              busy ||
              (mode === "pr" ? !selected || (!visibleDiff && !preview.data?.file_selection) : !diff.trim())
            }
            onClick={() => run.mutate()}
          >
            {busy ? "Working…" : mode === "pr" && fileDiff ? "Review selected file" : "Run review"} →
          </Button>
        </div>
      </fieldset>
    </>
  );
}
function Empty({
  title,
  message,
  href,
  link,
}: {
  title: string;
  message: string;
  href?: string;
  link?: string;
}) {
  return (
    <div className="empty">
      <GitPullRequest size={28} strokeWidth={1.3} />
      <h3>{title}</h3>
      <p>{message}</p>
      {href && <a href={href}>{link} →</a>}
    </div>
  );
}
function App() {
  const [s, set] = useState(deskState);
  useEffect(() => {
    const update = () => {
      set(deskState());
    };
    window.addEventListener("desk-change", update);
    update();
    return () => window.removeEventListener("desk-change", update);
  }, []);
  return <Desk key={s.scope} session={s} />;
}
createRoot(document.getElementById("review-desk")!).render(
  <QueryClientProvider client={client}>
    <App />
  </QueryClientProvider>,
);
const player = document.getElementById("briefingPlayer") as HTMLAudioElement;
const waveform = WaveSurfer.create({
  container: "#waveform",
  media: player,
  height: 44,
  waveColor: "#aaa",
  progressColor: "#222",
  barWidth: 2,
});
waveform.on("error", () => {});
