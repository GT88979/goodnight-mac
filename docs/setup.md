# 安装与卸载

[项目首页](../README.md) · [安全边界](../SECURITY.md) · [恢复规则](recovery.md)

先用空目录和测试任务验收。请勿在已有的工作站部署上直接叠加第二套启动任务，两套程序可能使用同一个 Codex 控制套接字。

## 1. 环境

| 设备 | 需要准备 |
| --- | --- |
| Windows | Windows PowerShell 5.1、OpenSSH Server、任务计划程序、Git for Windows、curl.exe、Python 3.10 以上 |
| Windows 上的 Codex | 已登录的 Windows 版 Codex，可运行 `exec`、`exec resume`、`app-server proxy` 和 `app-server daemon version` |
| Mac | OpenSSH 客户端、Python 3.9 以上。使用原生项目时还需要支持 SSH 连接的 Codex 桌面端 |
| 网络 | 能访问 Windows SSH 的局域网或私有网络。工作站还要能访问模型服务 |

建议使用专用的 Windows 本地账户。安装和按需创建开机触发器都需要相应的管理权限。普通启动任务使用该账户的有限权限令牌。请在目标账户下提升权限执行安装，切换为另一个管理员会绑定到另一个账户。

确认 `sshd` 在登录前可用。可在 Windows 上检查 `Get-Service sshd, Schedule | Select-Object Name, Status, StartType`。若使用 Tailscale，可按[官方无人值守说明](https://tailscale.com/kb/1088/run-unattended)在 Windows 启用 `tailscale set --unattended=true`。使用有线网络或所有用户可自动连接的 Wi-Fi。安装器不更改这些设置。

## 2. 创建本地配置

在仓库根目录打开 Windows PowerShell。

```powershell
Copy-Item .\windows\settings.example.json .\windows\settings.json
notepad.exe .\windows\settings.json
```

文件应保存为 UTF-8。`settings.json` 只用于本机，不进入版本库。示例路径可用正斜杠。

| 字段 | 如何设置 |
| --- | --- |
| `python` | 实际的 python.exe 文件路径。可用 `python -c "import sys; print(sys.executable)"` 查看。请使用可信、已安装的解释器 |
| `gitBash` | Git for Windows 自带的 bash.exe |
| `codex` | 留空时从 OpenAI.Codex 应用包定位。也可指定可信的 codex.exe 绝对路径 |
| `workRoot` | `--project` 新建项目的根目录，安装时可创建。推荐为任务单独准备空目录 |
| `projectRoots` | 允许 `--folder` 和原生自动恢复使用的已有目录列表，例如 `["E:/Projects/demo"]`。每个根目录及其所有下级目录都在范围内。`workRoot` 始终在该范围内 |
| `proxy` | 空值继承进程网络环境。需要时填写一个登录前可用的 HTTP 或 HTTPS 代理地址，不接受含凭据的 URL。脚本不启动代理或改系统设置 |
| `nativeResume` | 默认 `false`。开启后会在下次开机监控原生对话并可能发起消耗模型额度的续接请求 |

项目目录应是本地磁盘上的真实目录。盘符根目录、UNC 路径、目录联接和符号链接不在支持范围内。允许列表适用于本工具的任务和自动恢复，不能限制 SSH 账户本身的访问权限。

只在开启 `nativeResume` 时额外安装依赖。使用配置里指定的解释器，确保其隔离模式可以加载依赖。

```powershell
$config = Get-Content .\windows\settings.json -Raw -Encoding UTF8 | ConvertFrom-Json
$python = [Environment]::ExpandEnvironmentVariables($config.python)
& $python -m pip install -r .\windows\requirements.txt
& $python -I -c "from websocket import WebSocket"
```

## 3. 预览并安装

```powershell
.\windows\Install.ps1
```

检查账户、目录和计划任务。脚本只预览，且会拒绝覆盖已有安装。确认后在同一账户的管理员窗口执行。

```powershell
.\windows\Install.ps1 -Apply
Get-ScheduledTask -TaskName 'WinSSH-*' | Select-Object TaskName, State
```

程序和绑定当前账户 SID 的配置位于 `%ProgramData%\CodexWinSSH`。任务记录与启动日志位于 `%LOCALAPPDATA%\CodexWinSSH`。安装器不会保存 Windows 密码、修改防火墙、写入公钥或重启电脑。若本机策略阻止脚本，请按组织的脚本签名与执行策略处理。

| 任务 | 启动条件 |
| --- | --- |
| `WinSSH-Interactive` | 账户已登录时按需启动 |
| `WinSSH-Boot` | 开机延迟约 15 秒，或通过 SSH 按需启动 |
| `WinSSH-Watch` | 仅在启用原生对话恢复时注册，开机延迟约 45 秒 |
| `WinSSH-Job-…` | 每次提交后台任务时创建。查询已结束任务时会清理闲置的计划任务条目 |

<a id="ssh-keys"></a>
## 4. 为 SSH 准备两个入口

用两把独立密钥。`winjob-host` 走正常 SSH 命令通道，`codex-workstation` 通过 Git Bash 适配 Codex 的远程启动命令。若已使用正常 SSH，可以让 `winjob --host 已有别名 list` 复用该连接。

在 Mac 上创建专用密钥时选用未占用的文件名。将带口令的私钥加载到 SSH agent，避免在任务命令中写入密码。

```sh
ssh-keygen -t ed25519 -f ~/.ssh/example_jobs
ssh-keygen -t ed25519 -f ~/.ssh/example_codex
```

仅将两个 `.pub` 文件的公钥内容添加到 Windows。按[微软的 Windows OpenSSH 密钥管理指南](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement)确认文件位置和权限。管理员组默认可能共用 `administrators_authorized_keys`。限制来源地址并保护两把密钥。不要覆盖原有授权条目。

每个示例各占一行。把 `192.0.2.10` 改成 Windows 实际看到的 Mac 来源地址，把 `PUBLIC_KEY_…` 替换为对应公钥的 Base64 字段。第二行假设默认 Windows 和 ProgramData 路径，必要时修改。保留一个已验证的管理入口以便回退。

```text
from="192.0.2.10",no-agent-forwarding,no-X11-forwarding,no-port-forwarding ssh-ed25519 PUBLIC_KEY_JOBS winjob-host
from="192.0.2.10",no-agent-forwarding,no-X11-forwarding,no-port-forwarding,no-pty,command="C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoLogo -NoProfile -NonInteractive -File C:/ProgramData/CodexWinSSH/Enter-Codex.ps1" ssh-ed25519 PUBLIC_KEY_CODEX codex-workstation
```

把[SSH 配置示例](../examples/ssh_config.example)中的主机、账户和密钥路径改成本机值，再合并到 Mac 的 `~/.ssh/config`。把具体主机段放在会影响它的通配规则之前。首次连接前从可信渠道核对主机指纹，确认指纹一致后，用下面的首次连接命令建立主机记录。后续连接仍使用严格检查。

```sh
ssh -o StrictHostKeyChecking=ask winjob-host whoami
```

## 5. 验收

从 Mac 仓库根目录执行。

```sh
ssh winjob-host whoami
ssh -T codex-workstation "codex app-server daemon version"
./client/winjob list
./client/winjob run --project demo '新建 hello.txt，写入 Hello，然后读回并核对内容。'
```

看到 `submitted` 后断开再重连，通过 `./client/winjob result 任务编号` 查看回复并检查实际文件。想直接调用 `winjob`，可将仓库的 `client` 目录加入 PATH，已有同名命令时优先使用相对路径。

在 Mac 的 Codex 设置里启用 SSH 主机 `codex-workstation`。添加远程项目时选该主机并填写实际目录，例如 `E:/Projects/demo`。已有项目的源目录如果不可编辑，可以新建另一个项目入口。

启用监控时，可先从 Windows 启动 `Start-ScheduledTask WinSSH-Watch`。之后查看 `%LOCALAPPDATA%\CodexWinSSH\recovery.log`。请在工作已保存、可以现场登录恢复网络时再做真实重启测试。

## 6. 停用与回退

1. 先停止提交任务。用 `winjob list` 和任务计划程序核对全部在运行的工作，必要时用 `winjob stop 任务编号`。保留需要的检查点和成果。
2. 关闭 Codex 中的对应 SSH 连接。先查看 `Get-ScheduledTask -TaskName 'WinSSH-*'`，逐项核实动作指向本工具的安装目录。只停用并移除本工具创建的条目。结束计划任务后，子进程可能仍在运行。
3. 在 Windows 的授权文件中只移除自己新增的两条公钥。在 Mac 删除对应 SSH 配置段。确认替代管理入口可用。
4. 备份配置后移走安装目录。用户配置目录、项目数据和任务记录分别保留，按需清理。不要删除整个 `.codex` 目录。
5. 更新版本或改变监控开关时，先停用旧任务并备份配置，再重新预览、安装和验收。
