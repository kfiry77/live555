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

## Raspberry Pi (self-hosted, optional)

The [Raspberry Pi workflow](../workflows/live555-build-raspberry-pi.yml) builds
the same `import` revision natively on a maintainer-owned 64-bit Raspberry Pi
OS worker. It runs each day at 06:47 UTC and after ordinary pushes to `import`.
The daily sync does not wait for it, so a newly imported release is built at
the next scheduled Pi run. To run it manually, open **Build current LIVE555 on
Raspberry Pi** in **Actions**, choose **Run workflow**, and select `import`.

| Platform | Build profile |
| --- | --- |
| Raspberry Pi OS 64-bit | self-hosted `self-hosted-rpi64`, `genMakefiles raspberrypi`, `CPPFLAGS="-include limits.h"`, no OpenSSL |

The upstream profile sets `-DNO_STD_LIB=1`, which drops the `<limits.h>` that
`liveMedia` needs for `UINT_MAX`. The workflow forces that header through
`CPPFLAGS`; the upstream config file is unchanged. The job checks the same
libraries and programs as the hosted builds.

The Pi build is optional and separate from the hosted workflow. Its failure,
or an offline worker, does not change the hosted result or delay the daily
sync. While the worker is offline, only the newest requested Pi run waits;
GitHub fails a job that waits about 24 hours without a runner.

### Runner setup

This repository is public, so the worker must be treated as running untrusted
code:

- Register the runner for this repository with the `self-hosted-rpi64` label.
- Run it under a dedicated unprivileged account without `sudo`, secrets, or
  credentials for other systems. Keep the Pi on a network segment without
  access to sensitive hosts.
- Preinstall `cc`, `c++`, `make`, and `ar` with GCC 12 or newer (for example,
  `build-essential` on Raspberry Pi OS Bookworm). The workflow checks for these
  tools and never installs software.
- In **Settings > Actions > General**, require approval for fork pull request
  workflows from all outside collaborators. A fork pull request can contain
  its own workflow aimed at the runner's label.
