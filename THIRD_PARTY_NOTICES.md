# Third-party notices

The [project license](LICENSE) covers pooka and its inherited source.
The components listed below carry their own license notices.

## Playwright Core — Apache 2.0

The Chrome work profile uses Playwright Core with the installed Google Chrome executable. The desktop runtime includes the package license, NOTICE and ThirdPartyNotices.txt alongside the driver.

## psutil — BSD 3-Clause

The local schedule worker uses `psutil` to check available system memory before
starting a job. Its Python package includes the upstream license and copyright
notice in the desktop bundle.

## VeilKit — MIT

POOKA uses three portions of the [VeilKit](https://github.com/pooka-dev/veilkit-oss)
Python source. The source paths below are relative to VeilKit's
`packages/veilkit/src/veilkit/` directory.

| Source snapshot | POOKA use | Upstream snapshot SHA-256 |
| --- | --- | --- |
| `_detection.py` from a pre-release worktree | [Structured PII detection](backend/pipeline/privacy/_veilkit_detection.py) | `ef72c7ae361800e6199e0e554283f31b07b46fa5d919c345ffe327ae9c096ea6` |
| `docx.py` from a pre-release worktree | [Adapted Word inline hyphen handling](backend/pipeline/file_pseudonyms/formats.py) | `4ca77e38f35c12d45eeee6e4f068a20b8d17c79d829acf451cb9af41b257abf2` |
| `_keyset_crypto.py` at `7e82d64b344460efac7c894a2d7fdf891f56e9f6` | [Authenticated room keyset encryption](backend/app/services/pii/_veilkit_keyset_crypto.py) | `48b261bb591395d95734f8141fe3653485435f29099c79a2736bdbff0c3c0db5` |

The [original MIT notice](backend/pipeline/privacy/VEILKIT-LICENSE.txt) ships
with the desktop app and applicable Python distributions. POOKA manages file
vaults in its own SQLite database and uses its `cryptography` dependency for
keyset encryption. The standalone pipeline distributions carry their own
vendored notices.

The app and desktop installer use VeilKit OSS 0.1.1 from
[the pinned commit](desktop/veilkit-lock.json). The installer ships the wheel
with its Python metadata and MIT license. The app uses its text veil/unveil API
and the desktop bundle also uses its structured detector and Office matcher.

## Univer Sheets — Apache License 2.0

The local XLSX editor loads the open-source `@univerjs/preset-sheets-core` and
`@univerjs/presets` 1.6.2. The desktop build includes the upstream license.
POOKA reads and writes workbook files with its local OOXML path.

[Univer source and license](https://github.com/dream-num/univer/tree/v1.6.2)

## Dark theme palettes — MIT

The values in `desktop/workspace-dark-themes.json` are adapted from these
sources. Palette colors are mapped to pooka's UI and syntax roles. Some
colors are adjusted for text and control contrast. Upstream extension code
and assets are outside these adaptations.

| Palette | Pinned source | Copyright |
| --- | --- | --- |
| Dracula | [VS Code color source](https://github.com/dracula/visual-studio-code/blob/b50e62e320906d5f57a8bf05fd6ddf23b890d6dd/src/dracula.yml) · [License](https://github.com/dracula/visual-studio-code/blob/b50e62e320906d5f57a8bf05fd6ddf23b890d6dd/LICENSE) | Copyright (c) 2016 Dracula Theme |
| Catppuccin Mocha | [Official VS Code port](https://github.com/catppuccin/vscode/tree/befc9e6fc41980f4241408f7049755d47c06ff45) · [Mocha source](https://github.com/catppuccin/palette/blob/07d02aa110ef9eb7e7427afca5c73ba9cf7f8ebd/palette.json) · [Palette license](https://github.com/catppuccin/palette/blob/07d02aa110ef9eb7e7427afca5c73ba9cf7f8ebd/LICENSE) | Copyright (c) 2021 Catppuccin |
| Tokyo Night | [VS Code color source](https://github.com/tokyo-night/tokyo-night-vscode-theme/blob/7c0f11eaef322f293621ca7befe462214b7ea468/themes/tokyo-night-color-theme.json) · [License](https://github.com/tokyo-night/tokyo-night-vscode-theme/blob/7c0f11eaef322f293621ca7befe462214b7ea468/LICENSE.txt) | Copyright (c) 2018-present Enkia |
| Nord | [VS Code color source](https://github.com/nordtheme/visual-studio-code/blob/8ead09822c02d0d49d0f764104505e5a34d3689f/themes/nord-color-theme.json) · [License](https://github.com/nordtheme/visual-studio-code/blob/8ead09822c02d0d49d0f764104505e5a34d3689f/license) | Copyright (c) 2016-present Sven Greb <development@svengreb.de> (https://www.svengreb.de) |
| Rosé Pine | [VS Code color source](https://github.com/rose-pine/vscode/blob/d8f5ebe8e096fa833e997c07eb7685ee1677a4ba/themes/rose-pine-color-theme.json) · [License](https://github.com/rose-pine/vscode/blob/d8f5ebe8e096fa833e997c07eb7685ee1677a4ba/LICENSE) | Copyright (c) 2021 Rosé Pine |
| Ayu Mirage | [VS Code color source](https://github.com/ayu-theme/vscode-ayu/blob/605c9c8504682854d77adc0b630742182a86676b/ayu-mirage.json) · [License](https://github.com/ayu-theme/vscode-ayu/blob/605c9c8504682854d77adc0b630742182a86676b/LICENSE) | Copyright (c) 2016 Ike Kurghinyan |
| GitHub Dark | [VS Code color source](https://github.com/primer/github-vscode-theme/blob/cd78e5e4e7bcf132a6f428ae0f32264bb1b729cf/src/colors.js) · [Theme license](https://github.com/primer/github-vscode-theme/blob/cd78e5e4e7bcf132a6f428ae0f32264bb1b729cf/LICENSE) · [Primer Primitives 7.10.0 colors](https://unpkg.com/@primer/primitives@7.10.0/dist/json/colors/dark.json) · [Primitives license](https://unpkg.com/@primer/primitives@7.10.0/LICENSE) | Copyright (c) 2020 Primer. Copyright (c) 2018 GitHub Inc. |

The following license terms apply to each palette and copyright above.

```
MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## A2UI — Apache License 2.0

<https://github.com/a2ui-project/a2ui> (reviewed at commit `613d1a569`). Used as
published packages: `a2ui-agent-sdk` and `a2ui-core` (PyPI), `@a2ui/react`,
`@a2ui/web_core` and `@a2ui/markdown-it` (npm). No A2UI source is copied into
this repository; each package ships its own LICENSE. The catalog id and wire
format of `backend/app/agents/catalogs/office_v1.json` follow the A2UI v1.0
catalog specification. Copyright 2024 Google LLC and A2UI contributors.

## OfficeCLI — Apache License 2.0

<https://github.com/iOfficeAI/OfficeCLI>, release v1.0.163 (commit `fecece3ee`).

- The `officecli` binary is downloaded at install / image build time from the
  project's GitHub releases (`backend/scripts/install-officecli.sh`) and is not
  stored in this repository.
- `backend/skills/officecli*/SKILL.md` are copied unmodified from the
  project's `skills/` directory. Its LICENSE and NOTICE are included as
  `backend/skills/OFFICECLI-LICENSE` and `backend/skills/OFFICECLI-NOTICE`.

OfficeCLI NOTICE:

```
OfficeCLI
Copyright 2026 OfficeCLI (https://OfficeCLI.AI)

Created and maintained by goworm.

This product is licensed under the Apache License, Version 2.0.
You may obtain a copy of the License in the LICENSE file or at
http://www.apache.org/licenses/LICENSE-2.0

This NOTICE file is part of the required attribution under
Section 4 of the Apache License, Version 2.0. Redistributions
of this work, with or without modification, must retain this
notice.
```

The full text of the Apache License 2.0 is in `backend/skills/OFFICECLI-LICENSE`
and at <https://www.apache.org/licenses/LICENSE-2.0>.

## Archify — Apache License 2.0

<https://github.com/tt-a1i/archify>, release v3.3.0 (commit `af3aaf3c3676`).

- The Archify package (`archify.zip`) is downloaded for local development by
  `backend/scripts/install-archify.sh` (sha256-pinned). Release builds exclude
  the renderer and its artwork. The optional package runs under Node.js and its
  `LICENSE`, `LICENSE-MIT`, `NOTICE` and `THIRD_PARTY_NOTICES.md` (bundled
  fonts, brand marks) ship inside the package.
- `backend/skills/archify/SKILL.md` is adapted from Archify's `SKILL.md` and
  `references/authoring-defaults.md` (modified: rewritten for this server's
  `diagram` tools; CLI, browser and repository steps removed). The rules
  embedded in `backend/app/services/diagram/spec.py` are condensed from the
  same reference. Archify's LICENSE and NOTICE are included as
  `backend/skills/ARCHIFY-LICENSE` and `backend/skills/ARCHIFY-NOTICE`.

The Apache-2.0 license covers Archify's software. Its packaged third-party
assets carry their own terms. The v3.3.0 notices list the Vue.js artwork under
`CC-BY-NC-SA-4.0` and the Jenkins and Rust marks under ShareAlike licenses.
Review those terms for the assets retained in a redistribution, and ship the
applicable notices with that bundle. [Vue artwork terms](https://github.com/vuejs/art/blob/a1c78b74569b70a25300925b4eacfefcc143b8f6/README.md)

Archify NOTICE (excerpt; full text in `backend/skills/ARCHIFY-NOTICE`):

```
Archify
Copyright (c) 2026 tt-a1i (Archify)
Copyright (c) 2025 Cocoon AI

Archify is distributed under the Apache License, Version 2.0 (LICENSE),
except where a file, package manifest, or third-party notice specifies otherwise.

Archify originated from Cocoon-AI/architecture-diagram-generator:
https://github.com/Cocoon-AI/architecture-diagram-generator
```

## kordoc — MIT

<https://github.com/chrisryugj/kordoc>, release 4.25.14, copyright (c) 2026 chrisryugj.
Used as a published npm package. pooka pins the package and its dependencies
in `backend/kordoc/package-lock.json` and installs it for HWP and HWPX text
extraction. The installed package carries its upstream `LICENSE`, `NOTICE` and
`THIRD_PARTY/` files. See the [upstream license](https://github.com/chrisryugj/kordoc/blob/v4.25.14/LICENSE).

## MCP Python SDK — MIT

The optional `archify-mcp` extra uses `mcp` and `mcp-types`, both resolved to
2.3.0 in `backend/uv.lock`. The published Python packages include their MIT
notices. [Upstream project](https://github.com/modelcontextprotocol/python-sdk)

## Vendored UI components — MIT

`frontend/src/components/8starlabs-ui/` adapts components from [8starlabs UI](https://ui.8starlabs.com/), copyright (c) 2025 Tham Kei Lok. `frontend/src/components/kibo-ui/` adapts components from [Kibo UI](https://www.kibo-ui.com/), copyright (c) 2023 — Present shadcnblocks. Each folder keeps the upstream MIT `LICENSE`, and each file names its source and the pooka changes.

The primitive components in `frontend/src/components/ui/`, such as the accordion, dialog and select, are adapted from [shadcn/ui](https://ui.shadcn.com/). They came with the full-stack-ai-agent-template baseline, and some, such as the dialog and select, carry later pooka changes. shadcn/ui is distributed under the following license.

```
MIT License

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Artifact runtime — MIT, ISC, BSD 3-Clause

React artifacts run offline in a sandboxed frame with a bundle the app builds from its own
dependencies: React and React DOM (MIT), Recharts (MIT) and its d3 and Redux packages (ISC, MIT,
BSD 3-Clause through `victory-vendor`), lucide-react (ISC), and Tailwind CSS (MIT) for the
utility styles. The app converts artifact JSX with [Sucrase](https://github.com/alangpierce/sucrase)
(MIT). `frontend/scripts/build-artifact-runtime.mjs` refuses any non-permissive license, writes
every bundled package's license text to `public/artifact-runtime/licenses.txt`, and a React artifact
exported as HTML carries those notices inside the file.

## Brand icons — CC BY 4.0 and CC0

`frontend/src/components/marketing/brand-icon.tsx` draws the AWS, Microsoft and Slack marks from [Font Awesome Free](https://fontawesome.com/) 6 through [react-icons](https://github.com/react-icons/react-icons) 5.7.0. Font Awesome Free icons are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) by Fonticons, Inc. The other marks come from [Simple Icons](https://simpleicons.org/) (CC0 1.0). The marks remain trademarks of their owners and identify the services pooka connects to.

## Desktop runtime and chat components

The installer includes Electron, its Chromium notices, CPython, Node.js and the
installed dependencies from the backend and frontend lockfiles. The desktop
stage copies the pinned Node.js release notice into `NODE-LICENSE` on each
platform. Python packages carry their installed license metadata. The desktop
stage includes the OFL notices for the bundled Pretendard, Geist Mono and Bricolage
Grotesque fonts. [Pretendard 1.3.9 license](desktop/notices/pretendard-v1.3.9-LICENSE) · [Node.js 24.18.0 license](desktop/notices/node-v24.18.0-LICENSE)

The room interface uses assistant-ui and AG-UI for CLI chat, and A2UI for
document review. The privacy pipeline uses RapidFuzz, pyahocorasick and regex.
ego-lite and the account-based CLIs are discovered on the user's device.

## Optional image OCR and document fixtures

The `image-ocr` extra installs RapidOCR 3.10.0 with its packaged ONNX models.
The wheel includes `LICENSE` and `MODEL_LICENSES.md`. Preserve both notices in distributions of this extra. Pillow handles local pixel decoding and PNG re-encoding, and ONNX Runtime runs the OCR models on the CPU. [RapidOCR](https://github.com/RapidAI/RapidOCR) · [Model notices](https://github.com/RapidAI/RapidOCR/blob/v3.10.0/python/MODEL_LICENSES.md) · [Pillow](https://python-pillow.org/) · [ONNX Runtime](https://onnxruntime.ai/)

The synthetic quote fixtures in `backend/tests/fixtures/documents/` were created for this repository. OfficeCLI produced the workbook, kordoc generated the HWPX, and the fixture-generation tool `@rhwp/core` 0.9.0 exported the binary HWP 5 file. [rhwp](https://github.com/edwardkim/rhwp)

### Desktop document privacy

Aho-Corasick matching uses pyahocorasick (BSD-3-Clause and public-domain portions as declared by its wheel). The regex package declares Apache-2.0 AND CNRI-Python. RapidFuzz (MIT) scores aliases for human review. The optional CPU tier uses ONNX Runtime (MIT), Hugging Face Tokenizers (Apache-2.0) and NumPy (BSD-3-Clause). [pyahocorasick](https://github.com/WojciechMula/pyahocorasick) · [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) · [ONNX Runtime](https://github.com/microsoft/onnxruntime) · [Tokenizers](https://github.com/huggingface/tokenizers) · [NumPy](https://github.com/numpy/numpy)

The optional download of `atonlee/koelectra-ko-pii-ner` is pinned to revision `1e75c01e707232401883cf364151bbe2e560c708`. The author identifies Apache-2.0 for the weights and CC BY 4.0 for the two training datasets BCCard/pii-masking-openpii-finance and townboy/korean-pii-dataset. The installer retains the author's original model card with the downloaded weights. The application remaps BIO entity labels to local document categories. [Model and training-data credits](https://huggingface.co/atonlee/koelectra-ko-pii-ner/blob/1e75c01e707232401883cf364151bbe2e560c708/README.md)
