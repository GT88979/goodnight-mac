# Goodnight, Mac 🌙

**合上 Mac，今晚让 Windows 上的 Codex 值班。**

[English](README.en.md) · [安装与卸载](docs/setup.md) · [恢复机制与限制](docs/recovery.md) · [安全说明](SECURITY.md)

> “把测试跑完，失败的用例按原因分好类。我先睡了。”

从 Mac 用 `winjob` 把这句话交给 Windows 台式机上的 Codex。看到 `submitted` 就可以合盖。明早打开 Mac，按任务编号查看结果。

想边聊边改？直接用 Mac 上的 Codex 通过 SSH 打开 Windows 项目。文件和命令都在台式机上，模型请求仍会发送给你配置的服务提供方。任务运行期间，台式机需要保持开机、联网且不休眠。

**当前阶段为实验性预览。** 个人部署已做过服务中断和任务恢复演练。此仓库的通用版本验证了安装预览和离线逻辑，还需要在干净的 Windows 环境中完成安装、整机重启与登录前实测。

## 两种用法

| 你想做什么 | 入口 | 任务在哪里运行 |
| --- | --- | --- |
| 从 Mac 在 Codex 中打开 Windows 项目，边聊边改 | `codex-workstation` | Windows 上的 Codex app-server |
| 提交耗时任务，断开后按编号取结果 | `winjob` | Windows 计划任务中的 Codex CLI |

```mermaid
flowchart LR
    subgraph Client["Mac"]
        UI["Codex"]
        CLI["winjob"]
    end
    subgraph Host["Windows 工作站"]
        Server["Codex app-server"]
        Jobs["任务计划程序"]
        Run["codex exec / resume"]
        Files["项目目录"]
    end
    UI -->|SSH| Server
    CLI -->|SSH| Jobs
    Jobs --> Run
    Server --> Files
    Run --> Files
```

局域网或已有的私有网络均可。无需公开 app-server 端口，也无需让 Windows 自动登录桌面。

## 第一次运行

先按[安装指南](docs/setup.md)配置 Windows、SSH 密钥和项目目录。以下命令从仓库根目录执行。示例只在新建的演示项目里写一个文件。

```sh
./client/winjob run --project demo '新建 hello.txt，写入 Hello，然后读回并核对内容。'
./client/winjob list
```

看到 `submitted` 后即可断开。重新连接后，用提交时返回的任务编号替换下方示例。

```sh
JOB=20260101-120000-abcdef
./client/winjob status "$JOB"
./client/winjob log "$JOB"
./client/winjob result "$JOB"
```

已有项目可以用 `--folder` 指定。管理员需先将对应项目目录加入 Windows 本地配置。

```sh
./client/winjob run --folder 'E:/Projects/demo' '检查项目结构，列出缺少测试的模块，先不要改文件。'
```

如果想提前结束，使用 `./client/winjob stop "$JOB"`。已生成的文件会保留。

## 重启时会发生什么

- **Windows 服务**在开机后启动。Windows 能否在登录前联网，取决于网络、磁盘解锁、代理和本机策略。
- **后台任务**保存对应的 Codex 会话编号。意外重启后，符合条件的任务会尝试接续。已经停止、完成或明确报错的任务不会自动重跑。
- **原生对话恢复**默认关闭。开启后，监控器仅在设定范围内记录正在进行的主对话，重启后会重新检查状态和授权范围。

运行到一半的计算程序需要自己保存检查点。未写入磁盘的内存状态无法恢复。涉及外部提交、费用或不可逆操作时，请保留人工确认。详见[恢复规则](docs/recovery.md)。

## 仓库导航

| 文件 | 用途 |
| --- | --- |
| [client/winjob](client/winjob) | Mac 命令行入口，只依赖 Python 标准库和 OpenSSH |
| [windows/Install.ps1](windows/Install.ps1) | Windows 安装预览和显式安装 |
| [windows/settings.example.json](windows/settings.example.json) | 路径、项目范围和可选功能 |
| [examples/ssh_config.example](examples/ssh_config.example) | 两个连接入口的 SSH 示例 |
| [tests](tests) | 使用模拟记录的离线测试与发布前检查 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 开发、测试和发布前清单 |

本项目与 OpenAI 无隶属关系。发布前仍需由项目所有者选定许可证。
