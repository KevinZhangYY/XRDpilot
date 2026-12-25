# XRDpilot 使用手册

[项目首页](../README.md) · [个人部署](../QUICKSTART.md) · [配置模板](../pilot.example.toml)

本地粉末 XRD 精修工作台。通过 GSAS-II Python 接口和 FullProf fp2k 子进程处理同一组原始观测与结构模型。提供单内核、双内核、差谱诊断、工程下载及 Matplotlib 出图。支持手动精修、本地规则搜索和 AI 辅助精修。候选结构由用户提供。软件不能独立完成物相确证、仪器标定或非晶定量。

## 安装

本版用于个人电脑部署，工作台仅监听本机。每位使用者在自己的系统账号下登录 Codex。相同系统账号的多个浏览器窗口共用一次登录。请勿把同一工作台进程作为多用户服务。

使用 Python 3.11 或更高版本。下载用户部署包的使用者请先看[安装指南](../QUICKSTART.md)。源码安装可在项目根目录执行以下命令。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
xrdpilot init
```

编辑 pilot.local.toml，填入实际绝对路径。至少配置一个内核。需另装思源黑体 Source Han Sans CN（Regular 与 Bold）。macOS 可将字体装在 ~/Library/Fonts/。

- [GSAS-II](https://github.com/AdvancedPhotonSource/GSAS-II) 的 `python` 指向能导入 GSASII.GSASIIscriptable 并加载二进制扩展的解释器，paths 填入包含 GSASII 目录的父目录及必要附加模块目录。与主程序的 Python 可以不同。
- [FullProf](https://fullprof.gitlab-pages.ill.fr/fullprof/downloads.html) 的 `exe` 为 fp2k 命令行程序的路径，需有执行权限。本版适配 macOS FullProf 8.20 英文文本输出。
- 两个内核由用户另行安装，遵循各自条款。不随本项目分发。已测试 macOS arm64、GSAS-II v5.11.0 (Python 3.11) 及 FullProf 8.20 (x86_64)。

## 运行

```sh
xrdpilot ui
xrdpilot refine examples/demo.xy --cif examples/demo.cif --engine both --out runs/demo
python -m unittest discover -s tests -v
```

在 macOS 上，安装到 .venv 后也可双击 XRDpilot.command。工作台仅监听 127.0.0.1。网页读取当前目录下的 pilot.local.toml 和 runs/。命令行 --engine 可选 gsas2、fullprof 或 both，--cif 后可跟多份文件。--wavelength 默认 1.5406 Å，--coeffs 默认 12，多项式范围 3–24，分段线性背景范围 3–48。每次使用新的输出目录。工程存放在本机。使用 CLI 或 API 模型时，数值摘要会发给所选服务。两个内核分别记录异常。部分失败时 CLI 返回非零状态，保留成功结果。

examples/demo.py 生成带泊松噪声的合成原始立方模型（a = 3.50000 Å，初始 a = 3.502 Å），用于程序回归测试，不代表真实材料。没有 pilot.local.toml 时跳过内核集成测试。若只配置一个内核，请使用相应的单内核命令验证。

## 精修操作

工作台默认打开「新建精修」。上传一份衍射谱和至少一份初始物相 CIF，选择计算内核与精修方式。各文件名需唯一。底部提示会指出还缺哪些输入。精修成功后自动切换到「项目与结果」，也可在此手动选择历史项目。

自动精修可额外上传候选物相 CIF，留空时仅优化参数。手动精修允许独立选择晶胞、零点、峰形、一般位置氧坐标、[001] 取向和仪器选项。各相标度与背景始终参与精修。

开始精修后，工作台自动显示当前内核的精修图、Rwp 变化和本轮方案。手动精修和自动精修的基准计算会在 GSAS-II 各阶段或 FullProf 初始标度计算完成时预览谱图。自动精修以基准为第 0 轮。每轮在试算前显示 AI 的判断、动作和理由，试算后更新判定。实线表示保留的 Rwp，空心圆表示试算值。回退时主图继续显示保留方案。失败轮次不绘制试算点。双内核按顺序独立显示，完成后可在「Agent 记录」复查每轮决策。

```sh
xrdpilot refine examples/demo.xy --cif examples/demo.cif --profile width --freeze-zero
xrdpilot agent examples/demo.xy --cif examples/demo.cif --provider local --budget 5
xrdpilot agent scan.xy --cif host.cif --candidates phase1.cif phase2.cif --engine gsas2 --provider codex --rounds 6 --max-candidates 2
```

### 多轮反馈

工作台默认选中个人 Codex CLI，需登录后才能使用。CLI 的 --provider 默认为 local，仅执行固定规则，沿用 1–7 个参数方案的预算。手动模式和固定规则模式均不使用语言模型。指定 --provider codex 或 api 可启用多轮反馈。

每轮只选择一项新的试算。程序从保留方案继承设置，使用相同原始谱与 CIF 重新生成精修工程。各轮从相同的结构初值起算，不直接续用上轮拟合数值。内核完成后，程序复算全谱指标，核对物理约束并记录采纳或回退。下一轮依据保留方案的残差、上次试算的参数变化和结果继续决策。内核试算失败时保留先前通过检查的结果。云端调用失败或输出不合法时停止，并将已完成的试算和记录保存在 trials/ 下。

--rounds 与 --budget 等价。云端每个内核最多试算 1–20 轮，不含基准。候选相试算占用轮数，并受 --max-candidates 限制。--patience 指定连续多少轮未改善后停止，默认为 4 轮。若轮数与停滞上限都不少于 3 轮，且尚未改善基准，程序会在预算内为尚未比较的 U/V/W、U/W 和双洛伦兹参数组合预留轮次。完成必要的峰形比较或已取得改善后，模型可在第二轮结束后建议提前停止。模型解释仅供核查。

用 --seed 指向旧工程的内核目录或包含两个内核子目录的工程。单内核工作台可直接选择基准工程。按原顺序提供同名原谱与全部原有结构文件，包括已加入的相。程序检查文件哈希、内核、波长和仪器假设，复用峰形和背景等设置。若复算基准 Rwp 偏差超过 0.001 个百分点则停止。基准须为单线、标准几何。已固定末相的工程可以试加一个新相，原冻结结构仍按原有设置处理。unlock 将已有末相纳入主模型参数组。

```sh
xrdpilot refine examples/demo.xy --cif examples/demo.cif --engine fullprof --out runs/reference
xrdpilot agent examples/demo.xy --cif examples/demo.cif --engine fullprof --provider codex --seed runs/reference/fullprof --rounds 7 --patience 5 --out runs/feedback
```

### Codex CLI

安装[独立 Codex CLI](https://developers.openai.com/codex/cli/)，并确保启动工作台的终端可运行 `codex --version`。本版用 CLI 0.174.0 检查了命令兼容性。工作台的「登录 Codex」会调用本机 CLI。也可以执行下方命令登录。浏览器未自动打开时使用 `xrdpilot login --device-auth`，登录后在工作台刷新状态。

XRDpilot 为当前操作系统用户使用专属的 `~/.xrdpilot/codex/` 登录目录。首次使用需单独登录，即使此前已在其他应用中登录。CLI 自行管理凭据。XRDpilot 不读取令牌，不沿用启动环境中的 Codex 目录、API 密钥或服务地址。退出只影响该专属目录。多个系统用户各自部署时应分开保存本地项目。

选择个人 Codex CLI 后，模型推理仍由用户账号对应的在线服务完成，按该账号的权限与额度使用。精修内核在本机执行。未登录、登录失效或请求失败时不会改用其他账号、API 或本地模型。可通过 --model 指定账号有权使用的模型，留空使用 CLI 默认模型。

```sh
xrdpilot login
xrdpilot login --status
xrdpilot agent examples/demo.xy --cif examples/demo.cif --engine fullprof --provider codex --instruction "优先比较峰形" --budget 2
xrdpilot logout
```

### 兼容 API

服务需支持 Chat Completions 和 JSON 对象响应。填写包含版本路径的服务地址与模型名。CLI 从环境变量 XRDPILOT_API_KEY 读取密钥，工作台使用单独的密码框。多轮模式要求远程 HTTPS 服务及密钥，不接受回环地址和私有 IP 地址。不要将密钥放进配置、模型偏好或命令参数。pilot.example.toml 中的 api 节可设置面板初始值。

```sh
xrdpilot agent examples/demo.xy --cif examples/demo.cif --engine fullprof --provider api --api-base https://example.org/v1 --model your-model
```

每轮发送匿名任务编号、内核和当前方案、分段残差能量占比、各类残差峰计数、峰顶及峰翼偏差、相对晶胞变化、参数变化方向、相对改善、试算判定、候选编号及匹配数、可选动作、剩余预算和用户填写的精修偏好。自动摘要不附带原谱、峰位、CIF、文件名、路径或绝对 Rwp。精修偏好将原文发送，请勿在其中填写敏感内容。

## 峰形诊断

程序在本机分析观测谱与计算谱之差。仅对加权差谱副本作高斯平滑，用于定位极值和估计半突出度宽度。主峰两侧异号提示峰位偏移，峰顶与两翼异号提示峰宽失配。程序区分主峰邻域、宽残差和独立正峰，按角度分为三段。云端根据分段信息和候选匹配数给出诊断与试算动作。精确角度、宽度和反射对应关系可在本机审阅。仅在给定 CIF 候选集内提出缺相假设。宽残差本身不能判定非晶相。

linear_medium、linear_fine 在两个原生内核中联合拟合等间距背景节点，目标间距分别为 2.5°、1.6°。节点间距至少为 1.5°，节点不超过 48 个，每个节点计入模型复杂度。背景形状和展宽参数可能相关，尤其需核查弱宽峰及含量。手动命令可使用 --linear 和 --coeffs。--axial 只对位点对称性允许 z 单独变化的非混占重元素位点放开 z 坐标。

## 等次数对照

使用同一原谱、候选、结构次序、波长、内核和基准工程。云端启用 --exact 或勾选用满试算轮数，固定搜索使用 --provider fixed。每次调用实际内核试算一个方案，失败和回退也计数。基准复算单列。两组执行相同的候选筛选和采纳检查。固定搜索按 feedback.py 中的 FIXED_ORDER 优先尝试尚未测试过的动作，跳过不可用项，候选相按本机评分排序。该顺序影响有限预算下的比较结果。旧版 --provider local 仅用于兼容旧流程。

```sh
xrdpilot agent examples/demo.xy --cif examples/demo.cif --engine fullprof --provider codex --rounds 6 --exact --out runs/cloud
xrdpilot agent examples/demo.xy --cif examples/demo.cif --engine fullprof --provider fixed --rounds 6 --out runs/fixed
xrdpilot compare runs/cloud runs/fixed
```

compare 检查样品与内核配对、输入、基准设置、初始候选匹配、轮数和逐轮记录，结果写入云端工程目录的 benchmark.csv 与 benchmark.pdf。差值为固定搜索减去云端结果，单位为百分点。试算次数相同不代表运行时间或算力相同。

对于仅拟合末相标度的 FullProf 基准，可附加 --split-tail 进行独立分项对照。此模式需 --engine fullprof 和 --seed，最多 15 轮。以原有结构为起点，仅改变末相的晶胞、[001] 取向与峰宽组合，其他相沿用既有设置。每个动作完整指定末相的自由参数集合。固定顺序按固定峰宽、W、U/W、X 依次比较各晶胞和取向组合。补充试算使用独立目录和预算。

## 自动筛选

1. 在相同角度网格和计数权重下比较背景、峰形、一般位置氧坐标、非立方相取向和候选物相。新增的五种峰形方案包含高斯 U/V/W、U/W、两项洛伦兹展宽、尺寸展宽与 W，以及 U/V/W 联合角度展宽。各方案只改变参与优化的参数集合。
2. 接受条件包括内核收敛、Rwp 降低和 ΔBIC < −6。近似 ΔBIC = 2n ln(Rwp新 / Rwp旧) + Δk ln n，n 为观测点数，k 为自由参数数。该值用于同一数据的模型比较。检查负背景、峰宽、晶胞偏移、零点及氧位移。V 可为负，同时放开 U、V、W 时在整个测量区间检查 U tan²θ + V tanθ + W 的最小值必须为正。阈值是试算约束，不构成统计显著性证明。
3. 用 Gemmi 计算候选反射及近似相对强度，按正残差匹配排序。云端和等次数固定搜索要求至少两条独立正峰匹配，其中一条属于候选前三强反射。基于当前保留的参数模型试加一个候选相，固定新增相结构，仅拟合其标度。GSAS-II 使用共享峰形。接受还要求模型比例至少 0.3%、Rwp 降低至少 0.10 个百分点，且至少两条分离反射附近的残差改善，其中一条属于预测前三强峰。每次最多加入一个候选相。强重叠、择优取向或晶胞偏移可能导致漏筛。
4. 固定规则模式可用 --instrument-tests 单列仪器假设敏感性分析，不参与主模型选择。对于 Cu Kα 可试算 λ₂ = 1.54442 Å、I₂/I₁ = 0.5。经验角度响应分别采用 GSAS-II Bragg–Brentano 表面粗糙度项 A = 0.035、B = 0.37 和 FullProf Sent0 = 45°。这些经验模型不等价，不能替代标准样品标定。手动选项 --doublet 和 --angular 会直接采用相应假设。

## 模型和输入限制

- 仅支持单段、等步长、非负计数的常波长粉末谱。支持已验证头布局的 RAW1.01、FI/DA、文本 XY、RAS、XRDML。忽略文本额外列，包括 XYE 第三列，不使用外部标准差。保存原始强度，统一采用 σ = sqrt(max(y,1))。不裁剪、不平滑、不预扣背景。波长由用户确认。
- CIF 取第一个带晶胞和原子坐标的结构块，使用 Gemmi 识别空间群，支持立方、四方、正交、六方、三斜和 b 轴单斜。两套接口共用中性原子、固定占位率和各向同性 B。缺省或非正 B 使用 1 Å²，一般位置氧坐标可选精修，不精修各向异性热参数。支持形如 0.70Zr + 0.30Ta 的混合占位。请检查 job.json 及标准化 phase*.cif 的空间群、原点、重数和化学组成。
- 基准模型采用单线、经验峰宽初值、Chebyshev 背景。GSAS-II 分标度与背景、晶胞与零点、峰宽 Y 三步。FullProf 先拟合标度与背景，再联合优化晶胞、零点及各相峰宽 X。内核的峰形与结构因子实现有差异，未校准真实仪器响应。图底竖线为各相晶胞的允许反射位置，按输入顺序排列，不表示已鉴定。含量仅是模型中晶相的相对比例。
- 从原始观测值与各内核计算谱复算 Rp = 100 Σ|y−c|/Σy，Rwp = 100 sqrt[Σw(y−c)²/Σwy²]。核对点数、角度、观测值及内核未扣背景的全谱 Rwp。FullProf PRF 有舍入，差谱用原始观测值减 Ycal 重建。结果页提示 Rwp > 15% 等情况，该阈值只用于排查。收敛不能证明模型正确。

## 文件

Agent 在 `trials/<engine>/` 下保留各轮控制文件、日志和 audit.json。每行 accepted 表示相对于其比较基准通过检查，最终选择以 selected 为准。optimization.csv 列出优化过程与仪器对照。多轮模式额外生成 residual_peaks.csv、rounds.csv 和 feedback.pdf，分别记录各轮差谱峰、动作及判定、基准与首轮及最终 Rwp。完整差谱窗口和参数增量保留在本机的 audit.json。

每个内核保留 job.json、scan.xye、结构、运行日志、result.json、profile.csv、plot.pdf/png/svg、GPX 或 PCR/DAT/PRF。FullProf 原始联合精修控制文件为 start.pcr，精修后为 fit.pcr。工程含私有结构与路径，按本地研究数据管理。summary.csv 按晶相输出。xrdpilot summarize runs/demo 可从结果目录重画对比图。修改源码后请重装，或开发时使用 pip install -e .。

源码采用 BSD-3-Clause。FI/DA 和 RAS 读取器改编自本项目的前身 XRD-peaking。发布包仅包含程序与合成例子。研究使用时请引用实际精修内核和结构来源。

## 构建发布包

在源码根目录用安装了 pip、setuptools 和 wheel 的 Python 环境执行 `python tools/release.py`。脚本按文件清单在临时目录构建 wheel、用户部署包、源码包与 SHA-256 校验清单。仅发布 dist 中对应版本的产物，避免直接压缩个人工作目录。
