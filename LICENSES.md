# Licences

Every model, library and asset this project uses directly. Checked on 2026-12-22.
Library licences come from the metadata and licence files of the installed versions.

## Models

| Name | Licence | Source |
| --- | --- | --- |
| RF-DETR Nano, Small, Medium (COCO weights) | Apache 2.0 | https://github.com/roboflow/rf-detr (README, "License") |
| DINOv2-small (`facebook/dinov2-small`) | Apache 2.0 | https://huggingface.co/facebook/dinov2-small |

## Libraries

| Name | Version | Licence | Source |
| --- | --- | --- | --- |
| rfdetr | 1.13.2 | Apache 2.0 | https://github.com/roboflow/rf-detr |
| torch | 2.16.0 | Apache 2.0, BSD and others (`Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND ISC AND MIT AND Zlib`) | https://github.com/pytorch/pytorch |
| transformers | 5.27.1 | Apache 2.0 | https://github.com/huggingface/transformers |
| av (PyAV) | 19.1.0 | BSD-3-Clause; its binary wheel bundles FFmpeg and codecs, see below | https://github.com/PyAV-Org/PyAV |
| scipy | 1.18.1 | BSD-3-Clause | https://github.com/scipy/scipy |
| pillow | 13.0.0 | MIT-CMU | https://github.com/python-pillow/Pillow |
| numpy | 2.5.5 | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` | https://github.com/numpy/numpy |
| fastapi | 0.168.4 | MIT | https://github.com/fastapi/fastapi |
| uvicorn | 0.58.0 | BSD-3-Clause | https://github.com/Kludex/uvicorn |
| pytest (development only) | 9.2.0 | MIT | https://github.com/pytest-dev/pytest |
| httpx (development only) | 0.29.0 | BSD-3-Clause | https://github.com/encode/httpx |

The packages these bring along (listed in `uv.lock`) report MIT, BSD, Apache, ISC, PSF, CNRI-Python or, for `tqdm` and
`certifi`, MPL 2.0. All of these allow closed-source commercial use; changes to the MPL files themselves must stay open.

### Bundled inside the PyAV wheel

The macOS wheel ships compiled FFmpeg (it reports "LGPL version 3 or later") together with x264 and x265,
which are both **GPL 2.0** ([x264](https://code.videolan.org/videolan/x264/-/blob/master/COPYING),
[x265](https://bitbucket.org/multicoreware/x265_git/src/master/COPYING)). This
repository doesn't contain that wheel; `uv sync` fetches it from PyPI. Anyone who passes on an installed copy needs an
FFmpeg build without x264 and x265, or has to meet the GPL's terms.

## Assets

| Name | Licence | Source |
| --- | --- | --- |
| Microsoft Rocketbox avatars | MIT | https://github.com/microsoft/Microsoft-Rocketbox (LICENSE.md) |
| B612 font | SIL Open Font License 1.1 | https://github.com/google/fonts/tree/main/ofl/b612 (OFL.txt) |
