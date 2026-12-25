<p align="center">
  <img src="docs/assets/xrdpilot.png" width="100%" alt="XRDpilot · Rietveld refinement for powder XRD with GSAS-II and FullProf">
</p>

# <img src="docs/assets/mark.svg" width="39" height="30" alt=""> XRDpilot

[Download v0.5.0](https://github.com/KevinZhangYY/XRDpilot/releases/download/v0.5.0/XRDpilot-0.5.0.zip) · [Configuration](pilot.example.toml) · [Manual in Chinese](docs/guide.md) · [简体中文](README.md)

XRDpilot runs Rietveld refinements with GSAS-II or FullProf on your computer. Open a powder pattern and a starting CIF in the browser. You can adjust the model by hand or let an AI agent suggest the next trial. The plot and R<sub>wp</sub> update as each trial finishes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/peaks-dark.png">
  <img width="100%" src="docs/assets/peaks.png" alt="FullProf fits to the (100), (110) and (210) reflections of a simulated cubic powder. The lower panels show observed minus calculated counts for both fits.">
</picture>

Look at the (100) reflection on the left. The initial fit overshoots the peak and falls short on both shoulders. The dip in the difference curve below it is easiest to see at 25.44°, where the model predicts 380 counts too many. Refining the width terms U and W brings that error down to 87 counts. Across the [full synthetic pattern](examples/demo.xy), R<sub>wp</sub> drops from 9.160% to 8.788%.

## Installation

You need Python 3.11 or later and a separate installation of [GSAS-II](https://github.com/AdvancedPhotonSource/GSAS-II) or [FullProf](https://fullprof.gitlab-pages.ill.fr/fullprof/downloads.html). Either engine is enough. The browser interface is in Chinese.

Unpack the [release bundle](https://github.com/KevinZhangYY/XRDpilot/releases/download/v0.5.0/XRDpilot-0.5.0.zip) and run `python3 install.py` in the extracted directory. Edit `pilot.local.toml` to point to the Python interpreter and module directory for GSAS-II or the `fp2k` executable for FullProf. On macOS and Linux, run these commands to start the workbench.

```sh
source .venv/bin/activate
xrdpilot ui
```

On Windows, use `py -3 install.py` and `.venv\Scripts\xrdpilot.exe ui`. For a source checkout, activate a virtual environment, run `python -m pip install .` and then `xrdpilot init` to create the configuration file.

## Reproduce the fit

Run the following command in the activated environment. It tries four models in a fixed order using FullProf. No account is required.

```sh
xrdpilot agent examples/demo.xy --cif examples/demo.cif \
  --engine fullprof --provider fixed --rounds 4 --out runs/demo
```

The fourth trial gave a slightly lower R<sub>wp</sub> of 8.763%. The extra background parameters raised the Bayesian information criterion (BIC), so XRDpilot kept the second fit. Open `runs/demo/rounds.csv` to inspect each decision and `runs/demo/fullprof/fit.pcr` to continue in FullProf.

For GSAS-II, use `--engine gsas2`. To run both engines on the same inputs, use `--engine both`. Choose a fresh output directory for each run.

## Optional AI assistance

Install the [Codex CLI](https://developers.openai.com/codex/cli/) and run `xrdpilot login` with your own account. To try a guided search, replace `--provider fixed` with `--provider codex`. If you supply candidate CIFs, the agent can use residual peak matches to decide which phase to try.

The raw scan and CIFs stay on your computer. The online model receives a [summary of the residuals and parameter changes](docs/guide.md#兼容-api) along with any instructions you enter. Manual refinement and fixed search run offline.

[Input formats and limitations](docs/guide.md#模型和输入限制) · [Citation](CITATION.cff) · [BSD-3-Clause](LICENSE)
