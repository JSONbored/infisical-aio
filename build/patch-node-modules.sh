#!/usr/bin/env bash
# Replace vulnerable copies of packages bundled in the upstream Infisical image
# with patched releases from the same release line, in place.
#
# Upstream already forces one copy of each package through its own npm
# `overrides`; this moves that copy forward without re-resolving the whole tree.
# Each patched release is pinned by its npm sha512 integrity. A copy upstream has
# already moved to the patched version or later is left alone, and a copy on a
# different release line than expected fails the build for a human to review.
set -euo pipefail

# directory | package | expected release line | patched version | npm integrity
PATCHES=(
  # CVE-2026-137199 (critical): consumers cross-env ^7.0.6 and upstream's override ^7.0.6.
  "/backend/node_modules/cross-spawn|cross-spawn|7.|7.1.2|sha512-8BPK2r+sKWC8sDinRwLwrFMq2lXTBBwzYYEB9LiCznfMurOi4FOvQflq3XOLGG+HPdMSVpe+k/s96+AtDEOgPg=="
  # CVE-2026-140004 (critical) and four highs: faye-websocket takes >=0.5.1.
  "/backend/node_modules/websocket-driver|websocket-driver|0.|0.8.3|sha512-p8+UX0d2H+gKfbaHOhr201sNQ/+vmkCULSGqRJp5pOxzOG8KKGnbuzqDuhoPqnKNC/vgM1c0COdMKSTjasDNpA=="
  # websocket-driver 0.8 requires websocket-extensions >=0.2.0 (no dependencies of its own).
  "/backend/node_modules/websocket-extensions|websocket-extensions|0.|0.2.0|sha512-vQaTTgDDgwlrreIJAprknlnvEtZMMxfLqoxyQYnWO8dgcz2qIzQNysCpwOekz8kqLvzrZ0dcaL9hejZ+2AszCA=="
  # High: @fastify/websocket ^8.16.0, jsdom ^8.18.0, upstream's override ^8.20.1.
  "/backend/node_modules/ws|ws|8.|8.23.1|sha512-1rzWDSN0NOi3tpwgHsQExjWRoKUGtjCkJ2gZRaaRtzhYLboMytOI9pj9PU7yCgY37auqdd4OyLofZDbkeuZmPA=="
  # High: isomorphic-dompurify ^3.2.4, upstream's override ^3.4.9.
  "/backend/node_modules/dompurify|dompurify|3.|3.5.1|sha512-9fRTM0QJhaSDzR2y4Ym59AW3J3wvNIsQrFQmDilCsExEA/Daks2t5UXh75tE38PB7v8S2/3+JP1UT89Zo9YvEg=="
  # High (the 7.x fix): node-gyp takes ^7.5.4 and upstream overrides ^7.5.21, so tar
  # stays on 7.x. The tar findings fixed only in 8.x remain until upstream moves.
  "/backend/node_modules/tar|tar|7.|7.5.24|sha512-to/OxuCk5DeVONcjjODT7aeoRq5NIPPlfPc0tNML+wLlnf6u5BcJz97Uukv3pT3jzorkFhUevylkAiBr+ZmV2w=="
  "/usr/local/lib/node_modules/npm/node_modules/tar|tar|7.|7.5.24|sha512-to/OxuCk5DeVONcjjODT7aeoRq5NIPPlfPc0tNML+wLlnf6u5BcJz97Uukv3pT3jzorkFhUevylkAiBr+ZmV2w=="
)

# Tests point this at a fake tree; the image build leaves it empty.
root_prefix="${PATCH_NODE_MODULES_ROOT:-}"

work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
export npm_config_cache="${work}/npm-cache"
export npm_config_update_notifier=false
export npm_config_fund=false
export npm_config_audit=false

installed_version() {
  node -e 'process.stdout.write(require(process.argv[1]).version)' "$1/package.json"
}

# Prints "lt", "eq" or "gt" for two x.y.z versions.
compare_versions() {
  node -e '
    const [a, b] = process.argv.slice(1).map((v) => v.split("-")[0].split(".").map(Number));
    for (let i = 0; i < 3; i++) {
      if (a[i] !== b[i]) { process.stdout.write(a[i] < b[i] ? "lt" : "gt"); process.exit(0); }
    }
    process.stdout.write("eq");
  ' "$1" "$2"
}

sha512_integrity() {
  node -e '
    const data = require("fs").readFileSync(process.argv[1]);
    process.stdout.write("sha512-" + require("crypto").createHash("sha512").update(data).digest("base64"));
  ' "$1"
}

# Keep npm's lockfiles in step with what is on disk.
update_lockfiles() {
  local root="$1" name="$2" version="$3" integrity="$4"
  local lockfile
  for lockfile in "${root}/package-lock.json" "${root}/node_modules/.package-lock.json"; do
    [[ -f "${lockfile}" ]] || continue
    # shellcheck disable=SC2016 # JavaScript template literal, not shell.
    node -e '
      const fs = require("fs");
      const [file, name, version, integrity] = process.argv.slice(1);
      const lock = JSON.parse(fs.readFileSync(file, "utf8"));
      const entry = (lock.packages || {})["node_modules/" + name];
      if (!entry) process.exit(0);
      entry.version = version;
      entry.resolved = `https://registry.npmjs.org/${name}/-/${name.split("/").pop()}-${version}.tgz`;
      entry.integrity = integrity;
      fs.writeFileSync(file, JSON.stringify(lock, null, 2) + "\n");
    ' "${lockfile}" "${name}" "${version}" "${integrity}"
  done
}

for patch in "${PATCHES[@]}"; do
  IFS='|' read -r dir name line version integrity <<<"${patch}"
  dir="${root_prefix}${dir}"
  if [[ ! -f "${dir}/package.json" ]]; then
    echo "patch-node-modules: ${dir} is missing; upstream's layout changed" >&2
    exit 1
  fi
  current="$(installed_version "${dir}")"
  if [[ "${current}" != "${line}"* ]]; then
    echo "patch-node-modules: ${dir} is ${name}@${current}, outside the expected ${line}x line; review this patch" >&2
    exit 1
  fi
  if [[ "$(compare_versions "${current}" "${version}")" != "lt" ]]; then
    echo "patch-node-modules: ${dir} already at ${name}@${current} (>= ${version}); leaving it"
    continue
  fi

  stage="${work}/${name}-${version}"
  mkdir -p "${stage}/unpacked"
  tarball="$(cd "${stage}" && npm pack --silent "${name}@${version}")"
  actual="$(sha512_integrity "${stage}/${tarball}")"
  if [[ "${actual}" != "${integrity}" ]]; then
    echo "patch-node-modules: ${name}@${version} integrity ${actual} does not match the pinned ${integrity}" >&2
    exit 1
  fi
  tar -xzf "${stage}/${tarball}" -C "${stage}/unpacked" --no-same-owner --strip-components=1

  # Replace the package's own files; keep its nested node_modules (tar keeps
  # yallist 5 there while the top level has yallist 4).
  owner="$(stat -c '%u:%g' "${dir}" 2>/dev/null || stat -f '%u:%g' "${dir}")"
  find "${dir}" -mindepth 1 -maxdepth 1 ! -name node_modules -exec rm -rf {} +
  cp -a "${stage}/unpacked/." "${dir}/"
  if [[ "${EUID}" -eq 0 ]]; then
    chown -R "${owner}" "${dir}"
  fi

  patched="$(installed_version "${dir}")"
  if [[ "${patched}" != "${version}" ]]; then
    echo "patch-node-modules: ${dir} reports ${patched} after patching, expected ${version}" >&2
    exit 1
  fi
  update_lockfiles "$(dirname "$(dirname "${dir}")")" "${name}" "${version}" "${integrity}"
  echo "patch-node-modules: ${dir} ${name} ${current} -> ${version}"
done
