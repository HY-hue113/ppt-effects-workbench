# 发布流程与清单

## 当前定位

- Windows 10/11 + Microsoft PowerPoint + DSH 桌面版
- 源仓库用于本地开发（包名本地 id，`private: true`）；**Release 发布包统一改名 `dsh-ppt-workbench`**（`private: false`）
- 源码公开，**PolyForm Noncommercial 1.0.0**，不是 OSI 开源
- 效果库 / 字体 / 参考 PPT 单独授权，不进本仓库

## 发布前步骤（2026-12-15 起）

1. **改版本**：`package.json` 的 `version`（当前 `1.1.2`）；写 `release/RELEASE_NOTES_v<ver>.md`。
2. **更新文档**：README、AI_INSTALL、docs/COMPATIBILITY 的版本与功能变化。
3. **生成正式包（改包名 + 脱敏）**：

   ```bash
   node tools/prepare_release.mjs
   ```

   输出 `dist/dsh-ppt-workbench`：`package.json` 的 `name` 改为 `dsh-ppt-workbench`、`private: false`，`client.js` 模块 id / `cordis.patch.example.yml` 的 `name` 改成正式名，文本里的旧包名与 `C:\Users\Administrator` 被替换；不带 `.github`、`release`、`dist`、`tools/baseline*`、`free` 草稿、`cordis.patch.yml`。
4. **一致性自检**：

   ```bash
   node tools/test_release.mjs
   ```

   确认 dist 的包名 / id / patch 名 / 安装文件 / 无本机路径都正确。
5. **打 Release 资产**：

   ```bash
   python tools/make_release.py --with-full --with-previews --with-skill --suite
   ```

   只从 `dist/` 打插件包；产出插件、完整效果库、预览、`ppt-master` 技能四个组成 zip、`dsh-ppt-suite-<ver>.zip` 总包与 `release.json`（sha256），都在 `release/`。插件 zip 内会生成 `cordis.patch.yml`（来自 dist 的 example，正式包名）；总包含四个组成 zip、安装脚本、`suite.json`、工作台 LICENSE 和 `LICENSE-ppt-master`。四个组成 zip 只作为 suite 的构建中间产物，不再单独上传 Release；`--suite` 时 `release.json` 只列公开的 suite 与插件包。

   `make_release.py` 默认优先取配置的 `baseLibraryRoot`（叠加模式下），避免把用户层打进基础库发行包；也可用 `--library` 显式指定。
6. **验证安装**：至少在一台干净机器（或全新 `%USERPROFILE%\.dsh\profiles\<profile>` 测试）跑 `install.ps1`（首次安装可用 suite 里的 `安装工作台.cmd`，它会加 `-UseLayers`）→ DSH 注册插件 → `verify.ps1` 全 PASS。
7. **上传 GitHub Releases**：suite 总包 + `ppt-effects-workbench-<ver>.zip` + `release.json` + `RELEASE_NOTES_v<ver>.md`（组件 zip 不单独上传）。
8. `release/`、`dist/` 已 gitignore，不提交。不要提交效果库、参考 PPT、字体、用户草稿、本机 `cordis.patch.yml`。

## 发布检查清单

- [ ] `package.json` 版本 = Release 标签 = 工作台/库/预览 zip 名 = release/notes 文件名；`ppt-master` 技能 zip 用其 SKILL.md 里的版本
- [ ] 公开 Release 资产只有 suite + 插件包 + `release.json` + 发布备注；四个组成 zip 只作为 suite 内部/构建中间产物，不单独上传
- [ ] `git status` 干净；`cordis.patch.yml` 不在 `git ls-files`
- [ ] `node tools/test_release.mjs` 全 PASS
- [ ] `node tools/healthcheck.mjs --offline` 无 FAIL（本机安装）
- [ ] `tools\workbench_healthcheck.cmd` 在发布包里存在且可用
- [ ] 发布包 `package.json` 的 `name` 与 zip 内 `cordis.patch.yml` 的 `name` 一致
- [ ] suite 内含四个组成 zip、`install.ps1`、`suite.json`、`LICENSE`、`LICENSE-ppt-master`；临时 DshHome 下安装器自动发现并安装技能
- [ ] 全新环境安装 → 注册 → verify.ps1 全 PASS
- [ ] LICENSE 与 README 的授权说明一致（PolyForm-Noncommercial-1.0.0，不写"open source"）
- [ ] `install.ps1` / `verify.ps1` 保留 UTF-8 BOM（Windows PowerShell 5.1 读取中文脚本需要）；运行 `node tools\test_release.mjs`
- [ ] 自更新测试：`node tools/test_plugin_update.mjs`、`node tools/test_install_self_update.mjs` 通过；安装器发布资产带 sha256 摘要
- [ ] 新装三层库初始化出空用户 `effect-catalog.json`；用临时 DSH_HOME 启动一次真实 DSH web profile，确认插件 host 路由可访问
- [ ] GitHub Release 上传后确认 latest 资产包含 `dsh-ppt-suite-<ver>.zip`；在工作台点击「联网检查最新版」应成功而不是报缺 suite

## 已知边界

- 非 DSH 环境不可安装；macOS / Linux 不支持 PowerPoint COM，详见 `docs/COMPATIBILITY.md`。
- 旧版 0.1.1 发布包存在包名不一致问题（`package.json` 是本地 id、`cordis.patch.yml` 写了正式名），**不要继续分发 0.1.1 的 zip**。
