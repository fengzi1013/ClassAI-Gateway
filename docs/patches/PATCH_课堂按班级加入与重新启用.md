# 课堂按班级加入 / 可编辑 / 可重新启用

## 这次改了什么

1. **创建课堂时可以选班级加入**
   首页「创建课堂」卡片新增「加入的班级」勾选区，按班级逐个勾选（带每班人数，如 `42/42 人`），支持全选/清空。
   只有被勾选班级的学生进入本节课堂并获得额度；一个班都不勾会提示「请先勾选至少一个班级」。
   不传班级的老接口（脚本、旧前端）仍然按原行为把全部已启用学生加入，并记录当时的班级快照。

2. **可以编辑本节课加入的班级**
   新增「课堂列表」，列出最近 60 节课堂（名称、状态、加入班级、学生数、创建/结束时间）。
   点「编辑班级」弹出勾选面板，保存后按所选班级同步名单：
   - 新选中班级的学生 → 加入本节课堂，按本节额度初始化；
   - 被取消班级的学生 → 退出本节课堂（已用额度记录随之删除，**作品、评价、对话记录全部保留**）；
   - 仍在名单里的学生保持原样，已用额度不会因为再次保存被清零。

3. **停用后可以重新启用**
   每节课堂：「停用」把课堂置为已停用；「重新启用」把它恢复成进行中。
   因为系统同一时间只允许一节进行中的课堂（数据库有唯一索引），重新启用时会先把当前进行中的课堂自动停用，并提示「已重新启用，并把原先进行中的课堂停用」。

4. **老课堂自动补班级记录**
   早于本功能创建的课堂没有班级记录，服务启动时会按当时实际加入的学生反推班级写入 `course_classes`，所以「编辑班级」看到的是真实名单，不会默认把全部班级勾上。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/admin/classes` | 班级列表（名称、总人数、启用人数），空班级归为「未分班」 |
| GET | `/api/admin/courses` | 课堂列表，含 `classes`、`student_count` |
| POST | `/api/admin/courses` | 新增 `classes: []` 字段；不传则保持“全部启用学生”的旧行为 |
| PUT | `/api/admin/courses/{id}/classes` | 替换本节加入的班级并同步名单，返回 `added` / `removed` / `student_count` |
| POST | `/api/admin/courses/{id}/end` | 停用指定课堂 |
| POST | `/api/admin/courses/{id}/resume` | 重新启用，返回 `ended_other`（被自动停用的课堂数） |
| POST | `/api/admin/courses/end` | 保留：停用当前进行中的课堂 |

## 数据结构

新增表（`database.py` 与 `main.py` 的 SCHEMA 都会建）：

```sql
CREATE TABLE IF NOT EXISTS course_classes (
  course_id INTEGER NOT NULL,
  class_name TEXT NOT NULL,       -- 存班级名；学生班级为空时存 “未分班”
  created_at INTEGER NOT NULL,
  PRIMARY KEY(course_id, class_name),
  FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
);
```

学生名单仍以 `course_students` 为准，`course_classes` 只记录“这节课加入了哪些班级”，用于回显和编辑。

## 验证

- `pytest tests/test_smoke.py` → **47 passed**（新增 `test_course_classes_scope_edit_and_resume`：按班建课只收该班学生、加班、减班、空班级被拒、停用→重新启用、启用旧课时自动停用新课、不传班级时保持旧行为）。
- 用生产库副本起临时实例 + 无头浏览器实测：班级勾选面板 3 个班（42/42、43/43、1/1）；只勾两个班建课 → 85 人；编辑为「未分班」→ 1 人；停用 → 状态变已停用；重新启用 → 进行中。
- 截图：`D:\tmp\course_home.png`（创建课堂 + 课堂列表）、`D:\tmp\course_edit_modal.png`（编辑班级弹窗）。

## 升级注意

- 只改了 `main.py`、`database.py`、`static/admin.html`、`tests/test_smoke.py`；`data/` 不需迁移，新表随服务启动自动创建。
- **必须重启服务**（新接口、新表、新提示都只在重启后生效），然后 Ctrl+F5 强刷教师后台。
