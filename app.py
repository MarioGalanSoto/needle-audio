import json
import importlib.util
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import unicodedata
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).parent
SITE = ROOT / "site"
HOST = "127.0.0.1"
PORT = 8765
SETTINGS_LOCK = threading.Lock()
FOLDERS = None
JOBS = {}
JOBS_LOCK = threading.Lock()


def default_music_dir():
    configured = os.environ.get("XDG_MUSIC_DIR")
    return Path(configured).expanduser() if configured else Path.home() / "Music"


def settings_file():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "NeedleAudio" / "settings.json"


def default_folders():
    music = default_music_dir()
    return {"mix_dir": str(music / "MIX"), "playlist_dir": str(music)}


def load_folders():
    try:
        saved = json.loads(settings_file().read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            old_music_dir = saved.get("music_dir")
            defaults = default_folders()
            old_mix_dir = str(Path(old_music_dir).expanduser() / "MIX") if old_music_dir else defaults["mix_dir"]
            return {
                "mix_dir": str(Path(saved.get("mix_dir", old_mix_dir)).expanduser()),
                "playlist_dir": str(Path(saved.get("playlist_dir", old_music_dir or defaults["playlist_dir"])).expanduser()),
            }
    except (OSError, TypeError, ValueError, AttributeError):
        pass
    return default_folders()


FOLDERS = load_folders()


def yt_dlp_command():
    try:
        if importlib.util.find_spec("yt_dlp"):
            return [sys.executable, "-m", "yt_dlp"]
    except (ImportError, ModuleNotFoundError, ValueError):
        pass
    executable = shutil.which("yt-dlp")
    if executable:
        return [executable]
    return []


def dependency_status():
    return {"yt_dlp": bool(yt_dlp_command()), "ffmpeg": bool(shutil.which("ffmpeg"))}


def save_folders(values):
    global FOLDERS
    folders = {}
    for key in ("mix_dir", "playlist_dir"):
        value = values.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Choose both download folders")
        folder = Path(value).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        if not folder.is_dir():
            raise ValueError("Choose folders, not files")
        folders[key] = str(folder.resolve())
    config = settings_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    temporary = config.with_suffix(".tmp")
    temporary.write_text(json.dumps(folders, indent=2), encoding="utf-8")
    temporary.replace(config)
    with SETTINGS_LOCK:
        FOLDERS = folders
    return dict(folders)


def choose_folder():
    if sys.platform == "win32":
        powershell = shutil.which("powershell") or shutil.which("pwsh")
        if not powershell:
            raise RuntimeError("PowerShell is required for the Windows folder picker")
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$dialog = New-Object System.Windows.Forms.FolderBrowserDialog; "
            "if ($dialog.ShowDialog() -eq 'OK') { $dialog.SelectedPath }"
        )
        result = subprocess.run([powershell, "-NoProfile", "-STA", "-Command", script], capture_output=True, text=True, timeout=180)
    elif sys.platform == "darwin":
        result = subprocess.run(
            ["osascript", "-e", 'POSIX path of (choose folder with prompt "Choose a download folder")'],
            capture_output=True,
            text=True,
            timeout=180,
        )
    else:
        zenity = shutil.which("zenity")
        kdialog = shutil.which("kdialog")
        if zenity:
            result = subprocess.run([zenity, "--file-selection", "--directory", "--title=Choose a download folder"], capture_output=True, text=True, timeout=180)
        elif kdialog:
            result = subprocess.run([kdialog, "--getexistingdirectory", str(Path.home())], capture_output=True, text=True, timeout=180)
        else:
            raise RuntimeError("Install zenity or kdialog to use the folder picker, or enter a path manually")
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return str(Path(result.stdout.strip()).expanduser().resolve())


def open_download_folder(folder):
    if sys.platform == "win32":
        os.startfile(str(folder))
        return
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    executable = shutil.which(opener)
    if not executable:
        raise RuntimeError(f"Could not find {opener} to open the download folder")
    subprocess.Popen([executable, str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def register_output_file(job_id, raw_path, destination):
    candidate = Path(raw_path.strip().strip("\"'"))
    if not candidate.is_absolute():
        candidate = destination / candidate
    base = destination.resolve()
    candidate = candidate.resolve()
    if candidate == base or not candidate.is_relative_to(base):
        return None
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            output_files = job.setdefault("output_files", [])
            if str(candidate) not in output_files:
                output_files.append(str(candidate))
    return str(candidate)


def remove_failed_outputs(job):
    destination = Path(job["destination"]).resolve()
    for raw_path in job.get("output_files", []):
        target = Path(raw_path).resolve()
        if target == destination or not target.is_relative_to(destination):
            continue
        for path in (target, Path(f"{target}.part"), Path(f"{target}.ytdl")):
            if path.is_file() or path.is_symlink():
                path.unlink()


def safe_folder_name(value):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(value or "")).strip(" .")
    if name.casefold() in {"", "na", "n/a", "n_a", "none", "unknown"}:
        return "MIX"
    if name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        name = f"_{name}"
    return name[:120]


def thumbnail_url(info):
    if not isinstance(info, dict):
        return None
    candidates = [info.get("thumbnail")]
    thumbnails = info.get("thumbnails") or []
    candidates.extend(item.get("url") for item in reversed(thumbnails) if isinstance(item, dict))
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        parsed = urlsplit(candidate)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            return candidate
    return None


def collection_progress(completed_count, item_percent, total_items):
    total = max(int(total_items), 1)
    completed = min(max(int(completed_count), 0), total)
    percent = min(max(float(item_percent), 0), 100)
    return round(((completed + percent / 100) / total) * 100, 1)


def playlist_output_indices(destination):
    indices = set()
    for path in destination.iterdir():
        if not path.is_file() or path.suffix.casefold() != ".mp3":
            continue
        match = re.match(r"^(\d+)\s+-\s+", path.name)
        if match:
            indices.add(int(match.group(1)))
    return indices


def saved_playlist_indices(destination, recorded_files):
    indices = playlist_output_indices(destination)
    for raw_path in recorded_files:
        match = re.match(r"^(\d+)\s+-\s+", Path(raw_path).name)
        if match:
            indices.add(int(match.group(1)))
    return indices


def normalized_words(value):
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").casefold()
    return re.findall(r"[a-z0-9]+", ascii_text)


def contains_word_sequence(words, phrase):
    if not phrase or len(phrase) > len(words):
        return False
    return any(words[index:index + len(phrase)] == phrase for index in range(len(words) - len(phrase) + 1))


def playlist_item_metadata(url, playlist_index):
    result = subprocess.run(
        [
            *yt_dlp_command(),
            "--flat-playlist",
            "--playlist-items",
            str(playlist_index),
            "--dump-single-json",
            "--no-warnings",
            "--skip-download",
            url,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        metadata = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    entries = metadata.get("entries") or []
    return next((entry for entry in entries if isinstance(entry, dict)), None)


def matching_upload(item, artist, candidates):
    expected_title = normalized_words(item.get("title"))
    item_artist = item.get("artist") or item.get("album_artist") or item.get("creator") or item.get("uploader") or item.get("channel")
    expected_artist = normalized_words(item_artist or artist)
    if not expected_title or not expected_artist:
        return None
    rejected_words = {"remix", "cover", "karaoke", "instrumental", "live", "session", "backstage", "slowed", "sped", "reaction"}
    source_duration = item.get("duration")
    matches = []
    for candidate in candidates:
        if not isinstance(candidate, dict) or candidate.get("availability") not in {None, "public", "unlisted"}:
            continue
        if str(candidate.get("id")) == str(item.get("id")):
            continue
        candidate_title = normalized_words(candidate.get("title"))
        if not contains_word_sequence(candidate_title, expected_title) or rejected_words.intersection(candidate_title):
            continue
        candidate_artist = normalized_words(" ".join(str(candidate.get(key) or "") for key in ("artist", "album_artist", "uploader", "channel")))
        if not all(token in candidate_artist for token in expected_artist):
            continue
        candidate_duration = candidate.get("duration")
        if isinstance(source_duration, (int, float)) and isinstance(candidate_duration, (int, float)):
            if abs(source_duration - candidate_duration) > max(12, source_duration * 0.1):
                continue
        candidate_url = candidate.get("webpage_url") or candidate.get("original_url")
        if not isinstance(candidate_url, str) or urlsplit(candidate_url).scheme not in {"http", "https"}:
            continue
        duration_delta = abs(source_duration - candidate_duration) if isinstance(source_duration, (int, float)) and isinstance(candidate_duration, (int, float)) else float("inf")
        matches.append((duration_delta, candidate, candidate_url))
    if not matches:
        return None
    _, candidate, candidate_url = min(matches, key=lambda match: match[0])
    return candidate, candidate_url


def search_matching_upload(item, artist):
    title = str(item.get("title") or "").strip()
    search_artist = str(item.get("artist") or item.get("album_artist") or item.get("creator") or item.get("uploader") or item.get("channel") or artist or "").strip()
    if not title or not search_artist:
        return None
    query = f"ytsearch5:{title} {search_artist}"
    result = subprocess.run(
        [*yt_dlp_command(), "--dump-single-json", "--no-warnings", "--skip-download", query],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        metadata = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    return matching_upload(item, artist, metadata.get("entries") or [])


def recover_playlist_item(job_id, url, playlist_index, artist, destination, total_items):
    with JOBS_LOCK:
        job = JOBS[job_id]
        job["current_item"] = playlist_index
        job["recovering_index"] = playlist_index
        job["message"] = f"Searching for a matching upload for playlist item {playlist_index}"
    item = playlist_item_metadata(url, playlist_index)
    if not item:
        return None, "Could not read playlist item metadata"
    match = search_matching_upload(item, artist)
    if not match:
        return None, "No sufficiently close public title/artist match was found"
    candidate, candidate_url = match
    output = str(destination / f"{playlist_index:02d} - %(title)s.%(ext)s")
    command = [
        *yt_dlp_command(),
        "--newline",
        "--progress",
        "--no-warnings",
        "-x",
        "--audio-format",
        "mp3",
        "--audio-quality",
        "0",
        "--add-metadata",
        "--embed-thumbnail",
        "--print",
        "before_dl:RECOVERY_START:%(filepath)s",
        "--print",
        "after_move:RECOVERED:%(filepath)s",
        "--progress-template",
        "download:RECOVER_PROGRESS:%(progress._percent)s",
        "-o",
        output,
        "--no-playlist",
        candidate_url,
    ]
    with JOBS_LOCK:
        job = JOBS[job_id]
        job["current_item"] = playlist_index
        job["message"] = f"Downloading a matching upload for playlist item {playlist_index}: {item.get('title', 'Unknown title')}"
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        recovered_path = None
        failure = None
        for line in process.stdout:
            clean_line = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
            start = re.match(r"RECOVERY_START:(.*)", clean_line)
            recovered = re.match(r"RECOVERED:(.*)", clean_line)
            progress = re.search(r"RECOVER_PROGRESS:([\d.]+)", clean_line)
            error = re.search(r"ERROR:\s*(.+)", clean_line, re.IGNORECASE)
            if start:
                register_output_file(job_id, start.group(1), destination)
            if recovered:
                recovered_path = register_output_file(job_id, recovered.group(1), destination)
                if recovered_path:
                    with JOBS_LOCK:
                        job = JOBS[job_id]
                        downloaded_files = job.setdefault("downloaded_files", [])
                        if recovered_path not in downloaded_files:
                            downloaded_files.append(recovered_path)
            if progress:
                try:
                    item_percent = float(progress.group(1))
                except ValueError:
                    item_percent = 0
                with JOBS_LOCK:
                    completed_count = len(JOBS[job_id].get("downloaded_files", []))
                    JOBS[job_id]["progress"] = max(
                        JOBS[job_id]["progress"],
                        collection_progress(completed_count, item_percent, total_items),
                    )
            if error:
                failure = error.group(1).strip()[:300]
        exit_code = process.wait()
    except OSError as error:
        return None, str(error)
    if exit_code != 0 or not recovered_path:
        return None, failure or "Matching upload did not produce an MP3 file"
    with JOBS_LOCK:
        JOBS[job_id].pop("recovering_index", None)
    return {"index": playlist_index, "title": str(candidate.get("title") or item.get("title") or "Unknown title")}, None


def inspect_url(url):
    result = subprocess.run(
        [
            *yt_dlp_command(),
            "--playlist-end",
            "2",
            "--dump-single-json",
            "--no-warnings",
            "--skip-download",
            url,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        detail = result.stderr.strip().splitlines()
        raise ValueError(detail[-1] if detail else "Could not inspect this link")
    try:
        metadata = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ValueError("Could not read the link information") from error
    entries = metadata.get("entries")
    is_playlist = metadata.get("_type") in {"playlist", "multi_video"} or isinstance(entries, list)
    title = metadata.get("playlist_title") or metadata.get("title")
    first_entry = next((entry for entry in entries or [] if isinstance(entry, dict)), {})
    thumbnail = thumbnail_url(first_entry) if is_playlist else thumbnail_url(metadata)
    if is_playlist and not thumbnail:
        thumbnail = thumbnail_url(metadata)
    creator = (
        first_entry.get("artist")
        or first_entry.get("album_artist")
        or metadata.get("artist")
        or metadata.get("album_artist")
        or first_entry.get("creator")
        or first_entry.get("uploader")
        or first_entry.get("channel")
        or metadata.get("creator")
        or metadata.get("playlist_uploader")
        or metadata.get("uploader")
        or metadata.get("channel")
    )
    duration = metadata.get("duration") if not is_playlist else None
    item_count = metadata.get("playlist_count") or metadata.get("n_entries") or metadata.get("entries_count") if is_playlist else None
    media = {
        "type": "playlist" if is_playlist else "track",
        "title": str(title or "Untitled")[:240],
        "creator": str(creator)[:160] if creator else None,
        "thumbnail": thumbnail,
        "duration": duration if isinstance(duration, (int, float)) and duration > 0 else None,
        "album": str(metadata["album"])[:160] if not is_playlist and metadata.get("album") else None,
        "item_count": item_count if isinstance(item_count, int) and item_count > 0 else None,
    }
    return is_playlist, safe_folder_name(title), media


def run_download(job_id, url, playlist, playlist_title, mix_dir, playlist_dir, item_count=None):
    if playlist:
        destination = playlist_dir / playlist_title
        output = str(destination / "%(playlist_index)s - %(title)s.%(ext)s")
        arguments = ["--yes-playlist"]
        message = f"Playlist saved to {destination}"
    else:
        destination = mix_dir
        output = str(destination / "%(title)s.%(ext)s")
        arguments = ["--no-playlist"]
        message = f"Track saved to {destination}"

    command = [
        *yt_dlp_command(),
        "--newline",
        "--progress",
        "--ignore-errors" if playlist else "--no-warnings",
        "-x",
        "--audio-format",
        "mp3",
        "--audio-quality",
        "0",
        "--add-metadata",
        "--embed-thumbnail",
        "--print",
        "before_dl:ITEM_START:%(playlist_index)s:%(playlist_count)s:%(filepath)s",
        "--print",
        "after_move:ITEM_DONE:%(filepath)s",
        "--progress-template",
        "download:ITEM_PROGRESS:%(info.playlist_index)s:%(progress._percent)s",
        "-o",
        output,
        *arguments,
        url,
    ]

    try:
        current_item = 1
        total_items = item_count if playlist and isinstance(item_count, int) and item_count > 0 else None
        completed_item_indices = set()
        failure_messages = []
        destination.mkdir(parents=True, exist_ok=True)
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        with JOBS_LOCK:
            JOBS[job_id]["status"] = "running"
        for line in process.stdout:
            clean_line = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
            if not clean_line:
                continue
            progress = None
            item_start = re.match(r"ITEM_START:(\d+|NA):(\d+|NA):(.*)", clean_line)
            item_done = re.match(r"ITEM_DONE:(.*)", clean_line)
            item_progress = re.match(r"ITEM_PROGRESS:(\d+|NA):([\d.]+)", clean_line)
            if item_start:
                if item_start.group(1).isdigit():
                    current_item = int(item_start.group(1))
                if item_start.group(2).isdigit():
                    total_items = int(item_start.group(2))
                register_output_file(job_id, item_start.group(3), destination)
                if playlist and total_items:
                    progress = collection_progress(len(completed_item_indices), 0, total_items)
            elif item_done:
                completed_path = register_output_file(job_id, item_done.group(1), destination)
                if completed_path:
                    match = re.match(r"^(\d+)\s+-\s+", Path(completed_path).name)
                    completed_index = int(match.group(1)) if match else current_item
                    completed_item_indices.add(completed_index)
                    with JOBS_LOCK:
                        downloaded_files = JOBS[job_id].setdefault("downloaded_files", [])
                        if completed_path not in downloaded_files:
                            downloaded_files.append(completed_path)
                        completed_count = len(downloaded_files)
                    if playlist and total_items:
                        progress = collection_progress(len(completed_item_indices), 0, total_items)
                    else:
                        progress = None
                else:
                    progress = None
            elif "Destination:" in clean_line:
                register_output_file(job_id, clean_line.split("Destination:", 1)[1], destination)
            elif Path(clean_line).is_absolute():
                register_output_file(job_id, clean_line, destination)
            else:
                progress = None
            error_match = re.search(r"ERROR:\s*(.+)", clean_line, re.IGNORECASE)
            if error_match:
                detail = error_match.group(1).strip()[:300]
                if detail not in failure_messages:
                    failure_messages.append(detail)
            percentage = re.search(r"(\d+(?:\.\d+)?)%", clean_line)
            item_position = re.search(r"Downloading item\s+(\d+)\s+of\s+(\d+)", clean_line, re.IGNORECASE)
            if playlist and item_progress:
                if item_progress.group(1).isdigit():
                    current_item = int(item_progress.group(1))
                try:
                    item_percent = float(item_progress.group(2))
                except ValueError:
                    item_percent = 0
                progress = collection_progress(len(completed_item_indices), item_percent, total_items or item_count or 1)
            elif playlist and item_position:
                current_item = int(item_position.group(1))
                total_items = int(item_position.group(2))
                progress = collection_progress(len(completed_item_indices), 0, total_items)
            elif percentage and playlist and total_items:
                progress = collection_progress(len(completed_item_indices), float(percentage.group(1)), total_items)
            elif percentage and not playlist:
                progress = min(float(percentage.group(1)), 100)
            with JOBS_LOCK:
                JOBS[job_id]["message"] = clean_line[-180:]
                if progress is not None:
                    JOBS[job_id]["progress"] = max(JOBS[job_id]["progress"], progress)
                if playlist and total_items:
                    JOBS[job_id]["total_items"] = total_items
                    JOBS[job_id]["current_item"] = current_item
        exit_code = process.wait()
        expected_count = total_items or item_count
        recovered_items = []
        if playlist and isinstance(expected_count, int) and expected_count > 0:
            with JOBS_LOCK:
                recorded_files = list(JOBS[job_id].get("downloaded_files", []))
                artist = JOBS[job_id].get("media", {}).get("creator")
            missing_before_recovery = sorted(set(range(1, expected_count + 1)) - saved_playlist_indices(destination, recorded_files))
            for playlist_index in missing_before_recovery:
                result, recovery_error = recover_playlist_item(
                    job_id,
                    url,
                    playlist_index,
                    artist,
                    destination,
                    expected_count,
                )
                if result:
                    recovered_items.append(result)
                else:
                    failure_messages.append(f"Item {playlist_index} recovery failed: {recovery_error}")
        with JOBS_LOCK:
            JOBS[job_id].pop("recovering_index", None)
        failed = exit_code != 0 or bool(failure_messages)
        if failure_messages:
            summary = "; ".join(failure_messages[:3])
            remaining = len(failure_messages) - 3
            if remaining > 0:
                summary += f"; and {remaining} more error(s)"
        else:
            summary = "Download failed. Check the URL and try again."
        with JOBS_LOCK:
            job = JOBS[job_id]
            marker_count = len(job.get("downloaded_files", []))
            try:
                saved_indices = saved_playlist_indices(destination, job.get("downloaded_files", [])) if playlist else set()
            except OSError:
                saved_indices = set()
            if playlist and isinstance(expected_count, int) and expected_count > 0:
                missing_indices = sorted(set(range(1, expected_count + 1)) - saved_indices)
                downloaded_count = expected_count - len(missing_indices)
            else:
                missing_indices = []
                downloaded_count = marker_count
            all_items_saved = playlist and isinstance(expected_count, int) and expected_count > 0 and not missing_indices
            incomplete = playlist and isinstance(expected_count, int) and expected_count > 0 and bool(missing_indices)
            complete_with_warning = bool(all_items_saved and failed)
            failed = bool(failed or incomplete) and not complete_with_warning
            partial = failed and playlist and downloaded_count > 0
            job["status"] = "partial" if partial else "error" if failed else "done"
            if not failed:
                job["progress"] = 100
            if complete_with_warning:
                job["progress"] = 100
                if recovered_items:
                    recovered_indices = ", ".join(str(item["index"]) for item in recovered_items)
                    job["message"] = f"{message}. Recovered playlist item(s) {recovered_indices} using matching public uploads."
                else:
                    job["message"] = f"{message}. All {expected_count} tracks were saved; yt-dlp also reported: {summary}"
            elif partial:
                total_count = expected_count or "?"
                missing_detail = f" Missing playlist item(s): {', '.join(map(str, missing_indices))}." if missing_indices else ""
                job["message"] = f"Downloaded {downloaded_count} of {total_count} tracks.{missing_detail} Some tracks failed: {summary}"
            elif incomplete and not failure_messages:
                job["message"] = f"Downloaded {downloaded_count} of {expected_count} tracks. Missing playlist item(s): {', '.join(map(str, missing_indices))}."
            else:
                job["message"] = summary if failed else message
    except Exception as error:
        with JOBS_LOCK:
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["message"] = str(error)


class RequestHandler(BaseHTTPRequestHandler):
    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/health":
            dependencies = dependency_status()
            self.send_json(200, {"ok": True, "ready": all(dependencies.values()), "dependencies": dependencies})
            return
        if self.path == "/api/settings/defaults":
            self.send_json(200, default_folders())
            return
        if self.path == "/api/settings":
            with SETTINGS_LOCK:
                folders = dict(FOLDERS)
            self.send_json(200, folders)
            return
        if self.path.startswith("/api/jobs/"):
            job_id = self.path[len("/api/jobs/"):]
            with JOBS_LOCK:
                job = JOBS.get(job_id)
                result = dict(job) if job else None
            if result is None:
                self.send_json(404, {"error": "Download job not found"})
            else:
                self.send_json(200, result)
            return

        asset = {
            "/": "index.html",
            "/index.html": "index.html",
            "/styles.css": "styles.css",
            "/app.js": "app.js",
            "/favicon.svg": "favicon.svg",
        }.get(self.path)
        if asset is None:
            self.send_error(404)
            return
        content = (SITE / asset).read_bytes()
        content_type = "image/svg+xml" if asset.endswith("svg") else "text/html; charset=utf-8" if asset.endswith("html") else "text/css; charset=utf-8" if asset.endswith("css") else "text/javascript; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        if self.path not in {"/api/start", "/api/settings", "/api/pick-folder", "/api/open-folder", "/api/retry"}:
            self.send_error(404)
            return
        origin = self.headers.get("Origin")
        allowed_origins = {f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"}
        if origin and origin not in allowed_origins:
            self.send_json(403, {"error": "Requests must come from the local app"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 8192:
                raise ValueError("Invalid request size")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Invalid request data")
        except (ValueError, AttributeError, json.JSONDecodeError) as error:
            self.send_json(400, {"error": str(error) or "Enter a valid request"})
            return

        if self.path == "/api/retry":
            job_id = payload.get("job_id")
            with JOBS_LOCK:
                existing = JOBS.get(job_id) if isinstance(job_id, str) else None
                existing = dict(existing) if existing else None
            if not existing:
                self.send_json(404, {"error": "Download job not found"})
                return
            if existing.get("status") not in {"error", "partial"}:
                self.send_json(409, {"error": "Only failed or partial downloads can be retried"})
                return
            try:
                remove_failed_outputs(existing)
            except OSError as error:
                self.send_json(500, {"error": str(error) or "Could not clear files from the failed attempt"})
                return
            playlist = existing["playlist"]
            mix_dir = Path(existing["mix_dir"])
            playlist_dir = Path(existing["playlist_dir"])
            item_count = existing.get("item_count")
            with JOBS_LOCK:
                job = JOBS[job_id]
                job.update({
                    "status": "queued",
                    "progress": 0,
                    "message": "Retrying download",
                    "current_item": 1 if playlist else None,
                    "output_files": [],
                    "downloaded_files": [],
                })
            threading.Thread(
                target=run_download,
                args=(job_id, existing["url"], playlist, existing["playlist_title"], mix_dir, playlist_dir, item_count),
                daemon=True,
            ).start()
            self.send_json(202, {"id": job_id, "type": "playlist" if playlist else "track", "destination": existing["destination"], "media": existing["media"]})
            return

        if self.path == "/api/open-folder":
            job_id = payload.get("job_id")
            with JOBS_LOCK:
                job = JOBS.get(job_id) if isinstance(job_id, str) else None
                job = dict(job) if job else None
            if not job:
                self.send_json(404, {"error": "Download job not found"})
                return
            if job.get("status") != "done":
                self.send_json(409, {"error": "The download has not completed successfully"})
                return
            destination = Path(job["destination"])
            if not destination.is_dir():
                self.send_json(404, {"error": "The download folder is no longer available"})
                return
            try:
                open_download_folder(destination)
            except (OSError, RuntimeError) as error:
                self.send_json(501, {"error": str(error) or "Could not open the download folder"})
                return
            self.send_json(200, {"opened": True})
            return

        if self.path == "/api/pick-folder":
            if payload.get("kind") not in {"mix", "playlist"}:
                self.send_json(400, {"error": "Choose a valid folder type"})
                return
            try:
                folder = choose_folder()
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                self.send_json(501, {"error": str(error) or "Could not open the folder picker"})
                return
            if folder is None:
                self.send_response(204)
                self.end_headers()
                return
            try:
                path = Path(folder)
                if not path.is_dir():
                    raise ValueError("Choose an existing folder")
            except (OSError, ValueError) as error:
                self.send_json(400, {"error": str(error) or "Could not use that folder"})
                return
            self.send_json(200, {"path": folder})
            return

        if self.path == "/api/settings":
            try:
                folders = save_folders(payload)
            except (OSError, TypeError, ValueError) as error:
                self.send_json(400, {"error": str(error) or "Could not save those folders"})
                return
            self.send_json(200, folders)
            return

        url = payload.get("url")
        if not isinstance(url, str):
            self.send_json(400, {"error": "Enter a valid http or https URL"})
            return
        url = url.strip()
        parsed_url = urlsplit(url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc or parsed_url.username:
            self.send_json(400, {"error": "Enter a valid http or https URL"})
            return
        dependencies = dependency_status()
        missing = [name for name, available in dependencies.items() if not available]
        if missing:
            missing_labels = ["yt-dlp" if name == "yt_dlp" else "FFmpeg" for name in missing]
            self.send_json(503, {"error": f"Missing required tools: {', '.join(missing_labels)}. Open the setup panel for installation steps."})
            return
        try:
            detected_playlist, playlist_title, media = inspect_url(url)
        except (ValueError, subprocess.TimeoutExpired, OSError) as error:
            self.send_json(422, {"error": str(error) or "Could not inspect this link"})
            return

        playlist = detected_playlist
        with SETTINGS_LOCK:
            folders = dict(FOLDERS)
        mix_dir = Path(folders["mix_dir"])
        playlist_dir = Path(folders["playlist_dir"])
        destination = playlist_dir / playlist_title if playlist else mix_dir
        destination.mkdir(parents=True, exist_ok=True)
        destination = destination.resolve()

        job_id = secrets.token_urlsafe(9)
        with JOBS_LOCK:
            JOBS[job_id] = {
                "status": "queued",
                "progress": 0,
                "message": f"Detected {'playlist' if playlist else 'single track'}",
                "media": media,
                "total_items": media["item_count"],
                "current_item": 1 if playlist else None,
                "destination": str(destination),
                "url": url,
                "playlist": playlist,
                "playlist_title": playlist_title,
                "mix_dir": str(mix_dir.resolve()),
                "playlist_dir": str(playlist_dir.resolve()),
                "item_count": media["item_count"],
                "output_files": [],
                "downloaded_files": [],
            }
        threading.Thread(
            target=run_download,
            args=(job_id, url, playlist, playlist_title, mix_dir, playlist_dir, media["item_count"]),
            daemon=True,
        ).start()
        self.send_json(
            202,
            {
                "id": job_id,
                "type": "playlist" if playlist else "track",
                "destination": str(destination),
                "media": media,
            },
        )

    def log_message(self, format_string, *args):
        print(f"{self.address_string()} - {format_string % args}")


if __name__ == "__main__":
    print(f"Music Downloader is ready at http://{HOST}:{PORT}")
    print(f"Track folder: {FOLDERS['mix_dir']}")
    print(f"Playlist folder: {FOLDERS['playlist_dir']}")
    threading.Timer(0.8, webbrowser.open, args=(f"http://{HOST}:{PORT}",)).start()
    try:
        ThreadingHTTPServer((HOST, PORT), RequestHandler).serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped")