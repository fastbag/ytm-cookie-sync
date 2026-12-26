#!/usr/bin/env bash
# Two built images without network, made-up data: old release -> this one -> back -> again, on one /data.
# Usage: image_update.sh OLD_IMAGE OLD_VERSION NEW_IMAGE NEW_VERSION
set -euo pipefail
old=$1; old_version=$2; new=$3; new_version=$4; id=ytm-image-update
clean() { docker rm -f $id >/dev/null 2>&1 || true; docker volume rm $id >/dev/null 2>&1 || true; }
trap clean EXIT; clean
docker volume create $id >/dev/null
docker run --rm -i --network none --entrypoint python3 -v $id:/data "$old" - <<'PY'
import json
json.dump({"ma_url": "http://127.0.0.1:9", "ma_token": "synthetic-token", "yt_username": "test@example.invalid",
           "language": "de", "dry_run": True}, open("/data/options.json", "w"))
json.dump({"last_refresh_result": "synthetic marker"}, open("/data/state.json", "w"))
PY
step() {
  docker rm -f $id >/dev/null 2>&1 || true
  docker run -d --name $id --network none -v $id:/data "$1" >/dev/null
  docker exec -i $id python3 - "$2" "$3" <<'PY' || { docker logs $id; exit 1; }
import json, os, stat, sys, time, urllib.request
version, kind = sys.argv[1:]
url = "http://127.0.0.1:8099/"
for _ in range(60):
    try:
        page = urllib.request.urlopen(f"{url}index.html?v={version}", timeout=2)
        break
    except OSError:
        time.sleep(1)
else:
    sys.exit("FAIL: panel does not answer")
assert page.read() == open("/app/index.html", "rb").read()
for _ in range(60):     # until the first routine check has reported
    status = json.load(urllib.request.urlopen(url + "api/status"))
    if status["status"] == "ma_error":
        break
    time.sleep(1)
stored = json.load(open("/data/state.json"))
assert status["status"] == "ma_error" and status["dry_run"] is True, status
assert status["last_refresh_result"] == "synthetic marker", status
assert json.load(open("/data/options.json"))["ma_token"] == "synthetic-token"
assert stat.S_IMODE(os.stat("/data/state.json").st_mode) == 0o600
if kind == "new":
    assert status["addon_version"] == version, status
assert "synthetic-token" not in json.dumps(stored) + json.dumps(status)
print("PASS", version, os.uname().machine, flush=True)
PY
}
step "$old" "$old_version" old
step "$new" "$new_version" new
step "$old" "$old_version" old
step "$new" "$new_version" new
echo "PASS: update, rollback and update again keep options and data"
