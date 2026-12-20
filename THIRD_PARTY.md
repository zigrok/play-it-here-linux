# Third-Party Software

The MIT license in [LICENSE](LICENSE) covers this repository's original code and
documentation. It does not cover third-party software, games, or downloaded
artifacts.

| Component | Use | Source and terms |
| --- | --- | --- |
| Proton / Steam / Steam Linux Runtime | Compatibility runtime | Valve; proprietary Steam components and open-source Proton components retain their own licenses. |
| Microsoft XAudio2 Redist 1.2.13 | Game-local x86 audio DLL for ANONYMOUS;CODE | [Microsoft.XAudio2.Redist](https://www.nuget.org/packages/Microsoft.XAudio2.Redist/1.2.13); governed by Microsoft's package license and redistribution terms. Downloaded at apply time, not committed. |
| `mfreadwrite-proxy.c` | Windows Media Foundation reader shim for ANONYMOUS;CODE | Derived from [zigrok/play-it-here](https://github.com/zigrok/play-it-here), MIT. The prebuilt 32-bit DLL under `steampatch/assets/anonymous-code/` is built from this source. |
| GStreamer | Media backend used by Wine/Proton | [GStreamer](https://gstreamer.freedesktop.org/); component and plugin licenses vary. |
| DXVK / Vulkan drivers | Graphics backend provided by Proton | Retain the notices supplied by the Proton/Steam runtime. |

The ANONYMOUS;CODE game files, save data, Steam account data, and logs are not
part of this repository. Users must own and install their own games.

If redistributing a bundle, review the exact artifacts' licenses and notice or
source-availability requirements first. This notice does not grant redistribution
permission for proprietary components.