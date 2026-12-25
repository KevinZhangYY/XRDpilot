<p align="center">
  <img src="docs/assets/xrdpilot.png" width="100%" alt="XRDpilot · Rietveld refinement for powder XRD with GSAS-II and FullProf">
</p>

<p align="center">
  <strong><a href="https://github.com/KevinZhangYY/XRDpilot/releases/download/v0.5.0/XRDpilot-0.5.0.zip">Download v0.5.0</a></strong>　·　
  <a href="pilot.example.toml">Configuration</a>　·　
  <a href="docs/guide.md">Manual (Chinese)</a>　·　
  <a href="README.md">简体中文</a>
</p>

**XRDpilot** runs GSAS-II and FullProf on your computer. Load a powder pattern and one or more CIFs, then watch the calculated profile, residuals and Rwp update as refinement proceeds. Choose the parameters yourself, run a fixed search or ask an AI agent to propose one trial at a time. Each trial records what changed and why the model was kept or rejected.

## Quick start

Use Python 3.11 or later. Install [GSAS-II](https://github.com/AdvancedPhotonSource/GSAS-II) or [FullProf](https://fullprof.gitlab-pages.ill.fr/fullprof/downloads.html) separately. The tested configurations use macOS, GSAS-II 5.11.0 and FullProf 8.20. The interface is in Chinese. Install Source Han Sans CN Regular and Bold for figure export.

Unpack the [release bundle](https://github.com/KevinZhangYY/XRDpilot/releases/download/v0.5.0/XRDpilot-0.5.0.zip) and run `python3 install.py` in the extracted directory. Edit the generated `pilot.local.toml` using [the template](pilot.example.toml). Set the Python interpreter and module paths for GSAS-II or the absolute path to the FullProf `fp2k` executable.

```sh
source .venv/bin/activate
xrdpilot ui
```

Open [the local workbench](http://127.0.0.1:8501). On Windows use `py -3 install.py` and `.venv\Scripts\xrdpilot.exe ui`. For a source checkout, create a virtual environment, activate it, run `python -m pip install .` and then `xrdpilot init` to generate the configuration.

## Reproduce the demo

From the activated environment, run four fixed trials per engine. With one engine installed, replace `both` with `gsas2` or `fullprof`. Choose a fresh output directory for each run.

```sh
xrdpilot agent examples/demo.xy --cif examples/demo.cif \
  --engine both --provider fixed --rounds 4 --out runs/demo
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/demo-dark.png">
  <img src="docs/assets/demo.png" width="100%" alt="FullProf profile with offset residuals and the retained Rwp of both engines over four fixed trials. Hollow markers indicate rejected trials.">
</picture>

| Engine | Initial Rwp | Retained Rwp | Rp | a (Å) |
| --- | ---: | ---: | ---: | ---: |
| GSAS-II | 9.051% | 9.051% | 7.221% | 3.500035 |
| FullProf | 9.160% | 8.788% | 6.899% | 3.500021 |

The [synthetic pattern](examples/demo.xy) includes Poisson noise. Its cubic cell has a = 3.50000 Å and the starting CIF uses 3.502 Å. The left panel shows observed points, the calculated profile in red and the offset difference in teal. On the right, solid lines show retained values. Hollow circles mark rejected trials. For example, the third GSAS-II trial reached 8.930% but produced a negative width parameter.

Use `summary.csv` and `rounds.csv` to review results. Each engine directory contains the profile, exported figures, native files and logs. Phase screening is limited to user-supplied CIFs. Reported fractions are relative to the modeled crystalline phases.

## Optional AI guidance

Manual refinement and fixed search run offline. For guided trials, install the [Codex CLI](https://developers.openai.com/codex/cli/) and sign in with your own account using `xrdpilot login`. Run `xrdpilot login --status` to check the session or `xrdpilot logout` to end it. Change `--provider fixed` to `--provider codex` and select a new output directory. A compatible remote HTTPS API is also supported.

The CLI manages a separate login for each operating system user. The workbench is designed for one person on a local machine. Online inference uses your own account and sends relative diagnostics, candidate match statistics and any instructions you enter. Raw scans, CIFs, file paths, absolute peak positions and absolute Rwp are excluded from the automatic summary.

[Release files and checksums](https://github.com/KevinZhangYY/XRDpilot/releases/tag/v0.5.0) · [Citation](CITATION.cff) · [BSD-3-Clause](LICENSE)

Please also cite the refinement engines and structural data sources used in your research.
