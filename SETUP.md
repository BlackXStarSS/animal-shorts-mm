# Daily automatic Short on GitHub (free)

## 1. New repo
GitHub → New repository → name it e.g. `ai-shorts-studio-daily` → **Public** (public repos get free, unlimited Actions minutes) → Create.

## 2. Upload the files
Add file → Upload files → drag in everything from this zip EXCEPT the `.github` folder → Commit.
Then: Add file → **Create new file** → name it exactly `.github/workflows/daily-studio-short.yml`
→ paste the contents of that file from the zip → Commit.

## 3. Secrets (Settings → Secrets and variables → Actions → New repository secret)
- `HF_TOKEN` : your Hugging Face Read token (same one as the studio website)
- For YouTube upload (optional; without them the video is only saved as a download):
  `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`
  Run get_youtube_token.py once on your computer to get them.

Optional variables (Settings → Secrets and variables → Actions → Variables tab):
- `YT_PRIVACY` = public / unlisted / private (default public)
- `MAX_TRY_DAYS` = how many days to wait for all clips to move before posting anyway (default 2)

## 4. Allow it to save progress
Settings → Actions → General → Workflow permissions → **Read and write permissions** → Save.

## 5. Test it
Actions tab → Daily Studio Short → **Run workflow**. When it finishes, open the run:
the summary says what happened, and **Artifacts** has the MP4 to download.

## Adding episodes
Each episode is a folder in `episodes/`, posted in name order (002_..., 003_...):
- script.txt (required) : same format as the studio Script box
- title.txt, description.txt, tags.txt (comma separated)
- pictures/ : scene pictures named like the scene ids in the script (e.g. ep2_scene1.png)
- scenes.txt (optional) : descriptions for pictures the studio should draw (uses GPU time)
