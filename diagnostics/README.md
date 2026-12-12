# diagnostics — 非日常工具

日常只需要项目根目录的两个文件：

```text
Start Codex Clock.cmd
Stop Codex Clock.cmd
```

本文件夹里的工具是**一次性设置或出问题时才用**，平时不用打开。

| 文件 | 什么时候用 |
| --- | --- |
| `Diagnose Codex Clock.cmd` | 打不开、同步失败、换网络/换电脑后检查 |
| `Backup Codex Clock.cmd` | 换电脑、更新版本前 |
| `Restore Codex Clock.cmd` | 换电脑/恢复数据，弹窗选择备份 zip |
| `Install Windows Shortcuts.cmd` | 重建桌面 + Windows 开始菜单/搜索入口 |
| `Install Windows Certificate.cmd` | 电脑浏览器提示证书不受信任时 |
| `Export Phone Certificate.cmd` | 新手机/重装手机证书 |
| `Allow Phone Firewall.cmd` | 手机打不开；右键以管理员身份运行，输入手机 IP |
| `Unblock Codex Clock.cmd` | 从下载 ZIP 解压后出现“安全警告”时，清除 Internet 标记 |

说明：

- 这些 `.cmd` 都使用相对路径，整个项目文件夹移动后仍可使用。
- `Backup` / `Restore` 涉及 `.env` Token 和 SQLite，属于敏感操作。
- `Allow Phone Firewall.cmd` 需要管理员权限，只放行输入的那一个手机 IP。
- Windows 快捷方式图标会复制到 `%LOCALAPPDATA%\CodexClock\codex-clock.ico`；
  项目路径含中文时不要手动改回项目里的 `.ico`。
- 不要把 `.env`、`data`、`backups` 或 `.runtime` 复制进公开交付包。

返回日常使用：[START-HERE.md](../START-HERE.md)


