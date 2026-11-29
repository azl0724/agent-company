# 源码发布

## 当前发布范围

`Source release` 工作流发布可追溯的源码包、manifest 和校验摘要。它不启动外部模型服务，不自动合并 PR，不自动创建 tag。

由已有授权的独立集成角色先确认版本提交和验收，再建立版本 tag。**建 tag 不会自动发布**，需从默认分支显式启动发布工作流。

## 启动条件

- tag 已存在，例如 `v0.1.0`；
- tag 指向的提交属于当前默认分支历史；
- tag 版本与该提交中的 `pyproject.toml` 版本一致；
- 已完成该版本需要的 CI、独立审查和任务验收。

在已登录且具有仓库操作权限的 GitHub CLI 环境中运行：

```bash
gh workflow run release.yml \
  --repo azl0724/agent-company \
  --ref main \
  -f tag=v0.1.0
```

将 `v0.1.0` 替换为已验收且真实存在的 tag。如果部署时改变默认分支名，应将 `--ref` 改为实际默认分支。工作流拒绝从其他分支启动。

## 验证与发布分离

| Job | 权限与工作 |
|---|---|
| `prepare` | 只读权限；仅用默认分支的可信脚本解析 tag，固定 tag 对象与提交 SHA，确认默认分支祖先关系和版本，打包并上传冻结的发布资产，输出 artifact ID |
| `test` | 只读权限；在独立 runner 中检出 `prepare` 固定的提交 SHA，运行配置验证与测试 |
| `publish` | 写权限；等待 `prepare` 和 `test` 都成功，按 `prepare` 输出的不可变 artifact ID 下载三项白名单产物；不检出、解包或执行 tag 中的代码；核对 manifest 与 SHA256SUMS，重新检查远端 tag 对象、最终提交和默认分支祖先关系，再创建 Release |

测试与打包分别运行，使 tag 中的测试无法改写可信打包脚本或已冻结的发布资产；测试也不获得发布写权限。发布前再次核对 tag，避免验证与发布之间引用改变。

## 三项发布资产

以 `v0.1.0` 为例：

| 文件 | 用途 |
|---|---|
| `agent-company-v0.1.0.tar.gz` | 对应准确提交的源码包 |
| `release-manifest.json` | 版本、提交与产物来源信息 |
| `SHA256SUMS` | 发布资产的 SHA-256 校验摘要 |

工作流只发布白名单中的三项文件。生成了资产或 workflow 已启动，都不等于 GitHub Release 已成功创建；以最终运行结论和真实 Release 页面为准。

## 发布后的记录

将 Release URL、tag、提交、检查结果和已知限制回填到发布任务。源码包可用证明这次源码交付完成，外部 Muse / dots / 模型连接仍按各自接入证据报告。

若验证失败，保留失败原因并修复后重新执行相应流程，不移动已经发布的版本 tag 来覆盖历史。再次发布应使用明确的新版本。

准确实现见 [release.yml](../.github/workflows/release.yml) 中的 `prepare` / `test` / `publish` 步骤及 [产物打包脚本](../scripts/package_release.py)。
