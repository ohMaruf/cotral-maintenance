# Installation

This guide sets up the program on a **Windows** or **Mac** computer, from nothing. Follow the steps in order.
Every step ends with a check: do not go on until the check works.

You need:

- an internet connection (the first start downloads about 1 GB);
- about 3 GB of free disk space;
- a **Claude** account with a **Pro** or **Max** plan (https://claude.ai). The program uses it to look at the bus stops.

Jump to your computer: [Windows](#windows) · [Mac](#mac). AI agents: read [Notes for AI agents](#notes-for-ai-agents) too.

---

## Windows

### 1. Open PowerShell

Press the **Windows key**, type `PowerShell`, and click **Windows PowerShell**. A window with a blinking cursor opens.
This is where you type (or paste) the commands of this guide: paste with a **right-click**, then press **Enter**.

### 2. Install Git, Google Chrome and uv

Paste this and press Enter. Answer `Y` if it asks to accept terms. It takes a few minutes.

```powershell
winget install --id Git.Git -e --accept-source-agreements --accept-package-agreements
winget install --id Google.Chrome -e --accept-source-agreements --accept-package-agreements
winget install --id astral-sh.uv -e --accept-source-agreements --accept-package-agreements
```

If Windows asks "Do you want to allow this app to make changes?", click **Yes**.
"Found an existing package already installed" is fine: it means you already have it.

**Close the PowerShell window and open a new one** (step 1): the new programs are only found by new windows.

**Check:**

```powershell
git --version
git lfs version
uv --version
```

Each line prints a version number (for example `git version 2.47.1`). If one says "not recognized", close
PowerShell, open it again and retry; if it still fails, run step 2 again.

### 3. Install Claude Code

```powershell
irm https://claude.ai/install.ps1 | iex
```

Close PowerShell and open a new one.

**Check:** `claude --version` prints a version number.

### 4. Log in to Claude

```powershell
claude
```

The first time, it asks a few questions: choose the defaults with **Enter**. When it asks how to log in, choose
your **Claude account (Pro/Max)**; a browser page opens: log in and click **Authorize**.
When you see the Claude prompt (a box where you can type), type `/exit` and press Enter.

**Check:** `claude auth status` shows `"loggedIn": true`.

### 5. Download the program

```powershell
cd $HOME
git lfs install
git clone --recurse-submodules https://github.com/ohMaruf/cotral-maintenance.git
```

This downloads about 850 MB: it can take several minutes. Wait until the cursor comes back.

**Check:** `dir cotral-maintenance` lists files such as `README.md` and `pyproject.toml`.

Now go to [Start the program](#start-the-program).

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

### 3. Install Git, Git LFS, uv, Google Chrome and Claude Code

```bash
brew install git git-lfs uv
brew install --cask google-chrome claude-code
```

If it says Google Chrome "is already installed" or "It seems there is already an App", that is fine.

**Check:**

```bash
git --version
git lfs version
uv --version
claude --version
```

Each line prints a version number.

### 4. Log in to Claude

```bash
claude
```

The first time, it asks a few questions: choose the defaults with **Enter**. When it asks how to log in, choose
your **Claude account (Pro/Max)**; a browser page opens: log in and click **Authorize**.
When you see the Claude prompt (a box where you can type), type `/exit` and press Enter.

**Check:** `claude auth status` shows `"loggedIn": true`.

### 5. Download the program

```bash
cd ~
git lfs install
git clone --recurse-submodules https://github.com/ohMaruf/cotral-maintenance.git
```

This downloads about 850 MB: it can take several minutes. Wait until the cursor comes back.

**Check:** `ls cotral-maintenance` lists files such as `README.md` and `pyproject.toml`.

---

## Start the program

Same on Windows (PowerShell) and Mac (Terminal):

```
cd ~/cotral-maintenance
uv run cotral start
```

The **first start takes 5 to 15 minutes**: it installs what it needs, prepares the bus stop data and builds the
road map. Lines starting with `[cotral]` tell you what it is doing. It is ready when it prints

```
[cotral] Dashboard ready at http://127.0.0.1:8765
```

and the dashboard opens in your browser. If it does not open, open http://127.0.0.1:8765 in Chrome.

**Keep this window open** while you use the program. To stop it, click the window and press **Ctrl + C**.

### Install the Chrome extension (once)

The program looks at Google Street View through a small Chrome extension. On the first start it prints the
folder of the extension, for example `C:\Users\you\cotral-maintenance\capture-extension\dist` or
`/Users/you/cotral-maintenance/capture-extension/dist`.

1. Open **Google Chrome** and go to `chrome://extensions` (type it in the address bar).
2. Turn on **Developer mode** (switch at the top right).
3. Click **Load unpacked**, open the folder printed above (`cotral-maintenance` → `capture-extension` → `dist`)
   and click **Select** (Windows: **Select Folder**).

**Check:** a card named **Cotral Street View Capture** is shown in `chrome://extensions` and its switch is on.

While the program explores bus stops, keep that Chrome window open and visible, and do not let the computer
go to sleep.

### Next times

Open PowerShell (Windows) or Terminal (Mac) and run:

```
cd ~/cotral-maintenance
uv run cotral start
```

It downloads the latest version by itself before starting. If it prints that the extension was downloaded again,
go to `chrome://extensions` and click the **reload arrow** on the extension's card.

---

## If something goes wrong

| Message | What to do |
|---|---|
| `winget` is not recognized (Windows) | Install **App Installer** from the Microsoft Store, then open a new PowerShell. |
| `... is not recognized` (Windows) or `command not found` (Mac) | Close the window, open a new one, retry. Still failing: repeat the install step of that program. |
| `Git LFS is missing` | Windows: run step 2 again. Mac: `brew install git-lfs`. Then `git lfs install` and start again. |
| `port 8765 is in use` | The program is already running in another window: use that one, or close it with **Ctrl + C**. |
| `cannot download https://github.com/...` | Check the internet connection and start again. |
| `Could not download updates` | Fine when offline: it starts the version you have. |
| The dashboard says Claude is not logged in | Run `claude`, log in again (step 4), `/exit`, then start again. |
| The dashboard waits for the capture extension | Open Chrome, check the extension is on in `chrome://extensions`, keep the window visible. |

To start over from a clean copy, delete the `cotral-maintenance` folder and repeat step 5 and
[Start the program](#start-the-program).

---

## Notes for AI agents

Follow the same steps for the user's operating system. Rules:

- Run each **Check** after its step and stop at the first one that fails; report the exact output.
- Steps that need the human: the Windows "allow changes" prompts, the Mac password in Homebrew's installer,
  the Claude login in the browser (step 4), and loading the Chrome extension. Ask the user to do them, then
  run the step's check yourself.
- After a `winget` or `brew` install, the current shell does not see the new commands: start a new shell
  (Windows: a new PowerShell process; Mac: `exec zsh -l`) before the checks.
- `claude auth status` prints JSON; logged in means `"loggedIn": true`.
- `uv run cotral start` runs until stopped: run it where it can keep running (a separate terminal or a
  background process), add `--no-browser` if there is no desktop, and wait for the line
  `[cotral] Dashboard ready at http://127.0.0.1:8765`. `http://127.0.0.1:8765/api/health` answers when it is up.
- It is safe to run `uv run cotral start` again after a failure: every step it finished is kept.
- Other options: `uv run cotral start --help`.
