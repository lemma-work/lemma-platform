#!/usr/bin/env bash
# Build the durable control daemon and platform runtime helpers. The native
# backend/frontend and managed guest are verified release artifacts installed
# on demand, so no frozen Python compatibility supervisor is shipped.
#
# Output: desktop/binaries/lemma-locald-<target-triple>,
# lemma-agent-host-<target-triple>, lemma-runtime, and lemma-vz. Platform Tauri
# configs pick them up via externalBin.
set -euo pipefail

cd "$(dirname "$0")/../.."

TRIPLE="${LEMMA_SIDECAR_TRIPLE:-aarch64-apple-darwin}"
OUT_DIR="desktop/binaries"
mkdir -p "$OUT_DIR"
# One invocation, not three. These used to be separate crates with separate
# target directories; now they share one, and asking cargo for them separately
# would resolve features over three different package sets — rebuilding reqwest,
# tokio and hyper from scratch each time, every time.
# Native Tauri builds use target/release. Reuse that dependency tree instead
# of compiling a second release tree solely because --target was explicit.
HOST_TRIPLE="$(rustc -vV | sed -n 's/^host: //p')"
BUILD_ARGS=(--manifest-path desktop/Cargo.toml --locked --release
  -p lemma-locald -p lemma-agent-host -p lemma-runtime)
BUILT="desktop/target/release"
if [[ "$TRIPLE" != "$HOST_TRIPLE" || -n "${CARGO_BUILD_TARGET:-}" ]]; then
  BUILD_ARGS+=(--target "$TRIPLE")
  BUILT="desktop/target/$TRIPLE/release"
fi
cargo build "${BUILD_ARGS[@]}"
cp "$BUILT/lemma-locald" "$OUT_DIR/lemma-locald-$TRIPLE"
cp "$BUILT/lemma-agent-host" "$OUT_DIR/lemma-agent-host-$TRIPLE"
cp "$BUILT/lemma-runtime" "$OUT_DIR/lemma-runtime-$TRIPLE"
VZ_BUILD=(swift build --package-path desktop/local-runtime/macos-vz -c release --arch arm64)
"${VZ_BUILD[@]}"
# Ask SwiftPM where it put the product rather than assuming a layout: Swift 6.4
# moved it from .build/arm64-apple-macosx/release to .build/out/Products/Release.
VZ_BIN_DIR="$("${VZ_BUILD[@]}" --show-bin-path)"
cp "$VZ_BIN_DIR/lemma-vz" "$OUT_DIR/lemma-vz-$TRIPLE"
# Prefer a real Developer ID over an ad-hoc signature when the machine has one.
#
# This is about locald's access to the OS credential vault, not about Gatekeeper.
# macOS ties each stored secret to the code identity of the program that created
# it, and an ad-hoc signature has no stable identity to tie to: its designated
# requirement pins the exact code hash, so every rebuild reads as a different
# program and the user is asked to authorise access again on the next launch.
# A Developer ID requirement names the identifier and the team instead, which is
# why locald carries an embedded Info.plist to keep that identifier fixed.
#
# Explicit beats discovered: CI sets APPLE_SIGNING_IDENTITY, including to "-" for
# builds that are deliberately untrusted, and that choice is honoured as given.
SIGNING_IDENTITY="${APPLE_SIGNING_IDENTITY:-}"
if [[ -z "${SIGNING_IDENTITY}" ]]; then
  SIGNING_IDENTITY="$(security find-identity -v -p codesigning 2>/dev/null \
    | sed -n 's/.*"\(Developer ID Application: .*\)".*/\1/p' | head -1)"
fi
SIGNING_IDENTITY="${SIGNING_IDENTITY:--}"
if [[ "${SIGNING_IDENTITY}" == "-" ]]; then
  echo "signing: ad-hoc (no Developer ID identity available)"
  echo "signing: expect a keychain prompt on each rebuild of locald"
else
  echo "signing: ${SIGNING_IDENTITY}"
fi

sign() {
  local target="$1"
  shift
  local args=(--force --options runtime --sign "${SIGNING_IDENTITY}" "$@")
  # A timestamp needs the network and means nothing ad-hoc, so it is only worth
  # paying for on the signatures that can actually be notarised.
  if [[ "${SIGNING_IDENTITY}" != "-" ]]; then
    args+=(--timestamp)
  fi
  codesign "${args[@]}" "${target}"
}

# Re-seal copied Mach-O sidecars before executing smoke tests. Cargo's linker
# signature is valid for the build output inode, but overwriting an existing
# destination can leave macOS's executable-signature cache rejecting that
# copied vnode with SIGKILL until it is explicitly signed again.
sign "$OUT_DIR/lemma-locald-$TRIPLE"
sign "$OUT_DIR/lemma-agent-host-$TRIPLE"
sign "$OUT_DIR/lemma-runtime-$TRIPLE"
# Virtualization.framework checks the code signature of the executable that
# creates the VM. Keep the helper as a pre-signed app resource: Tauri applies
# the app entitlement only to its main executable and re-signs externalBin
# sidecars without helper-specific entitlements. Release CI re-signs this helper
# with Developer ID and its entitlement before bundling.
sign "$OUT_DIR/lemma-vz-$TRIPLE" --entitlements desktop/local-runtime/macos-vz/lemma-vz.entitlements.plist
echo "locald: $OUT_DIR/lemma-locald-$TRIPLE"
echo "agent host: $OUT_DIR/lemma-agent-host-$TRIPLE"
echo "runtime bridge: $OUT_DIR/lemma-runtime-$TRIPLE"
echo "VZ helper: $OUT_DIR/lemma-vz-$TRIPLE"
"$OUT_DIR/lemma-locald-$TRIPLE" --version >/dev/null && echo "locald: smoke ok"
# Prove the embedded Info.plist survived the link. Without it codesign invents an
# identifier from the binary's contents, the credential vault treats the next
# build as a different program, and the app re-prompts for access on launch --
# all of which looks like working software until someone opens it.
for helper in locald agent-host runtime vz; do
  identifier="$(codesign -dv "$OUT_DIR/lemma-$helper-$TRIPLE" 2>&1 \
    | sed -n 's/^Identifier=//p')"
  if [[ "${identifier}" != "work.lemma.$helper" ]]; then
    echo "$helper signed as '${identifier}', expected work.lemma.$helper" >&2
    exit 1
  fi
  echo "$helper: identifier ${identifier}"
done
"$OUT_DIR/lemma-agent-host-$TRIPLE" --version >/dev/null \
  && echo "agent host: smoke ok"
"$OUT_DIR/lemma-runtime-$TRIPLE" --version >/dev/null && echo "runtime bridge: smoke ok"
"$OUT_DIR/lemma-vz-$TRIPLE" --version >/dev/null && echo "VZ helper: smoke ok"
codesign -d --entitlements :- "$OUT_DIR/lemma-vz-$TRIPLE" 2>&1 \
  | grep -F "com.apple.security.virtualization" >/dev/null \
  && echo "VZ helper: virtualization entitlement ok"
