<p align="center">
  <img src="docs/assets/xrdpilot.png" width="100%" alt="XRDpilot · GSAS-II 与 FullProf 粉末 XRD Rietveld 精修工作台">
</p>

# <img src="docs/assets/mark.svg" width="39" height="30" alt=""> XRDpilot

[下载 v0.5.0](https://github.com/KevinZhangYY/XRDpilot/releases/download/v0.5.0/XRDpilot-0.5.0.zip) · [安装指南](QUICKSTART.md) · [使用手册](docs/guide.md) · [English](README.en.md)

XRDpilot 用 GSAS-II 或 FullProf 在本机做粉末 XRD 的 Rietveld 精修。导入衍射谱和起始结构 CIF，就能在浏览器里调整参数，查看每轮的拟合曲线和 R<sub>wp</sub>。也可以让 AI 根据差谱建议下一步试算。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/peaks-dark.png">
  <img width="100%" src="docs/assets/peaks.png" alt="FullProf 对合成谱中 (100)、(110) 和 (210) 峰的拟合。下排为观测值减去计算值。调整峰宽后，(100) 峰顶的负残差明显减小。">
</picture>

图中是[示例合成谱](examples/demo.xy)的三个反射峰。初次拟合时，(100) 峰的计算值在峰顶偏高、两翼偏低。下排的差谱（观测值减计算值）把这个偏差显示得更清楚。改用 U、W 描述峰宽后，25.44° 处的残差从 −380 变为 −87 个计数，全谱 R<sub>wp</sub> 从 9.160% 降到 8.788%。

## 安装

需要 Python 3.11 或更高版本。请另行安装 [GSAS-II](https://github.com/AdvancedPhotonSource/GSAS-II) 或 [FullProf](https://fullprof.gitlab-pages.ill.fr/fullprof/downloads.html)，任选其一即可。

解压[安装包](https://github.com/KevinZhangYY/XRDpilot/releases/download/v0.5.0/XRDpilot-0.5.0.zip)，在解压目录运行 `python3 install.py`。打开生成的 `pilot.local.toml`，按[示例](pilot.example.toml)填入内核路径。在 macOS 或 Linux 上用以下命令启动工作台。

```sh
source .venv/bin/activate
xrdpilot ui
```

[Windows 安装](QUICKSTART.md#安装与启动) · [从源码安装](docs/guide.md#安装)

## 复现上图

在已激活的虚拟环境中，用 FullProf 按固定顺序试算四组参数，无需登录。

```sh
xrdpilot agent examples/demo.xy --cif examples/demo.cif \
  --engine fullprof --provider fixed --rounds 4 --out runs/demo
```

第四轮换了背景模型，R<sub>wp</sub> 又降到了 8.763%。但新增的背景参数使贝叶斯信息准则（BIC）升高，程序最终保留了第二轮的结果。每轮的取舍都记在 `runs/demo/rounds.csv` 里。要继续精修，可以用 FullProf 打开 `runs/demo/fullprof/fit.pcr`。

使用 GSAS-II 时改为 `--engine gsas2`。要比较两个内核，用 `--engine both`，结果会分目录保存。再次运行时请更换输出目录。

## 使用 AI

安装 [Codex CLI](https://developers.openai.com/codex/cli/) 后，在工作台选择「自动精修 → 个人 Codex CLI → 登录 Codex」，用自己的账号登录。上传候选物相的 CIF 后，AI 还可以根据残差峰的匹配情况建议试加哪个相。

原谱和 CIF 留在本机。在线模型会收到[残差和参数变化的摘要](docs/guide.md#兼容-api)，以及你填写的精修偏好。手动精修和固定搜索可以离线运行。

[支持的格式与模型限制](docs/guide.md#模型和输入限制) · [引用](CITATION.cff) · [BSD-3-Clause](LICENSE)
