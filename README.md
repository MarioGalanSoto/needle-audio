cl# Needle / Audio

A local web interface for saving authorized track or playlist URLs as MP3. The local app uses Python's standard library, yt-dlp and FFmpeg. It runs on Windows and Linux (and should also run on macOS) with Python 3.9 or newer.

## Publish on GitHub Pages

GitHub Pages hosts only the static browser interface. It cannot run Python, yt-dlp or FFmpeg, access a visitor's folders, or save downloads to their computer. GitHub Actions cannot enable those browser-side capabilities either: it runs in an isolated GitHub-hosted runner, not on the visitor's computer. Use the local Windows launcher or local setup script for downloads.

1. Sign in to GitHub and create a repository. For the simplest first upload, leave **Add a README**, **Add .gitignore**, and **Choose a license** unchecked so the repository starts empty.
2. Open a terminal in this project folder. If it is not already a Git repository, initialize it:

   ```bash
   git init -b main
   ```

3. Add and commit the project files:

   ```bash
   git add .
   git commit -m "Publish Needle Audio"
   ```

4. On the repository page, copy its HTTPS URL, then connect and push. Replace the sample values with your GitHub username and repository name:

   ```bash
   git remote add origin https://github.com/YOUR-NAME/YOUR-REPOSITORY.git
   git push -u origin main
   ```

   If `origin` already exists, use `git remote set-url origin https://github.com/YOUR-NAME/YOUR-REPOSITORY.git` instead. Authenticate through GitHub when prompted.

5. In the GitHub repository, open **Settings > Pages** and set **Build and deployment > Source** to **GitHub Actions**. The included `.github/workflows/pages.yml` publishes only `site/` on pushes to `main`.
6. Open **Actions** and wait for **Deploy static preview to GitHub Pages** to finish. Open the deployment URL shown in the workflow summary. It is usually `https://YOUR-NAME.github.io/YOUR-REPOSITORY/`.
7. Publish future changes by committing and pushing them to `main`:

   ```bash
   git add .
   git commit -m "Describe the change"
   git push
   ```

The repository can contain the local app source, but the Pages workflow uploads only `site/`. `.venv/` is excluded from Git. If the repository is public, its source files and README are public too.

## Windows first run

Python is the prerequisite to launch the local app. The setup panel can guide installation of yt-dlp and FFmpeg only after Python has started the server.

1. Download and extract this repository, or clone it with Git. Keep the project folder somewhere writable.
2. Install Python 3.9 or newer from [python.org](https://www.python.org/downloads/windows/). Use the standard installer and enable the Python launcher. If Python was already installed but `py` is not recognized, rerun the installer and enable the launcher, then open a new terminal.
3. Double-click **Start Needle Audio.bat**. On first run it creates a private `.venv`, installs yt-dlp with its recommended extras, and tries to install FFmpeg through Windows Package Manager. It then starts the app and opens the page in your browser. Keep the console window open while using the app. No administrator access is needed for the private venv or yt-dlp install.
4. If FFmpeg is missing, the page displays the **ONE-TIME SETUP** panel. Open **Show setup steps**, follow the FFmpeg download link, extract a Windows build, and add its `bin` folder (the folder containing `ffmpeg.exe`) to your user PATH.
5. Close and reopen **Start Needle Audio.bat** after changing PATH, then press **Check again** in the setup panel. It should show yt-dlp and FFmpeg as ready.
6. Paste a track or playlist URL. Tracks save to `Music/MIX`; playlists save in a folder named after the playlist. The Folders tab lets you change either destination.

If the launcher reports that Python is missing, install Python first and run the launcher again. If yt-dlp installation fails, check your internet connection and run this in PowerShell from the project folder:

```powershell
.\.venv\Scripts\python.exe -m pip install -U "yt-dlp[default]"
```

If FFmpeg still shows missing, check that the PATH entry ends in `bin`, then close and reopen the launcher so it receives the updated PATH. The app does not install FFmpeg silently because Windows builds and PATH changes require the user to choose and approve an installation.

## Run locally on Linux/macOS

For the simplest setup, install Python 3.9+ and run:

```bash
cd music-downloader
chmod +x setup-linux.sh
./setup-linux.sh
```

The script creates `.venv`, installs yt-dlp, attempts to install FFmpeg with the available system package manager, and starts the app. On systems requiring elevation it may ask for a password. To start later without rerunning setup:

```bash
cd music-downloader
.venv/bin/python app.py
```

The app opens http://127.0.0.1:8765. Keep the local process running while you use it; press `Ctrl+C` in its terminal to stop it. The setup panel explains missing yt-dlp/FFmpeg requirements, but cannot install Python because Python is needed to start the panel.

MP3 conversion uses yt-dlp's best VBR setting (`--audio-quality 0`); the output cannot exceed the source recording's quality. Only download audio you own or have permission to save, and follow the source site's terms.