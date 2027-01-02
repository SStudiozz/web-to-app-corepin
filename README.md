# WebToApp + Performance Core Pin

Patch repo for **[shiaho777/web-to-app](https://github.com/shiaho777/web-to-app) v3.1.1**.

## What we added
- **JNI performance core pin** (`libcr_core_pin.so`) — big.LITTLE scan + `sched_setaffinity` for heavy native threads
- **JS bridge `Android.*`** (`scanCores`, `autoPinHeavy`, `setWorkerPriority`, `pinWorkerToPerfCore`)
- **Advanced WebView UI toggles**: Performance core pin + Hardware acceleration (defaults **on**)
- **Hardware acceleration** on shell/app manifests for exported & builder APKs
- Wired in **ShellActivity** + **WebViewActivity**
- **Crash report for exported APKs**: on any uncaught exception (even ~1ms after launch), writes full failure details to **Downloads/report.txt** (MediaStore + legacy + app-private backup). Zero cost when not crashing.

## Build APKs
GitHub → **Actions** → **Build CorePin APKs** → **Run workflow**  
Then download the APK artifacts from the run.

Upstream project remains as published by shiaho777.
