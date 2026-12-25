# XRDpilot 个人版

## 安装与启动

解压到个人可写目录，在该目录打开终端。使用 Python 3.11 或更高版本。以下命令会在当前目录创建独立环境、安装附带的 wheel 和所需依赖，并生成配置模板。首次安装依赖需要联网。

```sh
python3 install.py
```

编辑 `pilot.local.toml`，至少填写一套已安装的精修内核的绝对路径。GSAS-II 需要能导入 GSASII 的 Python 路径和模块目录。FullProf 需要 fp2k 可执行文件路径。软件不包含上述内核。导出中文图请安装思源黑体 Source Han Sans CN。内核适配测试以 macOS 为主，具体版本和限制见[使用手册](docs/guide.md)。

macOS 和 Linux 可在解压目录执行下列命令。macOS 也可双击 `XRDpilot.command`。

```sh
source .venv/bin/activate
xrdpilot ui
```

在 Windows 上用 `py -3 install.py` 安装，随后使用 `.venv\Scripts\xrdpilot.exe ui` 启动。工作台默认地址为 `http://127.0.0.1:8501`。

## 用自己的账号登录

1. 在个人电脑上安装[官方 Codex CLI](https://developers.openai.com/codex/cli/)。确保启动工作台的终端可以运行 `codex --version`。
2. 选择「自动精修」和「个人 Codex CLI」，点击「登录 Codex」，在本机浏览器中使用自己的 ChatGPT 账号完成授权。请勿把密码、令牌或验证码填入精修偏好。
3. 登录后确认是否同意发送精修摘要。上传衍射谱与初始物相 CIF，选择内核并开始精修。可以使用 `examples/demo.xy` 与 `examples/demo.cif` 验证部署。

如果需要从终端登录，请在另一个终端中激活同一个虚拟环境，运行以下命令后在工作台点击「刷新状态」。

```sh
xrdpilot login
xrdpilot login --status
```

浏览器无法自动打开时，可尝试 `xrdpilot login --device-auth`。更换账号前点击「退出登录」或运行 `xrdpilot logout`。未安装 CLI 时可选择「手动精修」或「固定搜索」。

每位用户使用自己的系统账号。XRDpilot 的专属登录由本机 CLI 保存在 `~/.xrdpilot/codex/` 中，与普通 Codex CLI 和桌面应用分开。同一系统账号下的工作台共用该登录。此版本适用于单人本机部署。

精修内核读取本地原谱和结构文件。选择个人 Codex 后，在线模型使用该账号的额度进行决策。模型收到匿名统计摘要和你填写的精修偏好。原谱、绝对峰位、文件名、CIF 和绝对 Rwp 不列入自动摘要。详细字段见[使用手册](docs/guide.md#兼容-api)。
