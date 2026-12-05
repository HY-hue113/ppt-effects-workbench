# 插件 id 迁移预案

本机当前仍是旧 id：

```text
@local/ppt-effects-workbench
```

公开版本使用：

```text
dsh-ppt-workbench
```

为避免迁移时工作台直接消失，按下面顺序做。

## 0. 备份

备份：

```text
~/.dsh/profiles/desktop/package.json
~/.dsh/profiles/desktop/pnpm-lock.yaml（如有）
```

并确认当前 profile 指向：

```text
C:\Users\<you>\Documents\deepseek-harness\default-workspace\ppt-effects-workbench
```

## 1. 生成发布副本

在插件目录执行：

```bash
npm run release:prepare
```

输出：

```text
dist/dsh-ppt-workbench/
```

这个副本会把 `client.js` 的 `__ModuleLoader__.load({ id: ... })` 改成：

```text
dsh-ppt-workbench
```

本机源码目录**不变**，所以当前工作台还能用。

## 2. 迁移新 id

只改发布副本或新 profile，不要先改本机：

1. 在 profile 的 `dependencies` 中增加：

```json
"dsh-ppt-workbench": "link:<发布副本或安装路径>"
```

2. 在 `dsh.profile.bundles` 中增加：

```text
dsh-ppt-workbench
```

3. 重新安装/relink profile：

```bash
pnpm install
```

4. 重启 DSH。

## 3. 验证

在新会话里确认：

```text
工作台能打开
环境兼容性全绿
free_kit / 槽位 / 模板 / 排版 / 接缝都能用
```

## 4. 回退

如果新 id 加载失败：

1. 恢复 profile 的 `package.json`
2. 删除 `dsh-ppt-workbench` 依赖和 bundle
3. `pnpm install`
4. 重启 DSH

旧工作台目录和旧 id 没有被修改，可以直接回退。

## 注意

- `client.js` 的 module id 必须和 profile bundle 名称一致
- 不要在未验证前删除旧 id
- `cordis.patch.yml` 是本地文件，不提交
- `release:prepare` 不会上传任何东西，只生成 `dist/`
