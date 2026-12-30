const form = document.querySelector("#download-form");
const urlInput = document.querySelector("#url");
const downloadButton = document.querySelector("#download-button");
const statusMessage = document.querySelector("#status-message");
const statusChip = document.querySelector("#status-chip");
const detectedLabel = document.querySelector("#detected-label");
const progressFill = document.querySelector("#progress-fill");
const progressTrack = document.querySelector(".progress-track");
const mediaCard = document.querySelector("#media-card");
const openFolderButton = document.querySelector("#open-folder-button");
const retryDialog = document.querySelector("#retry-dialog");
const retryDescription = document.querySelector("#retry-description");
const retryMessage = document.querySelector("#retry-message");
const retryCancel = document.querySelector("#retry-cancel");
const retryConfirm = document.querySelector("#retry-confirm");
const setupPanel = document.querySelector("#setup-panel");
const staticPanel = document.querySelector("#static-panel");
const setupButton = document.querySelector("#setup-button");
const staticPlatformStep = document.querySelector("#static-platform-step");
const setupSummary = document.querySelector("#setup-summary");
const ytDlpStatus = document.querySelector("#yt-dlp-status");
const ffmpegStatus = document.querySelector("#ffmpeg-status");
const setupSteps = document.querySelector("#setup-steps");
const setupRecheck = document.querySelector("#setup-recheck");
const mediaImage = document.querySelector("#media-image");
const mediaArtPlaceholder = document.querySelector("#media-art-placeholder");
const mediaKind = document.querySelector("#media-kind");
const mediaState = document.querySelector("#media-state");
const mediaTitle = document.querySelector("#media-title");
const mediaCreator = document.querySelector("#media-creator");
const mediaDetails = document.querySelector("#media-details");
const connection = document.querySelector("#connection");
const connectionText = document.querySelector("#connection-text");
const localNotice = document.querySelector("#local-notice");
const settingsForm = document.querySelector("#settings-form");
const mixDirInput = document.querySelector("#mix-dir");
const playlistDirInput = document.querySelector("#playlist-dir");
const settingsMessage = document.querySelector("#settings-message");
const saveSettingsButton = document.querySelector("#save-settings");

const isLocalHost = ["localhost", "127.0.0.1"].includes(window.location.hostname);

function showView(view) {
  document.querySelectorAll(".module").forEach((module) => {
    module.classList.toggle("is-active", module.id === `${view}-module`);
  });
  document.querySelectorAll("[data-view]").forEach((control) => {
    if (control.classList.contains("nav-tab") || control.classList.contains("wordmark")) {
      control.classList.toggle("is-active", control.dataset.view === view);
    }
  });
}

document.querySelectorAll("[data-view]").forEach((control) => {
  control.addEventListener("click", () => showView(control.dataset.view));
});

async function checkLocalApp() {
  if (!isLocalHost) {
    setupPanel.hidden = true;
    staticPanel.hidden = false;
    connectionText.textContent = "Static preview";
    localNotice.hidden = false;
    downloadButton.disabled = true;
    saveSettingsButton.disabled = true;
    statusMessage.textContent = "Downloads are available only from the local app";
    return;
  }
  staticPanel.hidden = true;
  try {
    const health = await fetch("/api/health");
    if (!health.ok) throw new Error("Local app unavailable");
    const healthInfo = await health.json();
    const response = await fetch("/api/settings");
    if (!response.ok) throw new Error("Settings unavailable");
    const folders = await response.json();
    mixDirInput.value = folders.mix_dir;
    playlistDirInput.value = folders.playlist_dir;
    connection.classList.add("is-online");
    const dependencies = healthInfo.dependencies || {};
    const missing = Object.entries(dependencies).filter(([, available]) => !available).map(([name]) => name);
    if (missing.length) {
      connectionText.textContent = "Setup";
      downloadButton.disabled = true;
      setupPanel.hidden = false;
      setupSummary.textContent = `Install ${missing.map((name) => name === "yt_dlp" ? "yt-dlp" : "FFmpeg").join(" and ")} once, then check again.`;
      ytDlpStatus.textContent = dependencies.yt_dlp ? "Ready" : "Missing";
      ffmpegStatus.textContent = dependencies.ffmpeg ? "Ready" : "Missing";
      renderSetupSteps(missing);
    } else {
      connectionText.textContent = "Local";
      downloadButton.disabled = false;
      setupPanel.hidden = true;
    }
  } catch {
    setupPanel.hidden = true;
    connectionText.textContent = "Offline";
    localNotice.hidden = false;
    downloadButton.disabled = true;
    saveSettingsButton.disabled = true;
    statusMessage.textContent = "Start the local app, then reload";
  }
}

function renderSetupSteps(missing) {
  const platform = navigator.platform.toLowerCase();
  const windows = platform.includes("win");
  const mac = platform.includes("mac");
  const steps = [];
  if (missing.includes("yt_dlp")) {
    if (windows) steps.push({ label: "Install yt-dlp", command: 'py -m pip install -U "yt-dlp[default]"' });
    else if (mac) steps.push({ label: "Install yt-dlp", command: "brew install yt-dlp" });
    else steps.push({ label: "Install or update yt-dlp", command: 'python3 -m pip install --user -U "yt-dlp[default]"', link: "https://github.com/yt-dlp/yt-dlp/wiki/Installation" });
  }
  if (missing.includes("ffmpeg")) {
    if (mac) steps.push({ label: "Install FFmpeg", command: "brew install ffmpeg" });
    else if (windows) steps.push({ label: "Install FFmpeg and add its bin folder to PATH", link: "https://ffmpeg.org/download.html" });
    else steps.push({ label: "Install FFmpeg with your Linux package manager", link: "https://ffmpeg.org/download.html" });
  }
  setupSteps.replaceChildren();
  steps.forEach((step) => {
    const item = document.createElement("li");
    const label = document.createElement("span");
    label.textContent = step.label;
    item.append(label);
    if (step.command) {
      const command = document.createElement("code");
      command.textContent = step.command;
      item.append(command);
    }
    if (step.link) {
      const link = document.createElement("a");
      link.href = step.link;
      link.target = "_blank";
      link.rel = "noreferrer";
      link.textContent = "Download instructions";
      item.append(link);
    }
    setupSteps.append(item);
  });
}

setupRecheck.addEventListener("click", () => checkLocalApp());

function showStatus(status, message, progress = 0) {
  statusChip.textContent = status === "done" ? "Complete" : status === "partial" ? "Partial" : status === "error" ? "Failed" : status === "running" ? "Working" : status;
  statusChip.classList.toggle("is-error", status === "error");
  statusMessage.textContent = message;
  progressFill.style.width = `${progress}%`;
  progressTrack.setAttribute("aria-valuenow", String(Math.round(progress)));
  if (!mediaCard.hidden) {
    mediaState.textContent = status === "done" ? "Saved to library" : status === "partial" ? "Partially saved" : status === "error" ? "Not saved" : ["queued", "running"].includes(status) ? "Downloading" : "Ready";
  }
}

function formatDuration(seconds) {
  const total = Math.floor(seconds);
  const minutes = Math.floor(total / 60);
  const remainder = total % 60;
  return minutes >= 60
    ? `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`
    : `${minutes}:${String(remainder).padStart(2, "0")}`;
}

function showMedia(media) {
  if (!media || !media.title) return;
  const isPlaylist = media.type === "playlist";
  mediaKind.textContent = isPlaylist ? "PLAYLIST" : "TRACK";
  mediaState.textContent = "Downloading";
  mediaTitle.textContent = media.title;
  mediaCreator.textContent = media.creator || (isPlaylist ? "Playlist" : "Unknown artist");
  mediaDetails.replaceChildren();
  const details = isPlaylist
    ? [media.item_count ? `${media.item_count} tracks` : null, "MP3 collection"]
    : [media.duration ? formatDuration(media.duration) : null, media.album || null, "MP3 audio"];
  details.filter(Boolean).forEach((detail) => {
    const item = document.createElement("span");
    item.textContent = detail;
    mediaDetails.append(item);
  });
  mediaImage.hidden = true;
  mediaImage.removeAttribute("src");
  mediaImage.alt = "";
  mediaArtPlaceholder.hidden = false;
  if (typeof media.thumbnail === "string") {
    try {
      const thumbnail = new URL(media.thumbnail);
      if (["https:", "http:"].includes(thumbnail.protocol)) {
        mediaImage.src = thumbnail.href;
        mediaImage.alt = `${media.title} cover art`;
        mediaImage.onload = () => {
          mediaImage.hidden = false;
          mediaArtPlaceholder.hidden = true;
        };
      }
    } catch {
      mediaImage.removeAttribute("src");
    }
  }
  mediaCard.hidden = false;
}

function promptRetry(jobId, errorMessage) {
  retryDialog.dataset.jobId = jobId;
  retryDescription.textContent = errorMessage || "The download failed. Check the link and try again.";
  retryMessage.textContent = "";
  retryMessage.classList.remove("is-error");
  if (!retryDialog.open) retryDialog.showModal();
}

async function saveFolders(folders) {
  const response = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(folders),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Could not save folders");
  mixDirInput.value = result.mix_dir;
  playlistDirInput.value = result.playlist_dir;
  return result;
}

settingsForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  saveSettingsButton.disabled = true;
  settingsMessage.classList.remove("is-error");
  settingsMessage.textContent = "Saving configuration...";
  try {
    await saveFolders({ mix_dir: mixDirInput.value.trim(), playlist_dir: playlistDirInput.value.trim() });
    settingsMessage.textContent = "Configuration saved";
  } catch (error) {
    settingsMessage.classList.add("is-error");
    settingsMessage.textContent = error.message;
  } finally {
    saveSettingsButton.disabled = false;
  }
});

document.querySelectorAll(".folder-picker").forEach((button) => {
  button.addEventListener("click", async () => {
    const kind = button.dataset.kind;
    const input = kind === "mix" ? mixDirInput : playlistDirInput;
    button.disabled = true;
    settingsMessage.classList.remove("is-error");
    settingsMessage.textContent = "Opening folder browser...";
    try {
      const response = await fetch("/api/pick-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind }),
      });
      if (response.status === 204) {
        settingsMessage.textContent = "No folder selected";
        return;
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not open folder browser");
      input.value = result.path;
      await saveFolders({ mix_dir: mixDirInput.value.trim(), playlist_dir: playlistDirInput.value.trim() });
      settingsMessage.textContent = "Folder selected and saved";
    } catch (error) {
      settingsMessage.classList.add("is-error");
      settingsMessage.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
});

document.querySelectorAll(".folder-default").forEach((button) => {
  button.addEventListener("click", async () => {
    const input = button.dataset.kind === "mix" ? mixDirInput : playlistDirInput;
    const key = button.dataset.kind === "mix" ? "mix_dir" : "playlist_dir";
    button.disabled = true;
    settingsMessage.classList.remove("is-error");
    settingsMessage.textContent = "Restoring default folder...";
    try {
      const response = await fetch("/api/settings/defaults");
      const defaults = await response.json();
      if (!response.ok) throw new Error(defaults.error || "Could not load default folders");
      input.value = defaults[key];
      await saveFolders({ mix_dir: mixDirInput.value.trim(), playlist_dir: playlistDirInput.value.trim() });
      settingsMessage.textContent = "Default folder restored";
    } catch (error) {
      settingsMessage.classList.add("is-error");
      settingsMessage.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
});

async function watchJob(jobId) {
  const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`);
  const job = await response.json();
  const message = job.recovering_index
    ? `Searching for a matching upload for track ${job.recovering_index} · ${Math.round(job.progress || 0)}% of collection`
    : job.total_items && job.current_item && job.status === "running"
      ? `Track ${job.current_item} of ${job.total_items} · ${Math.round(job.progress || 0)}% of collection complete`
      : job.message;
  showStatus(job.status, message, job.progress || 0);
  if (["done", "partial", "error"].includes(job.status)) {
    downloadButton.disabled = false;
    downloadButton.querySelector("span").textContent = job.status === "done" ? "Download" : "Try again";
    if (["done", "partial"].includes(job.status)) {
      detectedLabel.textContent = job.status === "done" ? "COMPLETE" : "PARTIAL";
      if (job.status === "done") urlInput.value = "";
      openFolderButton.querySelector("span").textContent = job.media?.type === "playlist" ? "Open playlist folder" : "Open track folder";
      openFolderButton.dataset.jobId = jobId;
      openFolderButton.hidden = false;
    }
    if (["error", "partial"].includes(job.status)) {
      downloadButton.dataset.retryJobId = jobId;
      downloadButton.dataset.retryUrl = downloadButton.dataset.requestUrl || urlInput.value.trim();
      promptRetry(jobId, job.message);
    }
    return;
  }
  window.setTimeout(() => watchJob(jobId).catch(() => {
    showStatus("error", "Lost connection to the local app");
    downloadButton.disabled = false;
  }), 900);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!form.reportValidity()) return;
  if (downloadButton.dataset.retryJobId && urlInput.value.trim() === downloadButton.dataset.retryUrl) {
    promptRetry(downloadButton.dataset.retryJobId);
    return;
  }
  delete downloadButton.dataset.retryJobId;
  delete downloadButton.dataset.retryUrl;
  openFolderButton.hidden = true;
  delete openFolderButton.dataset.jobId;
  downloadButton.disabled = true;
  downloadButton.dataset.requestUrl = urlInput.value.trim();
  downloadButton.querySelector("span").textContent = "Checking";
  detectedLabel.textContent = "IDENTIFYING";
  showStatus("running", "Checking link type");
  try {
    const response = await fetch("/api/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: urlInput.value.trim() }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not start download");
    detectedLabel.textContent = result.type === "playlist" ? "PLAYLIST" : "SINGLE TRACK";
    showMedia(result.media);
    showStatus("queued", `Saving to ${result.destination}`);
    downloadButton.querySelector("span").textContent = "Downloading";
    await watchJob(result.id);
  } catch (error) {
    detectedLabel.textContent = "NOT STARTED";
    showStatus("error", error.message);
    downloadButton.disabled = false;
    downloadButton.querySelector("span").textContent = "Try again";
  }
});

retryCancel.addEventListener("click", () => retryDialog.close());

retryConfirm.addEventListener("click", async () => {
  const jobId = retryDialog.dataset.jobId;
  if (!jobId) return;
  retryConfirm.disabled = true;
  retryMessage.textContent = "Removing files from the failed attempt...";
  retryMessage.classList.remove("is-error");
  try {
    const response = await fetch("/api/retry", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_id: jobId }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not retry this download");
    retryDialog.close();
    delete downloadButton.dataset.retryJobId;
    delete downloadButton.dataset.retryUrl;
    openFolderButton.hidden = true;
    downloadButton.disabled = true;
    downloadButton.querySelector("span").textContent = "Downloading";
    detectedLabel.textContent = result.type === "playlist" ? "PLAYLIST" : "SINGLE TRACK";
    showStatus("queued", `Retrying in ${result.destination}`);
    await watchJob(result.id);
  } catch (error) {
    retryMessage.textContent = error.message;
    retryMessage.classList.add("is-error");
  } finally {
    retryConfirm.disabled = false;
  }
});

openFolderButton.addEventListener("click", async () => {
  const jobId = openFolderButton.dataset.jobId;
  if (!jobId) return;
  openFolderButton.disabled = true;
  mediaState.textContent = "Opening folder";
  try {
    const response = await fetch("/api/open-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_id: jobId }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not open the download folder");
    mediaState.textContent = "Folder opened";
  } catch (error) {
    mediaState.textContent = error.message;
  } finally {
    openFolderButton.disabled = false;
  }
});

checkLocalApp();

setupButton.addEventListener("click", async () => {
  if (!isLocalHost) {
    staticPanel.hidden = false;
    setupPanel.hidden = true;
    window.scrollTo({ top: staticPanel.offsetTop, behavior: "smooth" });
    return;
  }

  staticPanel.hidden = true;
  await checkLocalApp();
  if (setupPanel.hidden) {
    setupSummary.textContent = "Everything is ready. Paste a link to start downloading.";
    ytDlpStatus.textContent = "Ready";
    ffmpegStatus.textContent = "Ready";
  }
  setupPanel.hidden = false;
  window.scrollTo({ top: setupPanel.offsetTop, behavior: "smooth" });
});