# Video research pipeline

Compares high and low performing short videos (history, geography, science) using the YouTube Data API and Gemini.

## Setup
1. Get a Gemini API key (aistudio.google.com) and a YouTube Data API v3 key (console.cloud.google.com).
2. In the repository: Settings > Secrets and variables > Actions > New repository secret. Add `GEMINI_KEY` and `YT_KEY`.

Never put keys in a file.

## Run
Actions > Video research > Run workflow. Choose what to study, the video type and how many videos. Start with 10.
Results appear on the run page and in the `results` download. Finished videos are skipped next time.

## Notes
- "good" = at least 3x the channel's median views, "bad" = half or less.
- Free API limits apply. Run again the next day to continue.
- Check some answers by hand: the AI can be wrong.
- Earlier results are kept in the GitHub cache, which is deleted after about a week without use. Download them.
- Follow the YouTube API and Gemini API terms.
