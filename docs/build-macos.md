# Build the macOS applications

The published arm64 release uses CPython3.12.11 from python-build-standalone20250818, psutil7.2.2 and PyInstaller6.22.3. Its bundled notices were reviewed against that exact runtime. The builder verifies the Python code section, dependency versions and notice hashes before packaging.

Install Xcode command line tools and [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository:

```sh
mkdir -p runtime/python
curl --fail --location 'https://github.com/astral-sh/python-build-standalone/releases/download/20250818/cpython-3.12.11%2B20250818-aarch64-apple-darwin-pgo%2Blto-full.tar.zst' -o runtime/python/cpython.tar.zst
echo '29fb93c5166340d0d68a77f3aef2bdb8fd65a988e84746ce69d8cd5ec6b57a27  runtime/python/cpython.tar.zst' | shasum -a 256 -c -
tar -xf runtime/python/cpython.tar.zst -C runtime/python
runtime/python/python/install/bin/python3.12 -m venv --without-pip .venv-mac
uv pip install --python .venv-mac/bin/python -e '.[mac-build]'
.venv-mac/bin/python native/build_macos.py
```

The outputs are `dist/Andromeda Access.app` and `dist/Andromeda Access Demo.app`. Both contain `LICENSE.txt`, `THIRD_PARTY_NOTICES.md` and `third_party/` under `Contents/Resources`. The launcher targets macOS12 or later and is signed ad hoc.

Verify the signatures:

```sh
codesign --verify --deep --strict 'dist/Andromeda Access.app'
codesign --verify --deep --strict 'dist/Andromeda Access Demo.app'
```

To move to a different architecture, Python distribution or dependency version, update the runtime audit, applicable notices and `third_party/manifest.json` together. The Python CLI and browser interface can be run directly from a regular Python3.11+ virtual environment.
