# Build current LIVE555 source

The [build workflow](../workflows/live555-build-current.yml) compiles and
links the current `import` revision each day at 06:17 UTC, after ordinary
pushes to `import`, and after the [daily sync](../workflows/live555-sync-upstream.yml)
publishes a new release. An import that makes no change does not start a build.
To run it manually, open **Build current LIVE555 source** in **Actions**,
choose **Run workflow**, and select `import`.

| Platform | Build profile |
| --- | --- |
| Linux | Ubuntu, `genMakefiles linux`, OpenSSL |
| macOS | `genMakefiles macosx-bigsur`, OpenSSL |
| Windows | x64 MSVC/NMake, `genWindowsMakefiles.cmd`, no OpenSSL |

Each job reports the source commit, profile, and result. The workflow checks
the four core libraries, test programs, media server, proxy server, and HLS
proxy. It does not run the programs or publish binaries. The separate
historical release validation and promotion process is not affected.

The Windows [compatibility config](win32config.msvc) is used only in the build
workspace. Release tags keep the original upstream files.
