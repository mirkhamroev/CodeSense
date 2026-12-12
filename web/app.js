import { renderModelMarkdown } from "./model-markdown.js";
import { setupVoice } from "./voice-controls.js";
const el = (id) => document.getElementById(id);
let projectId = "";
let token = sessionStorage.getItem("codesense.session") || "",
  repository = "",
  review = "",
  standardVersion = null;
export function notifyError(error) {
  el("errorMessage").textContent = error.message || "Something went wrong. Please try again.";
  el("errorNotice").hidden = false;
}
el("dismissError").onclick = () => { el("errorNotice").hidden = true; };
const sessionNotice = sessionStorage.getItem("codesense.sessionNotice");
if (sessionNotice) {
  sessionStorage.removeItem("codesense.sessionNotice");
  notifyError(new Error(sessionNotice));
}
async function request(path, options = {}) {
  const headers = new Headers(options.headers);
  if (projectId) headers.set("X-Project-ID", projectId);
  if (token) headers.set("Authorization", "Bearer " + token);
  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw Error("Could not reach CodeSense. Check your connection and try again.");
  }
  if (response.status === 401 && token && !path.startsWith("/api/auth/")) {
    sessionStorage.removeItem("codesense.session");
    sessionStorage.removeItem("codesense.oauth");
    sessionStorage.setItem("codesense.sessionNotice", "Session expired. Sign in again.");
    location.replace("/#account");
    location.reload();
    throw Error("Session expired. Sign in again.");
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    let message = typeof error.detail === "string" ? error.detail : "";
    if (Array.isArray(error.detail)) {
      message = error.detail.map(issue => {
        const field = issue.loc?.at(-1);
        if (field === "diff" && issue.type === "string_too_long")
          return "This uploaded diff exceeds 4 MB. Select the PR under Pull requests or upload a smaller file diff.";
        if (field === "file" && path === "/api/standards")
          return "Choose a Markdown, text, or PDF standards file before uploading.";
        return [field, issue.msg].filter(Boolean).join(" — ");
      }).join(" ");
    }
    throw Error(message || `Request failed (HTTP ${response.status}). Please try again.`);
  }
  return response;
}
function post(body) {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}
function upload(id) {
  const body = new FormData();
  if (!el(id).files[0]) throw Error(id === "standardFile" ? "Choose a Markdown, text, or PDF standards file first." : "Choose a file first.");
  body.append("file", el(id).files[0]);
  return { method: "POST", body };
}
async function poll(response) {
  const { id } = await response.json();
  for (;;) {
    const record = await (await request("/api/jobs/" + id)).json();
    if (record.status === "done") return record;
    if (record.status === "failed") throw Error(record.result?.error || "The background job failed.");
    await new Promise((resolve) => setTimeout(resolve, 1200));
  }
}
let noticeTimer;
function showNotice(message) {
  clearTimeout(noticeTimer);
  el("notice").textContent = message;
  noticeTimer = setTimeout(() => { el("notice").textContent = ""; }, 4000);
}
const confirmations = {
  saveToken: "GitHub token saved.", removeToken: "GitHub token removed.",
  saveProvider: "Sign-in provider saved.", removeProvider: "Sign-in provider disabled.",
  index: "Archive indexed.", importGit: "Repository indexed.",
  uploadStandard: "Standard attached.", createProject: "Project created.",
  addMember: "Project access saved.", sendFeedback: "Feedback saved.",
  reject: "Decision saved.", brief: "Playing your briefing.",
};
function action(id, fn, isDisabled = () => false) {
  el(id).onclick = async () => {
    el(id).disabled = true;
    el("notice").textContent = "";
    try {
      await fn();
      if (confirmations[id]) showNotice(confirmations[id]);
    } catch (e) {
      notifyError(e);

    } finally {
      el(id).disabled = isDisabled();
    }
  };
}
action("index", async () => {
  if (el("archive").files[0]?.size > 100_000_000) throw Error("Repository ZIP exceeds 100 MB.");
  const record = await poll(
    await request("/api/repositories/archive?semantic=" + el("archiveSemantic").checked, upload("archive")),
  );
  setRepository(record, el("archive").files[0]?.name);
});
action("approve", async () => {
  const record = await poll(
    await request("/api/reviews/" + review + "/approve-export", post({})),
  );
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    await (await request("/api/exports/" + record.id)).blob(),
  );
  link.download = "review.json";
  link.click();
  await refreshDecisions();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});
function addTurn(question, answer) {
  const bubble = document.createElement("p");
  bubble.className = "chat-question";
  bubble.textContent = question;
  const response = document.createElement("div");
  response.className = "model-markdown chat-answer";
  renderModelMarkdown(response, answer);
  el("reply").append(bubble, response);
  el("chatPrompts").hidden = true;
  bubble.scrollIntoView({block:"nearest"});
  return response.innerText || response.textContent;
}

action("ask", async () => {
  const text = el("question").value.trim();
  if (!review || !text) return;
  const selected = review;
  const response = await request("/api/reviews/" + review + "/chat?question=" + encodeURIComponent(text), post({}));
  const {answer} = await response.json();
  if (selected !== review) return;
  addTurn(text, answer);
  if (el("question").value.trim() === text) el("question").value = "";
}, () => !review || !el("question").value.trim());
el("question").oninput = () => { el("ask").disabled = !review || !el("question").value.trim(); };
el("question").onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    el("ask").click();
  }
};
for (const prompt of el("chatPrompts").querySelectorAll("button")) {
  prompt.onclick = () => {
    el("question").value = prompt.textContent;
    el("question").oninput();
    el("question").focus();
  };
}
let briefingUrl;
function resetBriefing() {
  const player = el("briefingPlayer");
  player.pause();
  player.removeAttribute("src");
  player.load();
  player.hidden = true;
  if (briefingUrl) URL.revokeObjectURL(briefingUrl);
  briefingUrl = undefined;
}
action("brief", async () => {
  const selectedReview = review;
  const player = el("briefingPlayer");
  if (!briefingUrl) {
    const audio = await (
      await request("/voice/reviews/" + selectedReview + "/briefing", post({}))
    ).blob();
    if (review !== selectedReview) return;
    briefingUrl = URL.createObjectURL(audio);
    player.src = briefingUrl;
    player.hidden = false;
  }
  await player.play();
});
action("patch", async () => {
  const record = await poll(
    await request("/api/reviews/" + review + "/approve-patch", post({})),
  );
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    await (await request("/api/exports/" + record.id)).blob(),
  );
  link.download = "verified.patch";
  link.click();
  await refreshDecisions();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});
function renderDiff(text, findings) {
  const viewer = el("files");
  viewer.replaceChildren();
  const parts = text.split(text.includes("diff --git ")
    ? /\n(?=diff --git )/
    : /\n(?=--- [^\n]+\n\+\+\+ )/);
  const patches = parts.flatMap(part => {
    const headers = part.match(/^--- (.+)\r?\n\+\+\+ (.+)$/m);
    if (!headers) return [];
    const path = (headers[2].trim() === "/dev/null" ? headers[1] : headers[2])
      .replace(/^[ab]\//, "").split("\t")[0];
    return [{ path, lines: part.slice(headers.index + headers[0].length).split("\n") }];
  });
  viewer.hidden = !patches.length;
  if (!patches.length) return;

  const title = document.createElement("h3");
  title.textContent = "Changed files";
  const layout = document.createElement("div");
  layout.className = "review-diff-layout";
  const list = document.createElement("nav");
  list.className = "changed-files";
  list.setAttribute("aria-label", "Changed files");
  const content = document.createElement("div");
  content.className = "review-diff-content";
  layout.append(list, content);
  viewer.append(title, layout);

  function showPatch(patch, button) {
    list.querySelector('[aria-current="true"]')?.removeAttribute("aria-current");
    button.setAttribute("aria-current", "true");
    const heading = document.createElement("h4");
    heading.textContent = patch.path;
    const grid = document.createElement("div");
    grid.className = "diff-grid";
    let newLine;
    const notesByLine = new Map();
    for (const finding of findings) {
      if (finding.path !== patch.path) continue;
      if (!notesByLine.has(finding.line)) notesByLine.set(finding.line, []);
      notesByLine.get(finding.line).push(finding);
    }
    for (const line of patch.lines) {
      const hunk = line.match(/^@@ -[0-9,]+ \+(\d+)/);
      if (hunk) {
        newLine = Number(hunk[1]);
        const marker = document.createElement("code");
        marker.className = "diff-hunk";
        marker.textContent = line;
        grid.append(marker);
        continue;
      }
      const prefix = line[0];
      if (newLine === undefined || ![" ", "+", "-"].includes(prefix)) continue;
      for (const side of ["old", "new"]) {
        const cell = document.createElement("code");
        const blank = side === "old" ? prefix === "+" : prefix === "-";
        cell.className = blank ? "diff-blank" : side === "old" && prefix === " " ? "diff-context-copy" : "";
        if (!blank) {
          cell.textContent = line;
          if (prefix === "+" || prefix === "-") cell.classList.add(side);
        }
        if (side === "new" && !blank) {
          for (const finding of notesByLine.get(newLine) ?? []) {
            const note = document.createElement("strong");
            note.className = "inline-finding";
            note.textContent = finding.severity + " · " + finding.message;
            cell.append(note);
          }
          newLine++;
        }
        grid.append(cell);
      }
    }
    content.replaceChildren(heading, grid);
  }

  for (const patch of patches) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = patch.path;
    button.onclick = () => showPatch(patch, button);
    list.append(button);
  }
  showPatch(patches[0], list.firstElementChild);
}
const resetVoice = setupVoice({
  el, request, post, notifyError, addTurn, getReview: () => review,
});
const drawer = el("discussionDrawer");
function openDiscussion() {
  if (!token || drawer.open) return;
  if (matchMedia("(max-width: 850px)").matches) drawer.showModal();
  else drawer.show();
  document.body.classList.add("chat-open");
  el("chatLauncher").setAttribute("aria-expanded","true");
  updateDiscussion();
  el("question").focus();
}
function updateDiscussion() {
  el("chatHint").textContent = review ? "Ask about the open review." : "Open a review to ask about its findings.";
  el("chatPickReview").hidden = Boolean(review);
  el("question").oninput();
  el("chatPrompts").hidden = !review || !!el("reply").children.length;
}
el("chatPickReview").onclick = () => drawer.close();
el("chatLauncher").onclick = openDiscussion;
el("chatClose").onclick = () => drawer.close();
drawer.onclose = () => {
  resetVoice();
  document.body.classList.remove("chat-open");
  el("chatLauncher").setAttribute("aria-expanded","false");
  if (token) el("chatLauncher").focus();
};
drawer.onkeydown = event => { if (event.key === "Escape") drawer.close(); };

action("uploadStandard", async () => {
  const version = await (
    await request("/api/standards", upload("standardFile"))
  ).json();
  standardVersion = version.version;
  el("standardTitle").textContent = version.title;
});
action("importGit", async () => {
  if (!token) {
    location.hash = "account";
    throw Error(
      "Sign in to index this repository. Your URL is saved in this tab.",
    );
  }
  const repositoryInput = el("gitRepository").value.trim();
  if (!repositoryInput) throw Error("Paste a GitHub repository URL first.");
  const query = new URLSearchParams({
    repository: repositoryInput,
    ref: el("gitRef").value.trim(),
  });
  const record = await poll(
    await request("/api/repositories/github?" + query, post({})),
  );
  setRepository(record, el("gitRepository").value);
});
function showReview(record) {
  if (review !== record.id) { resetVoice(); resetBriefing(); el("reply").replaceChildren(); if (review) el("question").value = ""; }
  review = record.id;
  updateDiscussion();
  el("resultCard").hidden = false;
  refreshDecisions().catch(notifyError);
  const result = record.result || {};
  const entries = result.findings ?? result.syntax_findings ?? [];
  const summary = el("reviewSummary");
  summary.replaceChildren();
  for (const [label, value] of [
    ["Sandbox tests", result.tests?.status || "Unavailable"],
    ["Findings", entries.length],
    ["Revision", result.revision || "Unavailable"],
  ]) {
    const tile = document.createElement("div");
    const title = document.createElement("dt");
    const detail = document.createElement("dd");
    title.textContent = label;
    detail.textContent = value;
    if (label === "Sandbox tests") {
      detail.className = "sandbox-status";
      detail.dataset.status = value;
    }
    tile.append(title, detail);
    summary.append(tile);
  }

  const evidence = el("reviewEvidence");
  evidence.replaceChildren();
  for (const [label, snippets] of [
    ["Related code", result.context],
    ["Baseline code matches", result.baseline_context],
    ["Relevant standards", result.standard_context],
    ["Baseline standards matches", result.standard_baseline],
  ]) {
    if (!snippets?.length) continue;
    const title = document.createElement("h4");
    title.textContent = label;
    evidence.append(title);
    for (const snippet of snippets) {
      const excerpt = document.createElement("details");
      const heading = document.createElement("summary");
      heading.textContent = [snippet.path, snippet.line].filter(Boolean).join(":");
      const content = document.createElement("pre");
      content.textContent = snippet.text;
      excerpt.append(heading, content);
      evidence.append(excerpt);
    }
  }
  if (!evidence.children.length) evidence.textContent = "No related excerpts.";

  const findings = el("findingList");
  findings.replaceChildren();
  if (!entries.length) findings.textContent = "No findings reported.";
  for (const finding of entries) {
    const row = document.createElement("p");
    row.className = "report-finding";
    const heading = document.createElement("strong");
    heading.textContent = [finding.severity, finding.rule, finding.path + ":" + finding.line]
      .filter(Boolean).join(" · ");
    const message = document.createElement("span");
    message.textContent = finding.message;
    row.append(heading, message);
    if (finding.citation) {
      const button = document.createElement("button");
      button.textContent = "Standard · line " + finding.citation.line;
      button.onclick = async () => {
        try {
          if (/^[a-f0-9]{64}$/.test(finding.citation.version)) {
            const source = await (
              await request("/api/standards/" + finding.citation.version)
            ).text();
            el("citation").textContent = source
              .split("\n")
              .slice(
                Math.max(0, finding.citation.line - 2),
                finding.citation.line + 1,
              )
              .join("\n");
          } else el("citation").textContent = finding.citation.text;
        } catch (error) {
          notifyError(error);
        }
      };
      row.append(" ", button);
    }
    findings.append(row);
  }
  const coverage = el("reviewCoverage");
  coverage.replaceChildren();
  if (result.coverage) {
    const {reviewed, total, empty, omitted = []} = result.coverage;
    const scope = document.createElement("p");
    scope.textContent = `${reviewed} text patches reviewed across ${total} changed files · ${empty} empty · ${omitted.length} unavailable`;
    coverage.append(scope);
    if (omitted.length) {
      const details = document.createElement("details");
      const title = document.createElement("summary");
      title.textContent = "Unavailable patches";
      const list = document.createElement("ul");
      for (const path of omitted) {
        const item = document.createElement("li");
        item.textContent = path;
        list.append(item);
      }
      details.append(title, list);
      coverage.append(details);
    }
  }
  el("citation").textContent = "";
  el("sandboxLog").textContent = result.tests?.log || "No test output.";
  el("proposedPatch").textContent = result.verified_patch || "";
  el("patchPanel").hidden = !result.verified_patch;
  el("patchPanel").open = false;
  renderModelMarkdown(el("suggestions"), result.suggestions);
  el("suggestionPanel").hidden = !result.suggestions;
  renderDiff(result.diff || "", entries);
  location.hash = "workspace";
  requestAnimationFrame(() =>
    el("resultCard").scrollIntoView({ block: "center" }),
  );
}
let projects = [];
let historyPage = 1;
let historyHasMore = false;
let historyRequest = 0;

function updateHistoryControls(loading) {
  el("history").disabled = loading || !token;
  el("historyPages").hidden = historyPage === 1 && !historyHasMore;
  el("historyPage").textContent = "Page " + historyPage;
  el("historyPrevious").disabled = loading || historyPage === 1;
  el("historyNext").disabled = loading || !historyHasMore;
}

async function loadReviewHistory(page = historyPage) {
  const generation = ++historyRequest;
  const scope = projectId;
  if (!token) {
    el("historyStatus").textContent = "Sign in to see your reviews.";
    updateHistoryControls(false);
    return;
  }
  el("historyStatus").textContent = "Loading reviews…";
  updateHistoryControls(true);
  try {
    const response = await request("/api/reviews?page=" + page);
    const records = await response.json();
    if (generation !== historyRequest) return;
    historyPage = page;
    historyHasMore = response.headers.get("X-Has-More") === "true";
    el("historyList").replaceChildren();
    for (const record of records) {
      const row = document.createElement("li");
      const title = document.createElement("strong");
      title.textContent = record.repository || "Repository snapshot";
      const meta = document.createElement("small");
      const revision = (record.revision || record.snapshot || "").slice(0, 10);
      meta.textContent = [new Date(record.created_at).toLocaleString(), revision]
        .filter(Boolean).join(" · ");
      const info = document.createElement("div");
      info.append(title, meta);
      const state = document.createElement("span");
      state.className = "history-state";
      state.dataset.status = record.status;
      state.textContent = record.status === "done" ? "Completed" : record.status;
      row.append(info, state);
      if (record.status === "done") {
        const open = document.createElement("button");
        open.type = "button";
        open.textContent = "Open review";
        open.onclick = async () => {
          open.disabled = true;
          try {
            const reviewRecord = await (await request("/api/jobs/" + record.id)).json();
            if (generation === historyRequest && projectId === scope && location.hash === "#activity") {
              showReview(reviewRecord);
            }
          } catch (error) {
            if (generation === historyRequest) notifyError(error);
          } finally {
            open.disabled = false;
          }
        };
        row.append(open);
      }
      el("historyList").append(row);
    }
    el("historyStatus").textContent = records.length ? "" : "No reviews on this page.";
  } catch (error) {
    if (generation !== historyRequest) return;
    el("historyStatus").textContent = error.message;
    notifyError(error);
  } finally {
    if (generation === historyRequest) updateHistoryControls(false);
  }
}
el("history").onclick = () => loadReviewHistory();
el("historyPrevious").onclick = () => loadReviewHistory(historyPage - 1);
el("historyNext").onclick = () => loadReviewHistory(historyPage + 1);
action("commit", async () => {
  if (
    !confirm(
      "Create a new GitHub branch with the verified patch for this review?",
    )
  )
    return;
  const record = await poll(
    await request("/api/reviews/" + review + "/approve-commit", post({})),
  );
  el("reply").textContent = JSON.stringify(record.result);
  await refreshDecisions();
});

function setRepository(record, name) {
  repository = record.id;
  window.dispatchEvent(new Event("desk-change"));
  el("indexed").textContent =
    name + " indexed successfully. " + (record.result.embedding_warning || "");
}
const compactLayout = matchMedia("(max-width: 760px)");
const railToggle = el("toggleRail");
let desktopCollapsed = localStorage.getItem("codesense.railCollapsed") === "true";
let mobileOpen = false;
function updateRail() {
  const expanded = compactLayout.matches ? mobileOpen : !desktopCollapsed;
  document.body.classList.toggle("rail-collapsed", !expanded);
  railToggle.setAttribute("aria-expanded", String(expanded));
  railToggle.setAttribute("aria-label", expanded ? "Collapse sidebar" : "Expand sidebar");
}
railToggle.addEventListener("click", () => {
  if (compactLayout.matches) mobileOpen = !mobileOpen;
  else {
    desktopCollapsed = !desktopCollapsed;
    localStorage.setItem("codesense.railCollapsed", String(desktopCollapsed));
  }
  updateRail();
});
compactLayout.addEventListener("change", () => {
  mobileOpen = false;
  updateRail();
});
el("workspaceRail").addEventListener("click", event => {
  if (compactLayout.matches && event.target.closest("a, button")) {
    mobileOpen = false;
    railToggle.focus();
    updateRail();
  }
});
updateRail();

const labels = {
  workspace: "Workspace",
  repositories: "Repositories",
  activity: "Review history",

  account: "Account",
};
function updateSignInLayout() {
  const signingIn = !token && location.hash === "#account";
  document.body.classList.toggle("sign-in-layout", signingIn);
  el("workspaceRail").hidden = signingIn;
  railToggle.hidden = signingIn;
  el("chatLauncher").hidden = !token;
  if (!token && drawer.open) drawer.close();
}
function navigate() {
  updateSignInLayout();
  if (location.hash === "#discussion") {
    history.replaceState(null, "", "#workspace");
    openDiscussion();
  }
  const target = location.hash.slice(1);
  const page = Object.hasOwn(labels, target) ? target : "workspace";
  for (const section of document.querySelectorAll("[data-panel]"))
    section.hidden = section.dataset.panel !== page;
  for (const link of document.querySelectorAll(".rail a[href^='#']")) {
    if (link.hash === "#" + page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  el("crumb").textContent = labels[page];
  document.title = labels[page] + " · CodeSense";
  if (page === "activity") loadReviewHistory();
}
for (const button of document.querySelectorAll("[data-source]")) {
  button.addEventListener("click", () => {
    for (const tab of document.querySelectorAll("[data-source]")) {
      const active = tab === button;
      el(tab.dataset.source).hidden = !active;
      tab.setAttribute("aria-pressed", String(active));
    }
  });
}
window.addEventListener("hashchange", navigate);
navigate();

function projectChanged(id) {
  projectId = id;
  if (currentAccount) localStorage.setItem("codesense.project." + currentAccount.id, id);
  updateProjectSelection();
  historyPage = 1;
  historyHasMore = false;
  historyRequest++;
  updateHistoryControls(false);
  repository = "";
  window.dispatchEvent(new Event("desk-change"));
  review = "";
  standardVersion = null;
  resetVoice();
  el("standardTitle").textContent = "";
  el("indexed").textContent = "";
  el("resultCard").hidden = true;
  el("files").hidden = true;
  el("files").replaceChildren();
  resetBriefing();
  el("historyList").replaceChildren();
  el("snapshotList").replaceChildren();
  el("reply").textContent = "";
  el("question").value = "";
  updateDiscussion();
  el("player").removeAttribute("src");
  el("player").load();
  if (location.hash === "#activity") loadReviewHistory();
}
function updateProjectSelection() {
  el("project").value = projectId;
  el("historyWorkspace").textContent = projects.find(project => project.id === projectId)?.name || "Personal workspace";
  for (const button of el("sidebarProjectList").children) {
    button.setAttribute("aria-pressed", String(button.dataset.project === projectId));
  }
}
async function loadProjects() {
  projects = await (await request("/api/projects")).json();
  el("project").replaceChildren(
    new Option("Personal workspace", ""),
    ...projects.map(p => new Option(p.name + " · " + p.role, p.id)),
  );
  el("sidebarProjectList").replaceChildren();
  for (const project of [{id: "", name: "Personal workspace"}, ...projects]) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.project = project.id;
    button.textContent = project.name;
    button.title = project.name;
    button.onclick = () => {
      if (projectId !== project.id) projectChanged(project.id);
    };
    el("sidebarProjectList").append(button);
  }
  updateProjectSelection();
}
function restoreProject() {
  const saved = localStorage.getItem("codesense.project." + currentAccount.id);
  if (saved && projects.some(project => project.id === saved)) projectChanged(saved);
  else if (location.hash === "#activity") loadReviewHistory();
}
action("createProject", async () => {
  const p = await (
    await request("/api/projects", post({ name: el("projectName").value }))
  ).json();
  projectChanged(p.id);
  await loadProjects();
});
action("addMember", async () => {
  if (!projectId) throw Error("Select a shared project first");
  await request("/api/projects/" + projectId + "/members", {
    ...post({ email: el("memberEmail").value, role: el("memberRole").value }),
    method: "PUT",
  });
});
el("project").onchange = (e) => projectChanged(e.target.value);
action("sendFeedback", async () => {
  await request(
    "/api/reviews/" + review + "/feedback?verdict=" + el("verdict").value,
    post({}),
  );
});

async function refreshDecisions() {
  const current = review;
  const values = await (
    await request("/api/reviews/" + current + "/decisions")
  ).json();
  if (current === review)
    el("decisions").textContent = Object.entries(values)
      .map(([key, value]) => key + " · " + value)
      .join(" | ");
}
action("reject", async () => {
  if (!confirm("Reject this action for the selected review revision?")) return;
  await request(
    "/api/reviews/" + review + "/reject/" + el("decisionType").value,
    post({}),
  );
  await refreshDecisions();
});

action("listRepositories", async () => {
  const snapshots = await (await request("/api/repositories")).json();
  el("snapshotList").replaceChildren(
    ...snapshots
      .filter((s) => s.status === "done")
      .map((s) => {
        const label =
          (s.repository || "Archive") + " · " + s.revision.slice(0, 12);
        const option = new Option(label, s.id);
        option.dataset.chunks = s.chunks;
        return option;
      }),
  );
});
action("selectRepository", async () => {
  const selected = el("snapshotList").selectedOptions[0];
  if (!selected) throw Error("Load indexed snapshots and select one first");
  setRepository(
    { id: selected.value, result: { chunks: selected.dataset.chunks } },
    selected.textContent,
  );
  location.hash = "workspace";
});

let creating = false;
let socialConfig, googleConfig, currentAccount, accountSettings;
async function loadSettings() {
  accountSettings = await (await request("/api/account/settings")).json();
  el("credentialRepo").value = accountSettings.repository || "";
  el("credentialToken").value = "";
  el("credentialToken").placeholder = accountSettings.repository ? "•••••••• (saved)" : "Enter token";
  el("removeToken").disabled = !accountSettings.repository;
  el("accountIds").textContent = "CodeSense ID: " + accountSettings.account_id +
    (accountSettings.github_id ? " · GitHub ID: " + accountSettings.github_id : "");
  el("oauthCard").hidden = !accountSettings.admin;
  if (accountSettings.admin) populateProvider();
  renderAuth();
}
function populateProvider() {
  const provider = el("providerChoice").value;
  const settings = accountSettings.oauth[provider];
  el("oauthClient").value = settings.client_id;
  el("oauthSecret").value = "";
  el("oauthSecret").placeholder = settings.configured ? "•••••••• (saved)" : "Enter client secret";
  el("callbackAddress").textContent = "Callback URL: " + settings.redirect_uri;
}
el("providerChoice").onchange = populateProvider;
async function saveSettings(path, method, data) {
  await request("/api/account/settings/" + path, {...(data ? post(data) : {}), method});
  await loadProviderConfigs();
  await loadSettings();
}
action("saveToken", () => saveSettings("github-token", "PUT", {
  repository: el("credentialRepo").value.trim(), token: el("credentialToken").value.trim(),
}));
action("removeToken", () => saveSettings("github-token", "DELETE"), () => !accountSettings?.repository);
action("saveProvider", () => saveSettings("oauth/" + el("providerChoice").value, "PUT", {
  client_id: el("oauthClient").value.trim(), secret: el("oauthSecret").value.trim(),
}));
action("removeProvider", () => saveSettings("oauth/" + el("providerChoice").value, "DELETE"));
async function loadProviderConfigs() {
  [socialConfig, googleConfig] = await Promise.all(["github", "google"].map(async provider =>
    (await request("/api/auth/" + provider + "/config")).json()));
}

function renderAuth() {
  updateSignInLayout();
  window.dispatchEvent(new Event("desk-change"));
  const active = Boolean(currentAccount);
  el("authForm").hidden = active;
  el("identity").hidden = !active;
  el("authIntro").hidden = active;
  el("authLayout").classList.toggle("signed-in", active);
  el("sidebarProjects").hidden = !active;
  el("projectCard").hidden = !active;
  el("authTitle").textContent = active
    ? "Signed in"
    : creating
      ? "Create your account"
      : "Sign in to CodeSense";
  el("login").textContent = creating ? "Create account →" : "Sign in →";
  el("register").textContent = creating
    ? "Already registered? Sign in"
    : "Create an account";
  el("password").minLength = creating ? 12 : 1;
  el("password").autocomplete = creating ? "new-password" : "current-password";
  el("passwordHint").hidden = !creating;
  el("credentialCard").hidden = !active;
  for (const [provider, config, linked] of [
    ["Google", googleConfig, accountSettings?.google_linked],
    ["GitHub", socialConfig, currentAccount?.github_linked],
  ]) {
    const button = el(provider.toLowerCase() + "Login");
    button.hidden = active && (!config?.enabled || Boolean(linked));
    button.disabled = !config?.enabled;
    const label = (active ? "Link " : "Continue with ") + provider;
    button.textContent = config?.enabled ? label : label + " (unavailable)";
  }
  el("signedEmail").textContent = currentAccount?.email || "";
  el("accountLabel").textContent = currentAccount?.email || "Account";
  el("sessionLink").textContent = active ? "Account ↗" : "Sign in ↗";
}
async function finishLogin(result) {
  token = result.token;
  sessionStorage.setItem("codesense.session", token);
  currentAccount = await (await request("/api/session")).json();
  renderAuth();
  await loadProjects();
  restoreProject();
  await loadSettings();
  el("password").value = "";
  el("authFeedback").textContent = "";
  location.hash = "workspace";
}
el("authForm").onsubmit = async (event) => {
  event.preventDefault();
  const credentials = post({
    email: el("email").value.trim().toLowerCase(),
    password: el("password").value,
  });
  el("login").disabled = true;
  el("register").disabled = true;
  el("authFeedback").textContent = creating
    ? "Creating account…"
    : "Signing in…";
  try {
    if (creating) await request("/api/register", credentials);
    await finishLogin(await (await request("/api/login", credentials)).json());
    showNotice("Signed in.");
  } catch (error) {
    notifyError(error);
    el("authFeedback").textContent = error.message;
  } finally {
    el("login").disabled = false;
    el("register").disabled = false;
  }
};
el("register").onclick = () => {
  creating = !creating;
  renderAuth();
  el("authFeedback").textContent = "";
  el("email").focus();
};
el("reveal").onclick = () => {
  const show = el("password").type === "password";
  el("password").type = show ? "text" : "password";
  el("reveal").textContent = show ? "Hide" : "Show";
  el("reveal").setAttribute(
    "aria-label",
    show ? "Hide password" : "Show password",
  );
};
action("logout", async () => {
  await request("/api/logout", post({}));
  sessionStorage.removeItem("codesense.session");
  sessionStorage.removeItem("codesense.oauth");
  location.replace("/#account");
  location.reload();
});
function base64url(bytes) {
  return btoa(String.fromCharCode(...new Uint8Array(bytes)))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}
async function startOAuth(provider) {
  const config = provider === "google" ? googleConfig : socialConfig;
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(32)));
  const state = base64url(crypto.getRandomValues(new Uint8Array(24)));
  const challenge = base64url(
    await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)),
  );
  sessionStorage.setItem(
    "codesense.oauth",
    JSON.stringify({ provider, state, verifier, created: Date.now() }),
  );
  const params = new URLSearchParams({
    client_id: config.client_id,
    redirect_uri: config.redirect_uri,
    scope: provider === "google" ? "openid email" : "user:email",
    state,
    code_challenge: challenge,
    code_challenge_method: "S256",
  });
  if (provider === "google") params.set("response_type", "code");
  location.assign((provider === "google" ? "https://accounts.google.com/o/oauth2/v2/auth" : "https://github.com/login/oauth/authorize") + "?" + params);
}
action("githubLogin", () => startOAuth("github"));
action("googleLogin", () => startOAuth("google"));
async function initAccount() {
  try {
    const callback = location.pathname.match(/^\/auth\/(github|google)\/callback$/);
    if (callback) {
      const query = new URLSearchParams(location.search);
      window.history.replaceState(null, "", "/#account");
      navigate();
      const flow = JSON.parse(
        sessionStorage.getItem("codesense.oauth") || "null",
      );
      sessionStorage.removeItem("codesense.oauth");
      if (
        !flow || (flow.provider || "github") !== callback[1] ||
        query.get("state") !== flow.state ||
        Date.now() - flow.created > 600000
      )
        throw Error("Sign-in expired. Start sign-in again.");
      if (!query.get("code")) throw Error("Sign-in was cancelled.");
      const response = await request(
        "/api/auth/" + callback[1] + "/exchange",
        post({ code: query.get("code"), verifier: flow.verifier }),
      );
      await finishLogin(await response.json());
    } else if (token) {
      currentAccount = await (await request("/api/session")).json();
      await loadProjects();
      restoreProject();
      await loadSettings();
    }
  } catch (error) {
    notifyError(error);
    el("authFeedback").textContent = error.message;
  }
  try {
    await loadProviderConfigs();
  } finally {
    renderAuth();
  }
}
renderAuth();
initAccount().catch(notifyError);

export { request, post, poll, showReview };
export const deskState = () => ({
  scope: projectId + "|" + (currentAccount?.id || ""),
  signedIn: Boolean(token),
  selected: repository,
});
export const guidance = () => ({
  standards: el("standards").value,
  standard_version: standardVersion,
});
