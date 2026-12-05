# Third-party notices

Andromeda Access implementation code is MIT licensed. Components bundled in the macOS applications retain the licenses listed here. Each application contains this file, the project license and the `third_party` directory under `Contents/Resources`.

| Component | Distributed license material |
| --- | --- |
| CPython 3.12.11 | [Python license](third_party/licenses/python-cpython.txt), [standard-library notices](third_party/licenses/python-stdlib.txt) |
| CPython HACL hash implementations | [MIT notice](third_party/licenses/hacl-mit.txt) |
| KaRaMeL support headers | [Copyright notice](third_party/licenses/karamel-apache-notice.txt), [Apache 2.0](third_party/licenses/apache-2.0.txt) |
| BLAKE2 | [CC0 notice](third_party/licenses/blake2-cc0-notice.txt), [CC0 1.0](third_party/licenses/cc0-1.0.txt) |
| psutil 7.2.2 | [BSD 3-clause](third_party/licenses/psutil.txt) |
| PyInstaller 6.22.3 | [Bootloader exception and licensing](third_party/licenses/pyinstaller.txt), [runtime notices](third_party/licenses/pyinstaller-runtime-notices.txt), [Apache 2.0](third_party/licenses/apache-2.0.txt) |

The bundled Python library includes statically linked bzip2, libffi, mpdecimal, Expat, OpenSSL 3, liblzma and libuuid. Their exact upstream license texts are in [third_party/licenses](third_party/licenses). The directory also includes the ncurses, libedit and zlib notices associated with the build; the macOS package links to the system copies of those libraries. The application uses system Cocoa, WebKit and Swift frameworks.

Python was obtained from the python-build-standalone 20250818 distribution. Its full-archive metadata identifies the component license files. All fifteen file-backed Mach-O sections of the installed Python library match that archive's library; the stripped file's overall hash differs. [manifest.json](third_party/manifest.json) records the release, archive checksum, versions and notice hashes. The corresponding upstream projects and source locations are linked there.

The PyInstaller bootloader exception allows distribution of the combined application under its chosen license. The application includes the relevant Apache runtime-hook notices. Build tools such as setuptools, packaging, macholib and altgraph are used to construct the bundle; their Python packages are not shipped in the application.
