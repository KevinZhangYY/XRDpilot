<p align="center">
  <img src="docs/assets/xrdpilot.png" width="100%" alt="XRDpilot · GSAS-II 与 FullProf 粉末 XRD Rietveld 精修工作台">
</p>

<p align="center">
  <strong><a href="https://github.com/KevinZhangYY/XRDpilot/releases/download/v0.5.0/XRDpilot-0.5.0.zip">下载 v0.5.0</a></strong>　·　
  <a href="QUICKSTART.md">安装指南</a>　·　
  <a href="docs/guide.md">使用手册</a>　·　
  <a href="README.en.md">English</a>
</p>

**XRDpilot** 是一款开源的粉末 XRD 精修工作台。导入衍射谱与 CIF，在本机运行 GSAS-II 或 FullProf，边算边看拟合曲线、差谱和 Rwp。你可以手动选参数，也可以让 AI 根据残差建议下一轮试算，逐轮查看采纳或回退的依据。

## 同一份谱，两套内核

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/demo-dark.png">
  <img src="docs/assets/demo.png" width="100%" alt="左图为合成立方样品的 FullProf 全谱拟合与下移差谱。右图为两套内核的四轮固定搜索记录。FullProf 的 Rwp 从 9.160% 降至 8.788%，GSAS-II 保留基准方案。">
</picture>

右图的实线连接每轮保留的 Rwp，空心点表示回退的试算。第 3 轮，GSAS-II 的 Rwp 降至 8.930%，但峰宽参数为负。第 4 轮，FullProf 的 Rwp 降至 8.763%，增加背景参数后 BIC 升高。两次试算都保留了上一轮的模型。

| 精修内核 | 基准 Rwp | 最终 Rwp | 最终 Rp | 晶格常数 a (Å) |
| :--- | ---: | ---: | ---: | ---: |
| GSAS-II | 9.051% | 9.051% | 7.221% | 3.500035 |
| FullProf | 9.160% | 8.788% | 6.899% | 3.500021 |

本例使用带泊松噪声的[合成衍射谱](examples/demo.xy)和[初始结构](examples/demo.cif)。模拟晶格常数为 3.50000 Å，初值为 3.502 Å。两套内核各运行四轮固定搜索，全程无需 AI 账号。结果用于验证流程，不能据此判断两套内核在实验样品上的优劣。

<details>
<summary><strong>复现这组结果</strong></summary>

安装并配置两套内核后，在项目目录执行以下命令。再次运行时请更换输出目录。

```sh
xrdpilot agent examples/demo.xy --cif examples/demo.cif \
  --engine both --provider fixed --rounds 4 --out runs/demo
```

打开 `runs/demo/summary.csv` 查看晶格参数和拟合指标，打开 `runs/demo/rounds.csv` 查看试算条件与判定。使用源码版时，可执行 `python tools/readme_figures.py runs/demo` 重绘上图。

</details>

## 快速开始

准备 Python 3.11 或更高版本，另行安装 [GSAS-II](https://github.com/AdvancedPhotonSource/GSAS-II) 或 [FullProf](https://fullprof.gitlab-pages.ill.fr/fullprof/downloads.html) 中的至少一套。中文出图使用思源黑体 Source Han Sans CN。已在 macOS 上测试 GSAS-II 5.11.0 与 FullProf 8.20。

1. 解压[个人部署包](https://github.com/KevinZhangYY/XRDpilot/releases/download/v0.5.0/XRDpilot-0.5.0.zip)，在解压目录运行 `python3 install.py`。
2. 编辑生成的 `pilot.local.toml`，参照[配置模板](pilot.example.toml)填写内核的绝对路径。
3. 运行 `.venv/bin/xrdpilot ui`，打开 [本机工作台](http://127.0.0.1:8501)。macOS 也可双击 `XRDpilot.command`。Windows 用户请参阅[安装指南](QUICKSTART.md)。
4. 在「新建精修」中选择 `examples/demo.xy` 和 `examples/demo.cif`，选择已配置的内核和「手动精修」，开始第一次计算。

<details>
<summary><strong>从源码安装</strong></summary>

```sh
git clone https://github.com/KevinZhangYY/XRDpilot.git
cd XRDpilot
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
xrdpilot init
```

配置好 `pilot.local.toml` 后运行 `xrdpilot ui`。命令行示例默认已激活虚拟环境。

</details>

## 选择精修方式

| 方式 | 如何选择下一步 | 适用场景 |
| --- | --- | --- |
| 手动精修 | 自行设置晶胞、零点、背景、峰形、取向等参数 | 检验明确的结构或仪器假设 |
| 固定搜索 | 按预设顺序试算，每轮检查收敛、物理约束、Rwp 与 BIC | 离线优化，建立等轮数对照 |
| AI 辅助 | 根据残差峰形、参数变化和历史试算选择动作，或从提供的候选 CIF 中建议试加物相 | 逐轮排查失配，审阅决策依据 |

**个人登录**　选择「自动精修 → 个人 Codex CLI → 登录 Codex」，用自己的账号授权。也可在已激活的环境中执行 `xrdpilot login`。登录状态由本机 Codex CLI 单独保存，推理使用个人在线账号的额度。也支持[兼容 API](docs/guide.md#兼容-api)。

**数据范围**　手动精修与固定搜索在本机运行。启用在线 AI 后，发送相对残差、参数变化、候选匹配统计等[摘要](docs/guide.md#兼容-api)及你填写的偏好。原始谱、CIF、绝对峰位和绝对 Rwp 均不进入自动摘要。工作台面向单人本机部署。

## 从输入到复核

- **输入**　支持等步长常波长粉末谱，包括 XY、部分 RAW1.01、FI/DA、RAS 和 XRDML。使用原始计数拟合，保留背景。请先确认波长、空间群和占位率。
- **输出**　导出 PDF、SVG、PNG 精修图与 CSV 数据。每个内核保留独立工程、原生控制文件和计算日志，便于复核 GPX 或 PCR。自动精修同时保存每轮决策与差谱诊断。
- **物相判定**　候选筛选范围限于提供的 CIF。模型含量表示已建模晶相的相对比例。宽残差本身不足以确证非晶相，低 Rwp 也不能单独证明结构正确。

[输入与模型限制](docs/guide.md#模型和输入限制) · [等轮数对照](docs/guide.md#等次数对照) · [版本与校验值](https://github.com/KevinZhangYY/XRDpilot/releases/tag/v0.5.0) · [引用](CITATION.cff) · [BSD-3-Clause](LICENSE)

研究中使用 XRDpilot 时，请同时引用实际使用的精修内核及结构数据来源。
