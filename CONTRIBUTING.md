# 开发与发布前检查

## 离线测试

在仓库根目录执行。测试使用临时目录、模拟子进程和合成会话，不需要 SSH 账户或模型密钥。

```sh
python3 -B -m unittest discover -s tests -v
bash -n windows/login.sh
git diff --cached --check
python3 -B tests/check_public.py
```

Windows PowerShell 5.1 额外执行 `.\tests\Check-Windows.ps1`。这项检查解析脚本并验证设置、路径和权限规则，不注册计划任务。GitHub Actions 工作流在 macOS 和 Windows 上运行离线测试。

`tests/check_public.py` 检查 Git 索引中的文件类型、路径和常见隐私特征。它不扫描未暂存的修改、历史提交或外部文件，不能代替人工审查。新增公开文件类型时请一起核对允许列表。

## 真实环境验收

在隔离的 Windows 测试机上执行，避免影响正在使用的工作站。

- [ ] 从干净目录按安装指南走一遍，验证普通 SSH 和 Codex SSH 两个入口。
- [ ] 先在空目录测试提交、断开、重新连接、查询和手动停止。
- [ ] 保存第一阶段结果后打断测试任务，核对续接使用同一会话编号并保留已完成文件。
- [ ] 在可现场恢复网络时重启 Windows，停在登录界面，从 Mac 连接并验证模型与文件操作。
- [ ] 验证已完成、主动取消、等待审批和范围外的任务都不会自动接续。
- [ ] 验证停用、移除计划任务和独立密钥后，原 SSH 入口与项目数据仍正常。

## 首次公开前

- [ ] 项目所有者确定许可证、署名、仓库名和问题反馈渠道。
- [ ] 复核 Git 索引、待推送的全部历史和压缩包文件清单。只发布这个仓库。
- [ ] 记录实际验收过的 Windows、Codex、Python、Git for Windows 版本及限制。
- [ ] 检查工作流依赖和默认令牌权限，在 GitHub 开启私密安全报告。

制作本地源码包时可以使用 `git archive` 从已审查的提交或索引树导出。不要直接压缩整个工作目录。
