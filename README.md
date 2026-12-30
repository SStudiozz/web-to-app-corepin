# WebToApp + Performance Core Pin

Patch repo for **[shiaho777/web-to-app](https://github.com/shiaho777/web-to-app) v3.1.1**.

## What we added
- **JNI performance core pin** (`libcr_core_pin.so`) — big.LITTLE scan + `sched_setaffinity` for heavy native threads
- **JS bridge `Android.*`** (`scanCores`, `autoPinHeavy`, `setWorkerPriority`, `pinWorkerToPerfCore`)
- **Advanced WebView UI toggles**: Performance core pin + Hardware acceleration (defaults **on**)
- **Hardware acceleration** on shell/app manifests for exported & builder APKs
- Wired in **ShellActivity** + **WebViewActivity**

## Build APKs
GitHub → **Actions** → **Build CorePin APKs** → **Run workflow**  
Then download the APK artifacts from the run.

Upstream project remains as published by shiaho777.


## MobileMoE-M Android runner

An isolated GitHub Actions workflow builds the ARM64 ExecuTorch runner for the MobileMoE-M-PTE model. It does not modify the CorePin APK build. See [Build MobileMoE-M Android Runner](.github/workflows/build-mobilemoe-runner.yml).
