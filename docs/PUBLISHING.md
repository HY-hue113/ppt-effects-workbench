# 发布清单

## 当前定位

- Windows + Microsoft PowerPoint
- DSH 桌面插件
- 源码公开，**PolyForm Noncommercial 1.0.0**，不是 OSI 开源
- 效果库 / 字体 / 参考 PPT 单独授权

## 发布前必须改

### 1. 统一插件 id

当前这个仓库为了不破坏本机 profile，仍保留：

```text
client.js            id: @local/ppt-effects-workbench
cordis.patch.yml     本机文件（已 gitignore）
profile package.json @local/ppt-effects-workbench
```

公开版本应统一改为：

```text
dsh-ppt-workbench
```

涉及：

- `client.js` 顶部 `__ModuleLoader__.load({ id: ... })`
- `cordis.patch.example.yml`
- 用户的 profile `package.json`：
  - `dependencies`
  - `dsh.profile.bundles`
- DSH profile 重新安装/relink

不要在未迁移 profile 的情况下直接改 id，否则本机工作台会加载失败。

### 2. 确认本机配置未提交

```bash
git status --ignored
git ls-files | findstr cordis.patch
```

`cordis.patch.yml` 不应出现在公开仓库，只在本地保留。

### 3. 许可证

- `LICENSE`：PolyForm Noncommercial 1.0.0
- `package.json`：`"license": "PolyForm-Noncommercial-1.0.0"`
- README 不要写 “open source”，写：

```text
source-available, noncommercial use only
```

### 4. 数据和素材

不要提交：

- 效果库 `D:\DSH效果库\ppt-effects`
- 微软雅黑字体
- 商业模板 / 参考 PPT / 图片
- 用户草稿、报告、free 工作区
- 个人 `cordis.patch.yml`

### 5. 包内容

`package.json` 的 `files` 至少包含：

```text
lib/
client.js
tools/
preview/
data/
locale/
docs/
LICENSE
cordis.patch.example.yml
```

发布前执行：

```bash
npm pack --dry-run
```

确认 `tools/typeset_pptx.py`、`seam_check.py`、`template_editor.py` 都在包里（`slot_plan.py` 已于 2026-11-26 删除）。

### 6. 验证

```text
node --check client.js
tools\workbench_healthcheck.cmd
检查环境 -> 全绿
新建 profile / 新电脑 -> 安装 -> 首次向导
```

## 建议的仓库结构

```text
dsh-ppt-workbench/     # 插件代码
ppt-effects-library/   # 效果库，单独授权
```

不要把两者混在一个公开仓库，避免代码许可证和素材许可证冲突。
