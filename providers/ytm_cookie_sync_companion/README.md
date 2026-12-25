# YTM Cookie Sync Companion (experimental MA 2.11 prototype)

A native Music Assistant PluginProvider, **not a new music source and not a replacement
for the existing Home Assistant addon**. No release or catalog submission yet.

Use the documented Music Assistant 2.11 provider interfaces: native setup, provider
settings, explicit configuration actions, a main-menu provider page, and current provider
lifecycle metadata. The existing official Home Assistant provider is the authenticated
bridge to the one fixed sensor `sensor.ytm_cookie_sync`; no new token/port is needed.
The companion never retrieves or updates cookies, sends music, reads other HA entities,
changes provider configuration, calls Google, or handles a Google login.

### Local MA development test

The official template is [community-provider-template](https://github.com/music-assistant/community-provider-template);
the MA 2.11.0 [built-in demo PluginProvider](https://github.com/music-assistant/server/blob/2.11.0/music_assistant/providers/_demo_plugin_provider/__init__.py)
provides the real interface used here. On a disposable MA **2.11.0** development
installation, start with the repository's `providers` directory as a
`--dev-providers-dir` and an empty disposable storage directory
(see `python -m music_assistant --help` for dev mode options). Add
**YTM Cookie Sync Companion** from Settings/Plugins as an administrator. The setup only
asks for an optional regular HTTPS link to your existing HA YTM login panel. Open the
main-menu YTM Cookie Sync page, or use Check status/Open login on its settings page.
Without HA configured, the page must report the missing bridge and must never be green.
Never test an actual Google account in this development installation.

A green provider row means that the built-in MA provider reports loaded and available.
The helper is green only with a recent `ok` sensor and a valid timezone-aware
`last_check`. Red means reported error/required sign-in; yellow means unknown,
disabled, in progress or stale. No aggregate green unless exactly one enabled source reports available and the helper is
fresh, reports OK and identifies that same instance. The 90-minute default freshness is
adjustable. The single HA sensor does not verify additional accounts; more than one
enabled source remains aggregate yellow unless a red state is reported. Green is NOT proof of playback or account
validity. Only administrator-scoped page/action access is accepted; no JavaScript,
external assets, session credentials, helper errors, account names or provider values go to
the page.

For users with only local HTTP, the link is omitted: open Home Assistant's YTM Login panel
manually. The companion opens an administrator-configured HTTPS link only on explicit
button press, without embedding a cross-origin login form. MA Community enforces HTTPS
for config action result URLs. Do not expose a helper to the internet to obtain a link.

### Scope and limits

A community provider uses Python wheel dependencies in the MA server environment, not
an OS-level addon with Chromium, Xvfb, noVNC and its own isolated filesystem. Packaging
that browser/login engine in a portable marketplace release would not be justified by
the documented contract. Keep the existing local secure manual sign-in and renewal.
No copying an everyday browser profile, disabling device-bound session security,
automating passwords/2FA, or bypassing Premium.

Test this branch without user data:
```sh
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s native_ma_tests -v
```

See the test output for what was actually exercised; a full real MA runtime smoke test
and marketplace validation remain separate release gates. Based on documented APIs and
the official template; this separate prototype is distributed under the repository's MIT licence.

### Real server smoke (verified on MA 2.11.0)

The separate test runtime is pinned to MA 2.11.0 and requires Python 3.14/uv.
From the repository root:

```sh
uv run --project native_ma_tests python native_ma_tests/smoke_real_ma.py
```

This uses MA's official full-server testing fixture to load the actual plugin on
loopback-only ephemeral ports, with discovery mocked and an empty disposable
settings/database directory. It exercises the real manifest parser, native setup,
native provider loading, options/actions, authenticated main-menu page endpoint, admin
scope enforcement and HTTP method restrictions. Its YTM lifecycle and HA status sources
are synthetic inputs, allowing green/red/stale behavior to be verified without a live
HA instance or a Google account. No playback and no catalog admission tested.

Verified on MA source tag 2.11.0 (commit dd04057ff91fbfa138bbf52853fe99013a82f65e),
Python 3.14.11: 16 offline contract tests and the real full-server fixture smoke passed.
