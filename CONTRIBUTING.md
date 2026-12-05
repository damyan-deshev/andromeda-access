# Contributing

Use the interactive demo and standalone emulator for reproducible development. Create a virtual environment before installing Python packages:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

For protocol changes, describe the controller model, firmware, relevant wire bytes and expected result. Add a synthetic fixture that exercises the behavior. Explain which public protocol documentation or authorized observations support the change.

Contribute independently written implementations and concise interoperability facts. Keep proprietary executables, firmware, decompiler/disassembler exports, vendor manuals, resident databases, real card identifiers and access histories in your own private workspace. See [interoperability](docs/interoperability.md) for the current release scope.

Changes to the Mac launcher can be built with the `mac-build` extra and `python native/build_macos.py`. Dependency notices are bundled with each application.
