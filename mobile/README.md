# nanobot mobile (Capacitor)

Packages the nanobot WebUI as native **iOS** and **Android** apps. The app is a
thin client: it bundles the WebUI and connects to a **remote gateway** running
on your server/PC. Pairing is by **QR code** — the browser WebUI shows one under
**Settings → Pair a mobile device**; the app scans it to capture the gateway URL
+ access secret.

The Python engine does **not** run on the phone. Run `nanobot gateway` on a host
reachable from the device (`host: "0.0.0.0"` + a `tokenIssueSecret`, HTTPS
recommended).

## Prerequisites

- Node.js + npm
- **iOS**: macOS + Xcode + CocoaPods (`sudo gem install cocoapods`)
- **Android**: Android Studio (SDK + platform tools)

## Build

```bash
# 1. Install the Capacitor tooling (once)
cd mobile
npm ci

# 2. Build the WebUI and copy it into the native projects
npm run build            # = build:webui (../webui) + cap sync

# 3. Add the native platforms (once)
npm run add:ios          # npx cap add ios
npm run add:android      # npx cap add android

# 4. Open in the native IDE and run on a device/simulator
npm run open:ios         # Xcode
npm run open:android     # Android Studio
```

After changing WebUI code, re-run `npm run build` (rebuilds `../nanobot/web/dist`
and `cap sync`s it into `ios/` and `android/`).

## Required native config

The QR scanner uses the camera:

- **iOS** — add to `ios/App/App/Info.plist`:
  ```xml
  <key>NSCameraUsageDescription</key>
  <string>Scan the pairing QR code to connect to your nanobot gateway.</string>
  ```
- **Android** — the plugin does **not** declare the camera permission itself
  (requesting an undeclared permission is silently denied, which kills the
  scanner). After `cap add android`, add to
  `android/app/src/main/AndroidManifest.xml`:

  ```xml
  <!-- next to the existing INTERNET permission -->
  <uses-permission android:name="android.permission.CAMERA" />
  <uses-feature android:name="android.hardware.camera" android:required="false" />

  <!-- inside <application>: prefetch the ML Kit barcode module -->
  <meta-data
      android:name="com.google.mlkit.vision.DEPENDENCIES"
      android:value="barcode_ui" />
  ```

  (`android/` is gitignored, so these edits must be reapplied whenever the
  platform is regenerated.)

## How it connects

1. App launches → **Pairing screen** (no saved gateway yet).
2. Scan the QR from the browser WebUI (**Settings → Pair a mobile device**), or
   enter the gateway URL + secret manually.
3. The app saves `{url, secret}` on-device, calls `GET <url>/webui/bootstrap`
   (secret via `X-Nanobot-Auth`) for a short-lived token + `ws_url`, then opens
   the WebSocket. Cross-origin REST is handled natively via `CapacitorHttp`
   (see `capacitor.config.ts`).
4. On later launches it reconnects automatically from the saved config.

To re-pair, use **Sign out** in the app (clears the saved gateway).
