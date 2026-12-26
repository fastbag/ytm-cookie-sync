# Checking the sign-in window by hand

## Step 5 help and panel rollback

Run from the repo root with Node and `playwright-core` 1.61.0 available to Node. Keep the 0.4.6 commit `4fbeba7d49c0c7955bc973117200925ff8765704` locally. Set `LAB_CHROMIUM` to an installed Chromium executable if needed. WebKit uses Playwright's test engine. No add-on, Google or HA credentials are needed.

```sh
node tests/mobile/signin-help.cjs chromium
node tests/mobile/signin-help.cjs webkit
```

The test shows the real panel in fresh headless contexts. It fulfills every allowed HTTP request in memory and rejects everything else, including WebSockets. The loopback URL is a fixture. No HTTP server listens there. WebKit aborts navigation before routing when its offline flag is set, so that engine uses the request interceptor alone. A synthetic canvas refuses a dummy paste event. A real iPhone, clipboard, Google page, VNC transport, HAOS update or Supervisor restore is outside this test.

## Separate remote-window layout test

`check.py` uses the panel like a person, in WebKit and Chromium, and compares what noVNC draws with what the page in
the app browser reports. Everything is made up: no network, no Google, no account. Not part of the automatic tests.

```sh
docker build -t ytm:new --build-arg BUILD_FROM=<amd64 base from build.yaml> ytm_cookie_sync
printf 'FROM mcr.microsoft.com/playwright/python:v1.61.0-noble\nRUN pip install --break-system-packages playwright==1.61.0\n' | docker build -t ytm:browsers -
docker run -d --name ytm-lab --network none --shm-size 512m -v "$PWD/tests/mobile:/lab:ro" --entrypoint python3 ytm:new -u /lab/lab_server.py
docker run --rm --network container:ytm-lab --ipc host -v "$PWD/tests/mobile:/lab:ro" -v /tmp:/out ytm:browsers python3 -u /lab/check.py webkit phones /out
```

`ready.py webkit phone` taps the very moment the panel says the page is ready, also with slow pages.

Profiles: `phones`, `android`, `desktop`; engines: `webkit`, `chromium`. Start a new `ytm-lab` for every run.
The on-screen keyboard is only imitated (reported viewport height, text input); a real iPhone has to confirm it.
