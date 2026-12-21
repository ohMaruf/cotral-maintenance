# Installation

This guide sets up the program on a **Windows** or **Mac** computer, from nothing. Follow the steps in order.
Every step ends with a check: do not go on until the check works.

You need:

- an internet connection (the first start downloads about 1 GB);
- about 3 GB of free disk space;
- a paid subscription to **one** of these AI services (the program uses it to look at the bus stops):
  - **Claude** (Pro or Max plan), https://claude.ai
  - **ChatGPT** (Plus, Pro or Business plan), https://chatgpt.com
  - **Gemini** (Google AI Pro or Ultra plan), https://gemini.google.com

The steps, in order:

1. Set up your computer: [Windows](#windows) or [Mac](#mac).
2. [Choose your AI service](#choose-your-ai-service).
3. [Start the program](#start-the-program).
4. [Install the Chrome extension](#install-the-chrome-extension) (once).

AI agents: read [Notes for AI agents](#notes-for-ai-agents) too.

---

## Windows

### 1. Open PowerShell

Press the **Windows key**, type `PowerShell`, and click **Windows PowerShell**. A window with a blinking cursor opens.
This is where you type (or paste) the commands of this guide: paste with a **right-click**, then press **Enter**.

### 2. Install Git, Google Chrome, uv and fnm

Paste this and press Enter. The first line updates the programs already on the computer. Answer `Y` if it asks to accept terms. It takes a few minutes.

```powershell
winget upgrade --all --accept-source-agreements --accept-package-agreements
winget install --id Git.Git -e --accept-source-agreements --accept-package-agreements
winget install --id Google.Chrome -e --accept-source-agreements --accept-package-agreements
winget install --id astral-sh.uv -e --accept-source-agreements --accept-package-agreements
winget install --id Schniz.fnm -e --accept-source-agreements --accept-package-agreements
```

If Windows asks "Do you want to allow this app to make changes?", click **Yes**.
"Found an existing package already installed" is fine: it means you already have it.

**Close the PowerShell window and open a new one** (step 1): the new programs are only found by new windows.

**Check:**

```powershell
git --version
git lfs version
uv --version
fnm --version
```

Each line prints a version number (for example `git version 2.47.1`). If one says "not recognized", close
PowerShell, open it again and retry; if it still fails, run step 2 again.

### 3. Download the program

```powershell
cd $HOME
git lfs install
git clone --recurse-submodules https://github.com/ohMaruf/cotral-maintenance.git
```

This downloads about 850 MB: it can take several minutes. Wait until the cursor comes back.

**Check:** `dir cotral-maintenance` lists files such as `README.md` and `pyproject.toml`.

Now go to [Choose your AI service](#choose-your-ai-service).

---

---

## Mac

### 1. Open Terminal

Press **Cmd + Space**, type `Terminal`, and press **Enter**. A window with a blinking cursor opens.
This is where you type (or paste) the commands of this guide: paste with **Cmd + V**, then press **Enter**.

### 2. Install Homebrew

Homebrew installs the other programs. Paste this and press Enter:

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

- It asks for your **Mac password**: type it and press Enter. Nothing appears while you type: that is normal.
- It may ask to press **Enter** to continue, and to install the "Command Line Tools": accept.
- When it ends, if it shows **Next steps** with lines to run, copy those lines, paste them and press Enter.

Close Terminal (**Cmd + Q**) and open it again.

**Check:** `brew --version` prints a version number. If it says "command not found", run the **Next steps**
lines shown at the end of the install (or run the install again to see them).

### 3. Install Git, Git LFS, uv, fnm and Google Chrome

```bash
brew install git git-lfs uv fnm
brew install --cask google-chrome
```

If it says Google Chrome "is already installed" or "It seems there is already an App", that is fine.

**Check:**

```bash
git --version
git lfs version
uv --version
fnm --version
```

Each line prints a version number.

### 4. Download the program

```bash
cd ~
git lfs install
git clone --recurse-submodules https://github.com/ohMaruf/cotral-maintenance.git
```

This downloads about 850 MB: it can take several minutes. Wait until the cursor comes back.

**Check:** `ls cotral-maintenance` lists files such as `README.md` and `pyproject.toml`.

Now go to [Choose your AI service](#choose-your-ai-service).

---

## Choose your AI service

Set up **only the one you pay for**. Then choose it in the dashboard: the **Settings** button → **AI service**.
You can set up more than one and switch later.

### Claude

Install (Windows, in PowerShell):

```powershell
irm https://claude.ai/install.ps1 | iex
```

Install (Mac, in Terminal):

```bash
brew install --cask claude-code
```

Close the window and open a new one. **Check:** `claude --version` prints a version number.

Log in:

```
claude
```

The first time, it asks a few questions: choose the defaults with **Enter**. When it asks how to log in, choose
your **Claude account (Pro/Max)**; a browser page opens: log in and click **Authorize**.
When you see the Claude prompt (a box where you can type), type `/exit` and press Enter.

**Check:** `claude auth status` shows `"loggedIn": true`.

### ChatGPT (Codex)

Install (Windows, in PowerShell):

```powershell
irm https://chatgpt.com/codex/install.ps1 | iex
```

Install (Mac, in Terminal):

```bash
brew install --cask codex
```

Close the window and open a new one. **Check:** `codex --version` prints a version number.

Log in:

```
codex login
```

A browser page opens: choose **Sign in with ChatGPT**, log in with your ChatGPT account and allow access.
Go back to the window when the page says you are signed in.

**Check:** `codex login status` prints `Logged in using ChatGPT`.

### Gemini (Antigravity)

**Mac with the Gemini app installed:** nothing to install, the program uses the one inside the Gemini app. Skip to
"Log in" and, in its commands, type `/Applications/Gemini.app/Contents/Helpers/agy` instead of `agy`.

Install (Windows, in PowerShell):

```powershell
irm https://antigravity.google/cli/install.ps1 | iex
```

Install (Mac without the Gemini app, in Terminal):

```bash
brew install --cask antigravity-cli
```

Close the window and open a new one. **Check:** `agy --version` prints a version number.

Log in:

```
agy login
```

A browser page opens: log in with the Google account of your Gemini subscription and allow access.
Go back to the window when the page says you are signed in.

**Check:** `agy models` lists model names, one per line.

---

## Start the program

Same on Windows (PowerShell) and Mac (Terminal):

```
cd ~/cotral-maintenance
uv run cotral start
```

The **first start takes 5 to 15 minutes**: it installs what it needs, prepares the bus stop data, builds the road
map and gets the dashboard and the Chrome extension. Lines starting with `[cotral]` tell you what it is doing. It is ready when it prints

```
[cotral] Dashboard ready at http://127.0.0.1:8765
```

and the dashboard opens in your browser. If it does not open, open http://127.0.0.1:8765 in Chrome.

**Keep this window open** while you use the program. To stop it, click the window and press **Ctrl + C**.

The dashboard can show results now, but it **cannot explore bus stops until the Chrome extension is installed**:
do the next step.

---

## Install the Chrome extension

The program looks at Google Street View through a small Chrome extension. You install it once, after the first
start (the first start gets it). Leave the program's window open and do this in Chrome.
The dashboard's welcome screen shows the same steps, with a **Copy** button for the folder, and turns to
**Connected** when the extension is installed.

The extension is in the folder `cotral-maintenance` → `capture-extension` → `dist` in your home folder. The first
start also prints its full path, for example `C:\Users\you\cotral-maintenance\capture-extension\dist` or
`/Users/you/cotral-maintenance/capture-extension/dist`.

1. Open **Google Chrome** and go to `chrome://extensions` (type it in the address bar).
2. Turn on **Developer mode** (switch at the top right).
3. Click **Load unpacked**, open the folder printed above (`cotral-maintenance` → `capture-extension` → `dist`)
   and click **Select** (Windows: **Select Folder**). On a Mac, if you cannot see your home folder, press
   **Cmd + Shift + H** in that window.

**Check:** a card named **Cotral Street View Capture** is shown in `chrome://extensions` and its switch is on.

While the program explores bus stops, keep that Chrome window open and visible, and do not let the computer
go to sleep.

---

## Next times

Open PowerShell (Windows) or Terminal (Mac) and run:

```
cd ~/cotral-maintenance
uv run cotral start
```

It downloads the latest version by itself before starting. When the code of the dashboard or of the extension
changed (an update, or your own edits), it gets or builds them again first (building can take a few minutes). If it
prints that the Chrome extension is new or updated, go to `chrome://extensions` and click the **reload arrow** on the **Cotral Street View Capture** card.

---

## If something goes wrong

| Message | What to do |
|---|---|
| `winget` is not recognized (Windows) | Install **App Installer** from the Microsoft Store, then open a new PowerShell. |
| `... is not recognized` (Windows) or `command not found` (Mac) | Close the window, open a new one, retry. Still failing: repeat the install step of that program. |
| `fnm is not installed` | Windows: `winget install --id Schniz.fnm -e`. Mac: `brew install fnm`. Open a new window and start again. |
| `npm ... failed` | Check the internet connection and start again. Still failing: delete the folders `dashboard\node_modules` and `capture-extension\node_modules` and start again. |
| `Git LFS is missing` | Windows: run step 2 again. Mac: `brew install git-lfs`. Then `git lfs install` and start again. |
| `port 8765 is in use` | The program is already running in another window: use that one, or close it with **Ctrl + C**. |
| `cannot download https://github.com/...` | Check the internet connection and start again. |
| `Could not download updates` | Fine when offline: it starts the version you have. |
| The dashboard says the AI service is not installed or not logged in | Repeat its steps in [Choose your AI service](#choose-your-ai-service), then start again. |
| The dashboard waits for the capture extension | Open Chrome, check the extension is on in `chrome://extensions`, keep the window visible. |

To start over from a clean copy, delete the `cotral-maintenance` folder and repeat step 5 and
[Start the program](#start-the-program).

---

## Notes for AI agents

Follow the same steps for the user's operating system. Rules:

- Run each **Check** after its step and stop at the first one that fails; report the exact output.
- Steps that need the human: the Windows "allow changes" prompts, the Mac password in Homebrew's installer,
  the AI service login in the browser, and loading the Chrome extension. Ask the user to do them, then
  run the step's check yourself.
- After a `winget` or `brew` install, the current shell does not see the new commands: start a new shell
  (Windows: a new PowerShell process; Mac: `exec zsh -l`) before the checks.
- Logged in means: `claude auth status` shows `"loggedIn": true`; `codex login status` starts with `Logged in`;
  `agy models` lists models. Set up the service the user pays for; ask which one if unknown.
- `uv run cotral start` runs until stopped: run it where it can keep running (a separate terminal or a
  background process), add `--no-browser` if there is no desktop, and wait for the line
  `[cotral] Dashboard ready at http://127.0.0.1:8765`. `http://127.0.0.1:8765/api/health` answers when it is up.
- It is safe to run `uv run cotral start` again after a failure: every step it finished is kept.
- Other options: `uv run cotral start --help`.
