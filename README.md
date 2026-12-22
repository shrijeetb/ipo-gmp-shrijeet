# IPO GMP Dashboard India

## Deploy (about 10 minutes, free hosting)
1. Get an IPO Guru API key: https://www.ipoguru.in/ipo-gmp-details-developer-api
2. Create a public GitHub repository and push this whole folder to branch `main` (include `.github`).
3. Settings > Secrets and variables > Actions: add `IPOGURU_API_KEY`.
4. Settings > Pages > Source: **GitHub Actions**.
5. Actions > update > Run workflow. Your link: `https://<username>.github.io/<repo>/`

## API quota
Every 15 minutes is 96 calls a day. Basic (Rs 99/month, 250/day) covers it.
Free (10/day) is for evaluation only: change the cron to `7 */3 * * *`. Pushes and manual runs also use calls.

## Run locally
    IPOGURU_API_KEY=xxx python3 fetch.py
    python3 -m http.server -d site 8000

## Maintain
- Check the Actions tab and the error lines on the site. GitHub may delay scheduled runs, and pauses them after 60 days without repository activity.
- If The IPO List changes its page, fix `theipolist()` in fetch.py.
- Same company shown twice: add a line to `ALIASES`.
- New permission from a source: write its fetch function, add it to the loop in `run()`, clear its disabled reason.
- History lives in `data/gmp.db` (tables `history`, `current`, `ipo`, `health`). The database is public if the repo is.
- Re-read each source's terms every few months. Keep both credit links.

## Permission email
> I am building a free IPO GMP comparison page. May I fetch your GMP figures automatically every 15 minutes and display them with credit and a link? If you have an API or feed, please share the details.
