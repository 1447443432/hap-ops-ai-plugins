---
name: ops-image-release
description: OPS（MDIS 运维平台）镜像发布流程。用于预览 OPS 发布、用 Jenkins 的 ops 任务构建指定分支、复用已成功的构建、通过 hap-cli 在研发管理的「大镜像构建」表登记 ops 并核验离线镜像。适用于“构建 jing-dev 的 OPS 镜像”“发布 OPS 大镜像”“补登记 OPS 构建”。不处理 Document-ops、ophc 或微服务发布。
---

# OPS 镜像发布

**每次创建明道云记录前，必须先用 hap-cli 查重、向用户回显本次实际参数，并停下来等待用户明确确认创建。** 完整发布、补登记、恢复和重试都适用。初始发布指令、同意构建、上次确认或离线预览均不能代替本次确认。

先辨别用户授权的范围。仅编写技能、讨论方案、演练或明确要求“不实际操作”时，只做离线预览，不登录、不访问远端、不读取凭据。用户只要求构建时，完成 Jenkins 核验就结束。明确要求 OPS 完整发布时，按下列步骤构建并准备登记。若只要求补登记，使用指定构建编号从构建核验开始，不再触发 Jenkins。仅查进度时只读指定构建或记录。

发布不包括 Git 提交、推送、合并、点击重新构建、部署环境或发送通知。明道云创建记录会触发工作流。不得把已授权的单步操作扩大为完整发布。

## 1. 确定输入

- 代码项目为 `private/MDIS`，Jenkins 任务为 `ops`。使用用户指定的远端分支，例如 `jing-dev`。未指定时列出当前分支供确认，不自动选择 dev 或 master。
- 登记必须有用户指定的 OPS 版本，保留开头的 `v` 和预发布后缀。不要使用表单默认版本、镜像标签、仓库默认版本或示例版本代填。完整发布缺少分支或版本时，一次问清后再触发构建。
- 默认品牌 `mingdao`、镜像 `ops`、CPU `AMD64`、构建离线镜像开、镜像漏扫关。明确要求 ARM64 时单独核对构建能力和产物架构。双架构分别核验、查重、登记，不能把 AMD64 产物直接标为 ARM64。
- 在本技能目录运行预览。脚本用本地 `git check-ref-format --branch` 检查分支语法，不查询远端。实际执行前还需核对远端分支和 Jenkins 候选。可用 `--cpu ARM64` 指定预期架构，它不会额外增加 Jenkins 参数。

仅构建时用 `--build-only`，不传版本和源镜像，不生成明道云登记字段。

```text
python -X utf8 scripts/preview.py --branch jing-dev --build-only
```

完整发布预览必须提供版本。可用 `--image` 指定候选源镜像，未提供时显示 `null`。预览不证明构建成功，也不能作为创建请求直接提交。

```text
python -X utf8 scripts/preview.py --branch jing-dev --version v2.1.0-beta.1
```

## 2. 执行前核对

仅在授权真实操作后执行。确认本次目标、架构、版本及可能触发的工作流。只有登记步骤需要 HAP 身份。完整发布先检查工作表和已有版本，避免重复构建。

- Jenkins 使用 `https://nextci.mingdao.net/`。沿用本机系统凭据库，Windows 目标 `Codex/Jenkins/nextci.mingdao.net`。仅在进程内用 Jenkins 用户 ID 和 API Token 认证。凭据缺失或拒绝时请用户在本机配置，不展示或持久化凭据。
- HAP 固定使用 `hap-cli`（命令 `hap`）。用 `hap auth accounts` 查本机配置，优先核对 `prod`，通过 `hap --profile prod --json auth whoami` 确认身份、组织及目标站点。其他 profile 需替换下文全部 `prod`。身份不明时停止，禁止转用别的账号或工具绕过限制。
- 目标为[研发管理 → 私有部署 → 构建管理 → 大镜像构建](https://meihua.mingdao.com/app/86892856-1fb7-4cee-b4a9-36caa9e8798a/5df835a0f7696a0001da25ee/66c58a5d3e2b14b69e4a9ce4)。应用 ID 为 `86892856-1fb7-4cee-b4a9-36caa9e8798a`，按链接末段定位候选工作表 `66c58a5d3e2b14b69e4a9ce4`。先用元数据核实应用归属和表名。若链接对应页面或视图，按应用工作表清单解析实际表 ID，再核对。无法唯一确认就停止。

```powershell
$app = '86892856-1fb7-4cee-b4a9-36caa9e8798a'
$sheet = '66c58a5d3e2b14b69e4a9ce4'
hap --profile prod --json worksheet info $sheet --app-id $app --with-form
hap --profile prod --json worksheet fields $sheet --app-id $app --raw
hap --profile prod --json worksheet record list $sheet --page-size 100 --page 1
```

按本机 `--help` 核对语法。只使用实际可写的字段 ID 和启用的选项 key。核实当前账号可查询完整范围，逐页读到末页，不依赖筛选后的 ops 视图。解析返回中的 JSON 字符串和选项 key 后精确比较品牌、CPU、镜像、版本。目标已存在时停止自动新建，已知同源镜像则回读并报告。不同来源、多条匹配、查重不完整或查询失败时先对账，不覆盖、不删除。

## 3. 构建与核验

1. 核实目标仓库 remote，并以 `git ls-remote --exit-code origin "refs/heads/<分支>"` 获得目标提交。只构建已推送的代码。本地未推送内容不会进入镜像。检查 Jenkins 任务 API 的规范地址、SCM、`GIT_BRANCH` 候选和构建架构。预期任务路径 `/job/ops/`，以实际 API 为准，禁止改用 `document-ops`。截图只确认了 `GIT_BRANCH`，不自行增加版本或架构参数。
2. 复用已认证的同一 HTTP 会话，从站点根路径 `GET /crumbIssuer/api/json` 取得需要的 crumb 和请求头名。关闭 POST 自动重定向，向已核实的任务地址下的 `buildWithParameters` 发一次表单 POST，只提交经 URL 编码的 `GIT_BRANCH=<分支>`。不输出认证头、Cookie、crumb 或原始日志。
3. 保存响应 `Location`，相对路径按 Jenkins 站点解析。仅访问同源队列及该任务的构建地址。每 5 秒查询队列项的 `api/json`，获得 `executable.number`、`executable.url` 后只跟踪该编号，每 15 秒查询构建 `api/json`。队列取消、排队超过 10 分钟、构建超过 60 分钟或请求结果不明时报告已有编号和状态，停止后续写入。先对账，不重发 POST，不根据 `lastBuild` 推断。
4. 仅接受 `building=false` 且 `result=SUCCESS`。核对任务、参数、实际检出的 MDIS 提交与目标 SHA。补登记或恢复时核对指定构建的分支及当时提交，不能用当前分支最新提交替代。仅从该构建的产物或脱敏解析的最终推送成功日志提取 `hub.mingdao.com/private/ops:<构建标签>`，核实产物架构。禁止打印完整 `consoleText`、用时间拼标签、取基础镜像、使用 `latest` 或猜测架构。无法确认、多个候选无法区分或结果不符时停止登记。
5. 回报构建编号、分支、短 SHA、架构、源镜像。只构建到此结束。后续失败保留编号供恢复，不自动重建。

## 4. 查重并准备参数（只读）

创建前再次查重，并核对同一架构及源镜像是否已有其他版本。若有，先确认是否有意复用。按下表映射实时元数据，任一字段缺失、重名、只读或类型不符时停止。

| 字段 | 写入值 |
| --- | --- |
| 品牌 | mingdao 对应的选项 key |
| CPU | 已核验的 AMD64 或 ARM64 选项 key |
| 镜像 | ops 对应的选项 key |
| 版本 | 用户指定的 OPS 版本 |
| 构建离线镜像 | 开关值 1 |
| 镜像漏扫 | 开关值 0 |
| 源镜像地址 | 本次构建实际推送的完整地址，含标签 |

Jenkins 分支只用于构建，表单「分支」留空。不要填写发布到测试环境、关联微服务、描述、镜像 ID、保留版本及任何状态字段。核对表单默认值和规则，若会额外触发部署等未授权动作则停止。不得使用 `--ignore-rules` 或 `--no-workflow`。

用 `scripts/record.py` 准备和提交。禁止直接运行创建命令绕过校验。每个架构独立准备一份输入。只从刚核对的结果取值，缺少数据时停止。下列 PowerShell 模板在技能目录执行。`$site` 为核实后的站点根地址，`$accountId`、`$orgId` 为当前账号和组织 ID。`$branch`、`$buildNumber`、`$sha` 和 `$image` 来自同一次成功构建。`$version` 为用户指定的版本。

- 准备和提交前都重新执行第 2 步的 `worksheet fields --raw` 查询。将返回的控件数组保存在 `$controls`，保留所有同名控件及完整选项，禁止手填 ID、key 或提前筛掉重名候选。仅向本地脚本传入下方列出的属性，不向用户输出原始元数据。
- 脚本从控件名称解析七个 ID，按品牌 mingdao、已核验 CPU、镜像 ops 精确匹配唯一启用的单选项。选项缺失、歧义、key 重复或使用 `add_` 前缀时停止。先核对本机创建命令支持 `--no-defaults`，不支持时停止，禁止省略该参数重试。
- `$complete` 仅在全范围查重成功后为布尔值 true。`$duplicates` 和 `$reuse` 分别为版本组合匹配的行 ID 数组、其他版本复用同源镜像的行 ID 数组。仅在确定无匹配时传空数组，不能把查询失败当作空数组。

```powershell
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$inputJson = [ordered]@{
  profile = $profileName; site = $site; account = $accountId; org = $orgId
  app = $app; sheet = $sheet; worksheet = $worksheetName
  branch = $branch; build = [string]$buildNumber; sha = $sha
  cpu = $cpu; version = $version; image = $image
  controls = @( $controls | Select-Object controlId,controlName,type,options )
  complete = $complete
  duplicates = $duplicates; reuse = $reuse
} | ConvertTo-Json -Depth 6 -Compress
```

首次回显前运行以下只读准备命令。只在本机临时目录保存参数摘要，不访问明道云。失败时停止，不沿用之前的确认单。

```powershell
$inputJson | python -B -X utf8 scripts/record.py prepare
```

## 5. 回显并等待确认（必须暂停）

按准备命令输出的 `review` 向用户展示以下确认单，替换所有占位符。选项展示可读名称，附上实际选项 key 和控件 ID 供核对。只展示业务参数，不展示凭据。多架构分别列出每条记录及总数。存在重复或查重不完整时只报告结果，不进入创建确认。

> **待确认，尚未创建**（确认单 `<ticket>`）
>
> - 目标为 <站点及账号> → 研发管理 → 私有部署 → 大镜像构建（<工作表 ID>）
> - Jenkins ops #<编号>，分支 <分支>，提交 <短 SHA>
> - 查重结果为 <同品牌、CPU、镜像、版本的匹配数及同源镜像复用情况>
> - 品牌 mingdao，CPU <架构>，镜像 ops，版本 <实际 OPS 版本>
> - 构建离线镜像开启，镜像漏扫关闭
> - 源镜像地址为 <完整仓库和标签>
> - 禁用 CLI 表单默认值，只提交以上七项，分支和测试环境留空。创建将触发明道云工作流。
>
> 是否确认按以上参数创建 <数量> 条记录？请回复“确认创建”。若只创建部分记录，请先指定架构，我会单独回显后再请你确认。

发出确认单后立即停止。只有用户在看过本次参数后明确同意创建，才进入下一步。未回复、回复含糊、要求修改或取消时不写入。取消、改变范围或替换确认单时，用 `python -B -X utf8 scripts/record.py discard --ticket "$ticket"` 删除对应旧单的本机摘要。此命令不会访问明道云。

## 6. 确认后提交一次

提交前重新核实账号、工作表、控件映射、构建产物和查重结果。用第 4 步重新生成参数，逐项比对已确认的参数。出现重复立即停止。目标、参数、来源或查重情况变化，或无法还原原确认单时，重新回显并等待新的确认。禁止把用户回复拼入命令。

只使用本次已回显的 `ticket`。收到用户明确确认后，按第 4 步重新查询、生成最新 `$inputJson`，不要重新运行 `prepare` 替换原编号。`$ticket` 从原确认单取得，`$reply` 只在用户明确回复“确认创建”时取该回复。多条记录按用户明确确认的范围分别执行，单独指定架构但未明确确认创建时继续等待。不要将回复直接插入命令文本，也不要自动代答。

```powershell
$inputJson | python -B -X utf8 scripts/record.py submit --ticket "$ticket" --reply "$reply"
```

脚本要求明确回复，校验最新参数与原确认单摘要完全一致后，才通过 `hap-cli` 执行创建。确认单只能使用一次。取消、参数变化、丢失编号或切换执行环境时废弃旧单，重新走查重、回显、确认流程。

每个架构只提交一次。提取返回的 rowId。超时、无 ID 或结果不明时用版本组合和源镜像重新查询，只有唯一匹配才能接续。禁止盲目重试或自动点击「重新构建」。若确认未写入且需要重试，返回第 4 步重新查重、回显和请求确认。

## 7. 回读与交付

用 `hap --profile prod --json worksheet record get $sheet $rowId` 读取该行，核对七个输入字段、分支和发布到测试环境是否留空，以及镜像状态、离线镜像状态、镜像 ID。按实时选项解释状态，建议每 30 秒查询一次，最长 30 分钟。镜像「已完成」且离线镜像「已生成」才报告完成。工作流失败、字段不符或超时时报告实际状态和可恢复的 rowId。仅创建成功时说明仍在处理，不能据此宣称部署成功。

按架构汇总分支、提交、构建链接、源镜像、OPS 版本、记录 ID 和两项状态。只返回脱敏信息。恢复时优先复查已有记录，其次复用指定成功构建，避免重复构建或重复写入。
