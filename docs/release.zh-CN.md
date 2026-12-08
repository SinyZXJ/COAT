# COAT 发布操作

发布 `v1.0.0rc1` 时，标签须指向已经审阅的提交，并与该提交的 `pyproject.toml` 版本一致。GitHub 用标签对应的源码重跑完整 CI，随后将通过验证的同一批产物上传为预发布版。[发布流程](../.github/workflows/release.yml)

| Release 附件 | 用途 |
| --- | --- |
| `COAT-Windows-first-use.zip` | Windows 用户完整解压后运行 `coat.exe`。内含入门说明、字幕样本、LICENSE、NOTICE、字体与第三方许可证。 |
| `coat_collab-1.0.0rc1-py3-none-any.whl` | 在 Python 3.11 或更高版本中用 pip 安装。 |
| `coat_collab-1.0.0rc1.tar.gz` | 用于构建 Python 包的源码发行包。 |
| `SHA256SUMS` | 前三个附件的 SHA-256，由发布任务根据实际上传的文件生成。 |

GitHub 还会生成该标签的仓库源码 ZIP 和 tar.gz。Claude 的视频素材、机器人案例素材和主题设计包留作制作资料。用户打开新版界面只需下载 Windows ZIP。

## 本地查看 Raincoat 界面

以下 PowerShell 命令在一个新的临时目录启动本地候选包。独立的数据目录和自动选取的端口可以避免打开旧实例，也保留你已有的项目记录。

```powershell
Set-Location D:\COAT
$preview = Join-Path $env:TEMP ("COAT-preview-" + [guid]::NewGuid())
Expand-Archive -LiteralPath .\dist\COAT-Windows-first-use.zip -DestinationPath $preview
& "$preview\coat.exe" start "$preview\example" --data-dir "$preview\state" --port 0 --guest-port 0
```

打开后应看到 **New invitation**、八张工作流卡片，以及带黄色下划线的深蓝色标题。在终端按 Ctrl+C 可结束预览。

## 确认发布后执行

先在仓库根目录提交并推送这次修改。下面只暂存本次发布涉及的文件。

```powershell
Set-Location D:\COAT
git add -- .github/workflows/ci.yml .github/workflows/release.yml README.md README.zh-CN.md CONTRIBUTING.md NOTICE FONT-LICENSES.txt pyproject.toml docs/roadmap.md docs/verification.md docs/release.zh-CN.md scenarios/Dockerfile scenarios/first_use.py scripts/installed_check.py scripts/package_probe.py scripts/release_assets.py scripts/windows_trial.py
git diff --cached --check
git diff --cached --stat
git commit -m "Fix CI and release the verified Raincoat interface"
$releaseCommit = git rev-parse HEAD
git push origin main
```

在 [Verify COAT](https://github.com/SinyZXJ/COAT/actions/workflows/ci.yml) 确认对应 `$releaseCommit` 的运行全部通过。然后在同一 PowerShell 窗口给该提交打标签。

```powershell
git tag -a v1.0.0rc1 $releaseCommit -m "COAT 1.0.0rc1"
git push origin refs/tags/v1.0.0rc1
```

在 [Release 工作流](https://github.com/SinyZXJ/COAT/actions/workflows/release.yml) 确认发布完成，再从 [v1.0.0rc1 发布页](https://github.com/SinyZXJ/COAT/releases/tag/v1.0.0rc1) 下载。用 `Get-FileHash -Algorithm SHA256 .\COAT-Windows-first-use.zip` 和同一发布页的 `SHA256SUMS` 核对下载内容。
