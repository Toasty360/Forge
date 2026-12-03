#!/usr/bin/env bash
# Zero-config Developer ID signing + Apple notarization + stapling for Roblox Forge.app.
# Auto-detects the Developer ID Application certificate from Keychain and your
# existing notarytool profile (overridable via env vars).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_BUNDLE="${ROOT}/build/Roblox Forge.app"
ZIP_PATH="${ROOT}/build/RobloxForge.zip"
ENTITLEMENTS="${ROOT}/macos/entitlements.plist"

if [ -z "${SIGNING_IDENTITY:-}" ]; then
  SIGNING_IDENTITY="$(security find-identity -v -p codesigning | sed -n 's/.*"Developer ID Application: \([^"]*\)".*/Developer ID Application: \1/p' | head -n 1)"
fi
: "${SIGNING_IDENTITY:?No 'Developer ID Application' certificate found in Keychain}"

if [ -z "${NOTARY_PROFILE:-}" ]; then
  for cand in robloxforge default notary; do
    if xcrun notarytool history --keychain-profile "${cand}" >/dev/null 2>&1; then
      NOTARY_PROFILE="${cand}"
      break
    fi
  done
fi
: "${NOTARY_PROFILE:?No working notarytool keychain profile found}"

echo "==> Identity: ${SIGNING_IDENTITY}"
echo "==> Notary profile: ${NOTARY_PROFILE}"

if [ ! -d "${APP_BUNDLE}" ]; then
  bash "${ROOT}/macos/build_app.sh"
fi

echo "==> Signing with Hardened Runtime..."
codesign --force --deep --options runtime --timestamp \
  --entitlements "${ENTITLEMENTS}" \
  --sign "${SIGNING_IDENTITY}" \
  "${APP_BUNDLE}"

codesign --verify --deep --strict --verbose=2 "${APP_BUNDLE}"

echo "==> Packaging zip for Apple notarization..."
rm -f "${ZIP_PATH}"
ditto -c -k --keepParent "${APP_BUNDLE}" "${ZIP_PATH}"

echo "==> Submitting to Apple Notary Service..."
xcrun notarytool submit "${ZIP_PATH}" --keychain-profile "${NOTARY_PROFILE}" --wait

echo "==> Stapling notarization ticket..."
xcrun stapler staple "${APP_BUNDLE}"
spctl -a -vv -t exec "${APP_BUNDLE}"

echo "==> Signed & Notarized successfully: ${APP_BUNDLE}"
