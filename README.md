# Math Drill Sheets

A small, account-free worksheet maker for addition and subtraction. Generate a worksheet, print it as often as needed, and print its separate answer key. The eight-character code on both PDFs opens the same saved pair later.

## Run

The public image is `ghcr.io/marky421/math-drill-sheets:latest` (Linux amd64 and arm64).

```sh
docker volume create math-drill-data
docker run -d --name math-drill-sheets --restart unless-stopped \
  -p 127.0.0.1:8000:8000 \
  -v math-drill-data:/data \
  ghcr.io/marky421/math-drill-sheets:latest
```

Open `http://localhost:8000`. If Docker runs on another host, use an SSH tunnel or a reverse proxy. The application listens on port 8000 inside the container. Point a reverse proxy at `http://127.0.0.1:8000` and provide HTTPS and access controls there if desired. The app does not implement accounts: anyone who can reach it can make sheets and retrieve a pair with its printed code. Avoid exposing it more widely than intended.

Docker Compose:

```yaml
services:
  math-drill-sheets:
    image: ghcr.io/marky421/math-drill-sheets:latest
    restart: unless-stopped
    ports:
      - "127.0.0.1:8000:8000"
    volumes:
      - math-drill-data:/data
volumes:
  math-drill-data:
```

From source: `MDS_DB=./sheets.db PORT=8000 python3 app.py`. No Python packages or build step are needed. The container runs as an unprivileged user and needs write access only to `/data`.

## Sheets

Choose addition, subtraction, or mixed practice, 1–4 digits per operand, and 10–100 problems with a slider that stops every 10. The default is 30. Operation, digits and carrying/borrowing are keyboard-friendly radio groups. “Some” means exactly half of the scored problems require carrying or borrowing; the other half do not. Mixed sheets contain equal numbers of addition and subtraction problems, shuffled together. One-digit subtraction cannot borrow, so only “None” is available. One-digit mixed practice allows “Some” by making every addition carry and every subtraction need no borrow; “Every problem” is unavailable. These choices are disabled in the form and validated on the server.

Each PDF is a one-page US Letter document. Every problem is sized to fill its box: there is room above the digits for carry and borrow marks and below the rule for the answer, and the digits are as large as the grid allows. The grid shape is chosen per sheet, so one-digit sheets use more columns than four-digit sheets. Digit size shrinks as the count rises: a four-digit sheet of 100 problems has digits about half the size of one of 30, so use fewer problems for small hands. The answer key puts answers directly in the worksheet’s answer spaces. An optional worked example is unscored and appears in the same place on both pages. Use the print links to open each PDF in a browser, or the download links to save it. For consistent layout use US Letter at 100% or Actual Size. Print the worksheet twice and the key once when needed.

The SQLite database stores only sheet settings, generated problems, grid layout, code, and creation time. It contains no accounts, student names, scores, usage analytics, or external service connections. Back up the `/data` volume to keep old codes working.

## Check

Run `python3 -m unittest discover -s tests -v`. The test suite covers modes, density, API persistence across restarts, and paired PDF placement. GitHub Actions also checks the phone workflow in Chromium and starts the container for a restart and PDF smoke test.
