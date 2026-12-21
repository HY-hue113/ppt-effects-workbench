# 自动自检记录（2026-12-20）

> 目标：在不合成鼠标/键盘输入、不执行真实基础库更新/作者入库/外部联网发布的前提下，尽可能用自动测试、真实本地库读取和子进程协议验证替代人工检查。
> 未完成的手动界面点击仍按 [`VERIFICATION-CHECKLIST.md`](VERIFICATION-CHECKLIST.md) 执行。

## 自动结果

- [x] 质量门 **23 项全过**：语法、页面/路由/库叠加、基础库更新、Release、预览、作者草稿、MCP、引导与选项状态、源库对比、发布包一致性和离线 healthcheck。（1.1.2 起为 25 项，见下方自更新条目。）
- [x] 当前配置为三层库：
  - `libraryRoot` = `D:\DSH效果库\ppt-effects-effective`
  - `baseLibraryRoot` = `D:\DSH效果库\ppt-effects-base`
  - `userLibraryRoot` = `D:\DSH效果库\ppt-effects-user`
- [x] 使用真实配置读取库状态：基础库 1.0.0 / gitHead `42e2f23` / 31 个效果；用户库 0 个；有效库 31 个；隐藏 0 / 覆盖 0。
- [x] 原库与基础快照只读对比：原库 798 个文件、基础快照 798 个文件，内容一致；没有未同步的原库改动。
- [x] 真实 MCP stdio 子进程自检（不是单元测试桩）：
  - `initialize` 成功，服务名 `ppt-effects-workbench-mcp`。
  - `tools/list` 返回 `library_status` / `list_effects` / `get_effect`。
  - `library_status` 返回基础库 1.0.0、31 个基础效果、31 个有效效果。
  - `list_effects` 关键词「湖景」命中效果1「湖景斜切滑入」。
  - `get_effect` 能读到效果1的 recipe 与 spec；子进程 stderr 为空。
- [x] 小鲸娘素材：已安装的 `dsh-whale-widget/assets/DSniang1.png` 存在（610×610 PNG）；Host 路由在临时 profile 夹具中可读取并返回 `image/png`。
- [x] 小鲸娘功能总览测试：六个入口、三种模式、常见任务、引导菜单接线和头像引用通过；不再单列帮助页独立引导卡。
- [x] 现有引导扩展：`? 引导` 菜单现在包含 5 项（功能总览 + 原四种模式引导）；`SpotlightTour` 每步内嵌小鲸娘；帮助页原有「固定顺序」卡头部也嵌入小鲸娘，不新增独立卡。
- [x] 按钮状态审计：引导菜单“当前项”双高亮已修复；单选切换会清掉旧选中、多选保留并标「可多选」；审计记录见 `docs/BUTTON-AUDIT-2026-12-20.md`。
- [x] 代码层自检覆盖：基础效果覆盖/隐藏/恢复、作者草稿 UI 参数、库状态、token 环境变量/凭据存储读取、MCP、源库对比。
- [x] GitHub token 底层支持：Host 夹具模拟 DSH credentials 服务，验证保存/清除/来源与不回显；普通界面已移除 token 设置入口。
- [x] 原库→基础快照：夹具验证计划、缺预览拒绝、通过临时 suite 写回和备份；真实原库只读计划 798/798 文件一致、660 个预览文件、31 个 ready 效果、10 个版本目录。
- [x] 多版本替换：测试验证 `spec.versions` 发布/更新/删除版本、基础覆盖显式版本、未写 versions 不继承基础版本，以及第一项必须指向主预览。
- [x] 更新弹窗降噪与学习模板提示：`test_pages` 验证折叠区、关闭按钮、学习模板输入清单、示例提示词和多版本收集说明；质量门 23 项通过。
- [x] 作者草稿删除：`test_authoring_drafts` 验证移动 .trash、禁止删除根目录/越界；`test_pages` 验证详情按钮和二次确认；学习模板示例与复刻边界断言通过。
- [x] Windows PowerShell 5.1 安装配置 BOM 修复：真实 5.1 安装 + `verify.ps1`（17 PASS / 3 WARN / 0 FAIL）；`test_library_overlay_host` 验证 BOM 配置可读，`test_release` 验证安装配置无 BOM 与 `.ps1` 脚本保留 BOM。
- [x] 真实 DSH web profile 加载：隔离 DSH_HOME/USERPROFILE，发布包插件加载成功，`/ppt-workbench/library/status` 200，基础/有效库 31 个；发现并修复新装用户库缺 `effect-catalog.json` 的问题。
- [x] DSH Desktop 目标 UI 流程：工作台、作者草稿删除确认、学习模板提示词/边界、更新弹窗；未执行写操作。截图 `D:\PPT\p0\ui-acceptance-20261221\`。
- [x] 本地独立 MCP 客户端（外部进程）连接 stdio 服务：三个只读工具均可用，`get_effect` 返回 recipe/spec。
- [ ] GitHub 公开更新：latest 仍是缺 suite 的 v1.0.0；待 1.1.1 转正后复测，不再要求私有 token。
- [x] 1.1.0 试验候选：插件/基础库/套件版本对齐；公开仓库界面移除 token 设置入口；候选包 6 个哈希一致；本地 suite 1.0.0 → 1.1.0 更新通过。
- [x] v1.1.0 pre-release 已上传（8 个资产，tag v1.1.0，main a02c27e）；latest 仍是 v1.0.0，在线检查待转正后复测。
- [x] 1.1.1 试验候选：修复安装器 pip 依赖名（skia-pathops）；插件/基础库/原库/套件对齐 1.1.1；隔离安装（不跳过依赖）成功；verify 17/3/0；suite 1.1.0→1.1.1 通过；已上传 pre-release（8 资产，tag v1.1.1）。
- [x] 隔离 DSH web UI 写操作：删除作者草稿、入库、同 ID 更新（备份）、覆盖基础效果 19 通过；清理后用户库 0、有效库 31；当前 DSH Desktop 的旧 Host 删除路由 405，未重启。
- [x] MCP Inspector 2.20.0 外部 CLI：tools/list、library_status、list_effects、get_effect 通过；基础/有效库 1.1.1、31 个效果；只读无写入。Claude Desktop/Cursor 真实宿主未测。
- [x] 真实作者学习会话：效果16 模板 → 作者草稿/预览 → 确认发布 → `效果U-E56D9644`；测试效果和草稿已清理，当前用户库 0、有效库 31、作者草稿 3 份。
- [x] 隔离本地 suite 更新/回滚：1.1.1→1.1.0、1.1.0→1.1.1、再次回滚 1.1.1→1.1.0 通过；失败自动回滚测试通过；公网 `/latest` 更新待 1.1.1 转正。
- [x] 1.1.2 自更新与版本对齐：插件本体自更新测试 12 项、安装器自更新测试 19 项通过；质量门 25 项全过（工作树路由测试使用 `DSH_WORKSPACE` 指向当前配置工作区）；插件/基础库/原库/有效库/套件对齐 1.1.2；候选目录 `D:\PPT\p0\release-candidate-1.1.2\` 的 6 个资产 hash 与 `release.json` 一致，suite 组件齐全。
- [ ] 1.1.2 公网发布与真实自更新：1.1.2 需成为 latest 后才能走公网检查；插件从 1.1.2 更新到后续版本的真实演练要等下一版；1.1.1 及更旧插件/安装器没有自更新代码，首次切到 1.1.2 需手动安装。
- [x] Git 状态：工作台 `main` 已本地提交，未 push、未发 Release；本轮最终提交号见交付回执。

## 只能由人工/外部环境完成

- [ ] 重启 DSH 后在真实界面逐项点击检验清单（本轮新增的 Host 路由/工具和客户端 UI 需要重新加载）。
- [ ] 用真实正式 suite 做一次「检查本地套件」，确认计划显示但不点确认。
- [ ] 真实 GitHub Release 检查/下载（公开仓库；1.1.1 已为 pre-release；latest 仍需转正验证）。
- [ ] 发起一次学模板/作者会话，审核真实作者草稿；入库/覆盖/更新需要用户确认。
- [ ] 外部 MCP 客户端实际接入并调用三个工具。
- [x] 授权审计、push、tag、GitHub pre-release 已执行（1.1.0/1.1.1 pre-release）。

## 本轮明确未执行

- 未合成鼠标/键盘点击，不替代手动界面验收。
- 未执行真实基础库替换、真实作者入库、真实下载/联网更新。
- 未重启 DSH、未 push、未打 tag、未创建 Release。
