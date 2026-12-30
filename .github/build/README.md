# Build current LIVE555 source

The [build workflow](../workflows/live555-build-current.yml) compiles and
links the current `import` revision each day at 06:17 UTC, after ordinary
pushes to `import`, and after the [daily sync](../workflows/live555-sync-upstream.yml)
publishes a new release. An import that makes no change does not start a build.
To run it manually, open **Build current LIVE555 source** in **Actions**,
choose **Run workflow**, and select `import`.

| Platform | Build profile |
| --- | --- |
| Linux x64 | `ubuntu-24.04`, `genMakefiles linux`, OpenSSL |
| Linux ARM64 | `ubuntu-24.04-arm`, `genMakefiles linux`, OpenSSL |
| macOS | Apple Silicon `macos-15`, `genMakefiles macosx-bigsur`, OpenSSL |
| Windows MSVC | x64 MSVC/NMake, `genWindowsMakefiles.cmd`, no OpenSSL |
| Windows MinGW | MSYS2 UCRT64 GCC, `genMakefiles mingw`, OpenSSL |

Each job reports the source commit, profile, and result. The workflow checks
the four core libraries, test programs, media server, proxy server, and HLS
proxy. It does not run the programs or publish binaries. The separate
historical release validation and promotion process is not affected.

The Windows compatibility configs for [MSVC](win32config.msvc) and
[MinGW](config.mingw) are used only in the build workspace. Release tags keep
the original upstream files.
