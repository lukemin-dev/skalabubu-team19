"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const audio = byId("alert-audio");
  const actionLabels = { keep: "유지", change: "변경", defer: "보류" };
  const displayDate = new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", year: "numeric", month: "short", day: "numeric",
    hour: "2-digit", minute: "2-digit", hour12: false
  });
  let ledger = null;
  let selectedId = null;
  let busy = false;
  let preparedVoice = null;
  let playbackRequest = null;
  let playbackUrl = null;
  const sampleVoice = "/meeting/alert.wav";
  const sampleCaption = byId("audio-transcript").textContent;

  class RequestError extends Error {
    constructor(status) { super(); this.status = status; }
  }

  async function request(path, payload) {
    const options = { credentials: "same-origin", cache: "no-store" };
    if (payload !== undefined) {
      options.method = "POST";
      options.headers = { "Content-Type": "application/json" };
      options.body = JSON.stringify(payload);
    }
    const response = await fetch("/meeting/api/" + path, options);
    if (!response.ok) throw new RequestError(response.status);
    return response.json();
  }

  function status(id, message = "", error = false) {
    const element = byId(id);
    element.textContent = message;
    element.dataset.error = String(error);
  }

  async function fetchVoice(path, payload, signal) {
    const response = await fetch("/meeting/api/speak" + path, {
      method: "POST", credentials: "same-origin", cache: "no-store", signal,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
    });
    if (!response.ok) throw new RequestError(response.status);
    return response.blob();
  }

  function clearPreparedVoice() {
    preparedVoice?.controller.abort();
    preparedVoice = null;
  }

  async function leadingSilence(blob) {
    const decoder = new OfflineAudioContext(1, 1, 24000);
    const sound = await decoder.decodeAudioData(await blob.arrayBuffer());
    let first = Math.min(sound.length, sound.sampleRate);
    for (let channel = 0; channel < sound.numberOfChannels; channel++) {
      const samples = sound.getChannelData(channel);
      for (let i = 0; i < first; i++) {
        if (Math.abs(samples[i]) > 0.0001) {
          first = i;
          break;
        }
      }
    }
    // Skip only sustained near-digital silence; keep 80 ms before even a quiet onset.
    const seconds = first / sound.sampleRate;
    return seconds > 0.18 && first < sound.length ? seconds - 0.08 : 0;
  }

  function warmCurrentDecision(state) {
    if (state.policy?.mode !== "auto_voice" || !state.decision || !Number.isInteger(state.revision)) {
      clearPreparedVoice();
      return;
    }
    if (preparedVoice?.company === state.company && preparedVoice.revision === state.revision
        && preparedVoice.text === state.decision) return;
    clearPreparedVoice();
    const entry = { company: state.company, revision: state.revision, text: state.decision,
      controller: new AbortController(), blob: null, startAt: 0 };
    preparedVoice = entry;
    fetchVoice("/decision", { decision: entry.text, revision: entry.revision }, entry.controller.signal)
      .then(async blob => {
        if (preparedVoice !== entry) return;
        entry.blob = blob;
        entry.startAt = await leadingSilence(blob);
      })
      .catch(() => { /* A live proposal can still request its own speech. */ });
  }

  function stopAudio() {
    playbackRequest?.abort();
    playbackRequest = null;
    audio.pause();
    if (playbackUrl) {
      audio.removeAttribute("src");
      audio.load();
      URL.revokeObjectURL(playbackUrl);
      playbackUrl = null;
    } else if (audio.readyState > 0) audio.currentTime = 0;
    delete audio.dataset.voiceKind;
    byId("play-label").textContent = "안내 음성 듣기";
    byId("audio-status").textContent = "";
  }

  function show(panel) {
    for (const id of ["loading", "welcome", "workspace"]) byId(id).hidden = id !== panel;
    byId("new-project").hidden = panel !== "workspace";
  }

  function showChooser() {
    stopAudio();
    clearPreparedVoice();
    if (!ledger) {
      for (const id of ["company", "meeting-number", "decision", "history", "history-count",
        "prior-quote", "current-quote", "proposal-source", "proposal-list",
        "deferred-list", "deferred-reason", "review-count"]) byId(id).replaceChildren();
      byId("approval-form").reset();
      byId("utterance-form").reset();
      status("analysis-result");
    }
    byId("cancel-project").hidden = !ledger;
    byId("welcome-description").textContent = ledger
      ? "고객을 선택하면 새 장부를 시작합니다. 이 브라우저는 새 장부에 연결됩니다."
      : "고객을 선택하면 이 브라우저에 전용 회의 장부가 열립니다.";
    show("welcome");
  }

  function syncControls() {
    for (const control of document.querySelectorAll("button:not(#meeting-mic),textarea,input")) {
      control.disabled = busy;
    }
    const selected = ledger?.proposals.find((proposal) => proposal.id === selectedId);
    if (selected?.status === "deferred") byId("defer").disabled = true;
  }

  async function withLock(task) {
    if (busy) return;
    const trigger = document.activeElement;
    let destination;
    busy = true;
    syncControls();
    try {
      destination = await task();
    } finally {
      busy = false;
      syncControls();
      if (destination) byId(destination).focus();
      else if (trigger !== document.body && document.activeElement === document.body) trigger.focus();
    }
  }

  function element(tag, text, className) {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function renderHistory() {
    byId("history-count").textContent = ledger.history.length + "건";
    byId("history-empty").hidden = ledger.history.length > 0;
    byId("history").replaceChildren();
    for (const entry of ledger.history) {
      const item = document.createElement("li");
      const header = element("div", "", "history-head");
      header.append(element("strong", (actionLabels[entry.action] || "판단") + " 승인"));
      const meta = [];
      if (entry.meeting_number) meta.push(entry.meeting_number + "차 회의");
      if (entry.created_at) {
        const date = new Date(entry.created_at);
        if (Number.isFinite(date.getTime())) meta.push(displayDate.format(date));
      }
      header.append(element("span", meta.join(" · ")));
      item.append(header, element("p", "사유 · " + entry.reason));
      if (entry.prior) item.append(element("p", "당시 합의 · " + entry.prior, "detail"));
      if (entry.text) item.append(element("p", "발언 · " + entry.text, "detail"));
      if (entry.agreed_text) item.append(element("p", "합의 · " + entry.agreed_text, "detail"));
      byId("history").append(item);
    }
  }

  function updateChangeField() {
    const changing = byId("change").checked;
    byId("agreed-field").hidden = !changing;
    byId("agreed-text").required = changing;
  }

  function hasApprovalDraft() {
    return Boolean(selectedId && (byId("approval-form").querySelector(":checked") ||
      byId("reason").value || byId("agreed-text").value));
  }

  function guardUnload(event) {
    if (hasApprovalDraft()) {
      event.preventDefault();
      event.returnValue = true;
    }
  }
  byId("approval-form").addEventListener("input", () => {
    if (hasApprovalDraft()) window.addEventListener("beforeunload", guardUnload);
    else window.removeEventListener("beforeunload", guardUnload);
  });
  byId("approval-form").addEventListener("reset", () => window.removeEventListener("beforeunload", guardUnload));

  let focusBeforeClick;
  document.addEventListener("pointerdown", () => { focusBeforeClick = document.activeElement; }, true);
  document.addEventListener("keydown", () => { focusBeforeClick = null; }, true);

  function mayLeaveDraft(action) {
    if (!hasApprovalDraft() || window.confirm("아직 기록하지 않은 판단이 있습니다. 입력을 버리고 " + action + "?")) return true;
    if (focusBeforeClick && focusBeforeClick !== document.body) focusBeforeClick.focus();
    return false;
  }

  // Run before the clicked navigation button also ends an active microphone session.
  document.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    const actions = {
      "next-meeting": "다음 회의를 시작할까요",
      "new-project": "새 프로젝트를 선택할까요",
      sample: "승인·음성 예시를 열까요"
    };
    const action = button.dataset.proposalId && button.dataset.proposalId !== selectedId
      ? "다른 제안을 검토할까요" : actions[button.id];
    if (action && !mayLeaveDraft(action)) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);

  function pickProposal(id) {
    if (busy || selectedId === id) return;
    selectedId = id;
    renderReview();
    syncControls();
    status("notice");
    byId("review-heading").focus();
  }

  function proposalButton(proposal, label, id) {
    const button = element("button", label);
    button.type = "button";
    button.dataset.proposalId = proposal.id;
    button.setAttribute("aria-pressed", String(proposal.id === selectedId));
    if (id) button.id = id;
    button.addEventListener("click", () => pickProposal(proposal.id));
    return button;
  }

  function renderQuote(id, fullText, excerpt) {
    const quote = byId(id);
    quote.textContent = fullText;
    if (!excerpt || excerpt === fullText) return;
    const index = fullText.indexOf(excerpt);
    if (index < 0) return;
    quote.replaceChildren(fullText.slice(0, index), element("mark", excerpt), fullText.slice(index + excerpt.length));
  }

  function renderReview() {
    stopAudio();
    const open = ledger.proposals.filter((proposal) => proposal.status === "open");
    const deferred = ledger.proposals.filter((proposal) => proposal.status === "deferred");
    let selected = [...open, ...deferred].find((proposal) => proposal.id === selectedId);
    if (!selected) selected = open[0];
    selectedId = selected?.id ?? null;
    byId("review-count").textContent = "열림 " + open.length + "건 · 보류 " + deferred.length + "건";
    byId("review-empty").hidden = Boolean(selected) || deferred.length > 0;
    byId("deferred-section").hidden = deferred.length === 0;
    byId("deferred-list").replaceChildren();
    deferred.forEach((proposal, index) => {
      const preview = proposal.text.length > 32 ? proposal.text.slice(0, 32) + "…" : proposal.text;
      byId("deferred-list").append(proposalButton(proposal, "재검토 · " + preview, index === 0 ? "reopen" : null));
    });
    byId("review-card").hidden = !selected;
    byId("proposal-list").replaceChildren();
    byId("approval-form").reset();
    updateChangeField();
    for (const id of ["prior-quote", "current-quote", "proposal-source", "deferred-reason"]) {
      byId(id).textContent = "";
    }
    if (!selected) return;
    byId("audio-transcript").textContent = selected.source === "sample" ? sampleCaption : selected.say;
    if (open.length > 1 || (deferred.length && open.length)) {
      open.forEach((proposal, index) => byId("proposal-list").append(proposalButton(proposal, "열린 제안 " + (index + 1))));
    }
    byId("proposal-list").hidden = !byId("proposal-list").childElementCount;
    renderQuote("prior-quote", selected.prior, selected.old_quote);
    renderQuote("current-quote", selected.text, selected.new_quote);
    byId("deferred-reason").hidden = selected.status !== "deferred" || !selected.reason;
    byId("deferred-reason").textContent = selected.reason ? "보류 사유 · " + selected.reason : "";
    byId("proposal-source").textContent = selected.source === "sample" ? "승인·음성 예시" : "새 발언 분석";
  }

  function render(state) {
    ledger = state;
    warmCurrentDecision(state);
    byId("company").textContent = state.company + "사";
    byId("meeting-number").textContent = state.meeting_number;
    byId("decision").textContent = state.decision || "아직 승인한 합의가 없습니다.";
    renderHistory();
    renderReview();
    show("workspace");
  }

  async function load() {
    show("loading");
    byId("load-message").textContent = "장부를 불러오는 중입니다.";
    byId("retry").hidden = true;
    try {
      render(await request("state"));
    } catch (error) {
      if (error.status === 401 || error.status === 404) {
        ledger = null;
        selectedId = null;
        showChooser();
      } else {
        byId("load-message").textContent = "장부를 불러오지 못했습니다. 연결을 확인하고 다시 시도해 주세요.";
        byId("retry").hidden = false;
      }
    }
  }

  async function reportFailure(error, destination = "notice", analyzing = false) {
    if (error.status === 401) {
      ledger = null;
      selectedId = null;
      showChooser();
      status("notice", "회의 세션이 만료되었습니다. 새 장부를 시작해 주세요.", true);
    } else if (error.status === 409 || error.status === 404) {
      await load();
      status("notice", "장부 상태가 바뀌었습니다. 현재 장부에서 제안을 다시 확인해 주세요.", true);
    } else if (analyzing && error.status === 503) {
      status(destination, "실시간 AI 분석을 이용할 수 없습니다. 입력한 발언은 남겨 두었습니다. 잠시 후 다시 시도하거나 승인·음성 예시를 열어 주세요.", true);
    } else if (analyzing && error.status === 429) {
      status(destination, "실시간 분석 한도에 도달했습니다. 열린 제안을 검토하거나 승인·음성 예시를 이용해 주세요.", true);
    } else if (error.status === 400 || error.status === 422) {
      status(destination, "입력한 내용을 처리할 수 없습니다. 문구와 글자 수를 확인해 주세요.", true);
    } else {
      status(destination, "요청 결과를 확인하지 못했습니다. 연결을 확인하고 장부를 다시 불러와 주세요.", true);
    }
  }

  async function start(company) {
    await withLock(async () => {
      try {
        const result = await request("session", { company });
        selectedId = null;
        byId("utterance-form").reset();
        status("analysis-result");
        status("notice");
        render(result);
        return "room-title";
      } catch (error) { await reportFailure(error); }
    });
  }

  byId("start-a").onclick = () => start("A");
  byId("start-b").onclick = () => start("B");
  byId("new-project").onclick = () => { status("notice"); showChooser(); byId("welcome-title").focus(); };
  byId("cancel-project").onclick = () => { status("notice"); show("workspace"); byId("new-project").focus(); };
  byId("retry").onclick = () => withLock(load);
  byId("approval-form").onchange = updateChangeField;

  byId("meeting-mic").addEventListener("click", stopAudio);

  byId("sample").onclick = () => withLock(async () => {
    status("notice");
    try {
      const result = await request("rehearsal", {});
      const sample = result.proposals.find((p) => p.source === "sample" && p.status === "open");
      selectedId = sample?.id;
      render(result);
      status("notice", sample ? "준비된 예시를 열었습니다. 두 원문을 확인해 주세요." : "이 예시에서 새로 검토할 제안이 없습니다.");
      return sample ? "review-heading" : "sample";
    } catch (error) { await reportFailure(error); }
  });

  byId("utterance-form").onsubmit = (event) => {
    event.preventDefault();
    const text = byId("utterance").value.trim();
    if (!text) {
      status("analysis-result", "분석할 발언을 입력해 주세요.", true);
      byId("utterance").focus();
      return;
    }
    if (!mayLeaveDraft("입력한 발언을 분석할까요")) return;
    stopAudio();
    void withLock(async () => {
      status("notice");
      status("analysis-result", "AI가 현행 합의와 대조하고 있습니다…");
      try {
        const previous = new Set(ledger.proposals.map((proposal) => proposal.id));
        const result = await request("utterances", { text });
        const candidate = result.proposals.find((p) => p.source === "live" && p.id === result.analysis_proposal_id)
          || result.proposals.find((p) => p.source === "live" && p.text === text);
        if (candidate) selectedId = candidate.id;
        const messages = {
          clarify: "적용 범위를 확인해 주세요. 정식 출시나 특정 행사 등 적용 대상을 발언에 넣고 다시 분석하세요.",
          conflict: candidate ? "현행 합의와 다른 제안이 있습니다. 검토 카드에서 두 원문을 확인해 주세요."
            : "이미 검토한 발언입니다. 이전 판단은 승인 이력에서 확인할 수 있습니다.",
          clear: "입력한 발언에서 현행 합의와 충돌하는 제안을 찾지 못했습니다."
        };
        render(result);
        status("analysis-result", messages[result.analysis] || (candidate ? messages.conflict : "검토할 새 제안이 없습니다."));
        if (result.analysis === "conflict" && result.policy?.mode === "auto_voice"
            && candidate?.id === selectedId && candidate?.status === "open"
            && candidate.id === result.analysis_proposal_id && candidate.verdict === "conflict" && !previous.has(candidate.id)) {
          void playProposal(candidate, result.analysis_against === "decision");
        }
        return candidate ? "review-heading" : "utterance";
      } catch (error) { await reportFailure(error, "analysis-result", true); }
    });
  };

  byId("approval-form").onsubmit = (event) => {
    event.preventDefault();
    const action = document.querySelector('input[name="action"]:checked')?.value;
    const reason = byId("reason").value.trim();
    const agreed = byId("agreed-text").value.trim();
    if (!action || !reason || (action === "change" && !agreed)) {
      status("notice", "판단과 사유를 입력해 주세요. 변경할 때는 새 합의 문구도 필요합니다.", true);
      return;
    }
    const payload = { id: selectedId, action, reason };
    if (action === "change") payload.agreed_text = agreed;
    void withLock(async () => {
      try {
        const result = await request("approve", payload);
        selectedId = null;
        render(result);
        status("notice", action === "defer" ? "제안을 보류했습니다. 다음 회의에서도 다시 검토할 수 있습니다." : actionLabels[action] + " 승인을 장부에 기록했습니다.");
        return action === "defer" ? "deferred-heading" : "history-heading";
      } catch (error) { await reportFailure(error); }
    });
  };

  byId("next-meeting").onclick = () => withLock(async () => {
    try {
      const result = await request("next", {});
      selectedId = null;
      render(result);
      byId("utterance-form").reset();
      status("analysis-result");
      status("notice", result.meeting_number + "차 회의를 시작했습니다. 지난 합의와 승인 이력을 확인하세요.");
      return "room-title";
    } catch (error) { await reportFailure(error); }
  });

  audio.addEventListener("playing", () => {
    byId("play-label").textContent = "재생 멈추기";
    byId("audio-status").textContent = "안내 음성 재생 중";
  });
  audio.addEventListener("pause", () => {
    byId("play-label").textContent = "안내 음성 듣기";
    if (!audio.ended && audio.currentTime > 0) byId("audio-status").textContent = "일시 정지";
  });
  audio.addEventListener("ended", () => {
    byId("play-label").textContent = "안내 음성 다시 듣기";
    byId("audio-status").textContent = "재생 완료";
  });
  audio.addEventListener("error", () => {
    byId("play-label").textContent = "안내 음성 다시 듣기";
    byId("audio-status").textContent = "음성을 재생하지 못했습니다. 원문 카드에서 내용을 확인해 주세요.";
  });
  async function playProposal(proposal, useDecisionVoice) {
    stopAudio();
    const controller = new AbortController();
    playbackRequest = controller;
    try {
      let kind, blob;
      if (proposal.source === "sample") {
        kind = "sample";
        audio.src = sampleVoice;
      } else {
        // An exception's evidence can differ from the current official decision.
        const ready = useDecisionVoice && preparedVoice?.blob && preparedVoice.company === ledger.company
          && preparedVoice.revision === ledger.revision && proposal.revision === ledger.revision
          && preparedVoice.text === proposal.old_quote
          && preparedVoice.text === proposal.prior;
        kind = ready ? "decision" : "proposal";
        status("audio-status", "안내 음성을 준비하고 있습니다.");
        blob = ready ? preparedVoice.blob : await fetchVoice("", { id: proposal.id }, controller.signal);
        if (controller.signal.aborted || selectedId !== proposal.id) return;
        playbackUrl = URL.createObjectURL(blob);
        audio.src = ready && preparedVoice.startAt > 0
          ? playbackUrl + "#t=" + preparedVoice.startAt.toFixed(3) : playbackUrl;
        if (ready) byId("audio-transcript").textContent = "이번 발언과 다른 기존 합의 · " + proposal.old_quote;
        else byId("audio-transcript").textContent = proposal.say;
      }
      audio.dataset.voiceKind = kind;
      await audio.play();
    } catch (error) {
      if (!controller.signal.aborted) {
        status("audio-status", "안내를 재생하지 못했습니다. 카드를 확인하거나 듣기 버튼을 눌러 주세요.", true);
      }
    }
  }

  byId("play-audio").onclick = () => {
    if (!audio.paused) { audio.pause(); return; }
    if (audio.dataset.voiceKind && audio.currentTime > 0 && !audio.ended) {
      void audio.play().catch(() => status("audio-status", "재생을 계속할 수 없습니다. 카드를 확인해 주세요.", true));
      return;
    }
    const proposal = ledger?.proposals.find(p => p.id === selectedId);
    if (proposal) void playProposal(proposal, false);
  };

  void withLock(load);
})();
