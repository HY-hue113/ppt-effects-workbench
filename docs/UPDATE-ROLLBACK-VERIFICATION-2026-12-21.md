# 隔离更新 / 回滚验收（2026-12-21）

## 范围

- 使用 `D:\PPT\p0\clean-install-20261221d` 隔离环境，不触碰当前真实库和当前 DSH。
- 通过本地 suite `release-candidate-1.1.1\dsh-ppt-suite-1.1.1.zip` 调用
  `updateLibraryFromSuite`（更新弹窗复用同一引擎）。
- 目标：验证备份回滚、再次更新、更新后可回滚，以及更新失败自动回滚。

## 结果

1. **已有 1.1.1 回滚到 1.1.0**：恢复 1.1.0 基础库/预览备份并重建有效库；
   base/effective 均 1.1.0、31 个效果、用户库 0。
2. **再次更新 1.1.0 → 1.1.1**：计划/应用成功；创建新的 base 备份和 preview 备份；
   base/effective 均 1.1.1、31 个效果、用户库 0、预览文件 660 个。
3. **用本次更新备份回滚 1.1.1 → 1.1.0**：恢复基础库与预览并重建有效库；
   base/effective 均 1.1.0、31 个效果、用户库 0。
4. **更新失败自动回滚**：`node tools/test_library_update.mjs` 全部通过
   （恢复旧基础库、恢复旧基础预览、有效库仍为旧基础版本）。

## 边界

- 本次是本地 suite 的更新/备份回滚，不是 GitHub `/releases/latest` 公网正式更新。
  1.1.1 仍是 pre-release，`/latest` 仍是缺 suite 的 v1.0.0；公网正式更新与回滚需等 1.1.1 转正后复测。
- 成功更新后的回滚使用 `updateLibraryFromSuite` 返回的 `backupBase` / `previewBackupRoot`
  手动恢复并重建有效库；更新过程失败自动回滚由自动化测试覆盖。

## 证据

- 详细记录：`D:\PPT\p0\rollback-acceptance-20261221\验收记录.md`
- 更新结果：`update-1.1.1-applied.json`、`update-1.1.1-result.json`
- 回滚/重建日志：`rollback-build-effective.log`、`rollback-build-effective-2.log`
- 自动回滚测试：`test-library-update.log`
