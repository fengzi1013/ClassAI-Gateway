# PATCH：学生端评价展示顺序 + 参考答案不外泄

## 问题

1. 学生上传的答案与教师参考答案不同时，教师端评语里会出现「参考答案为……，学生写的是……」这类句子，
   而这条评语原样回流到了学生端——等于把答案直接交给学生，也暴露了老师手里有一份基准答案。
2. 评价结果在学生端是一整段文字，分数、五个维度、要改什么全混在里头，学生读完不知道先做什么。

## 改法

### 一、提示词把「给教师看」和「给学生看」拆成不同字段

AI 返回结构化 JSON，新增 `student_feedback`：

| 字段 | 读者 | 规则 |
| --- | --- | --- |
| `feedback` | 教师 | 完整评语，可以直说与参考答案的一致之处和差距 |
| `student_feedback` | 学生 | 用「你」，2–3 句：先做到的部分，再最关键的差距，最后一句做法；禁止出现「参考答案/评分基准/标准答案/教师答案/教师上传/对照」 |
| `criteria[].comment` | 学生 + 教师 | 只写「你写的是……，应为……」，同样禁止出现上述字样 |
| `improvements` | 学生 + 教师 | 3–5 条可执行修改项，按重要性排序，格式「位置：现在的问题 → 这样改：具体做法」 |

提示词里明确写了：`comment` 会原样显示给学生，差异要写成「你写的是……，应为……」；
「参考答案」这几个字只允许出现在教师评语 `feedback` 里。

### 二、服务端兜底过滤（关键）

模型不总是听话，历史评价里也已经存着带参考答案的文本，所以出口处必须自己过滤：

- `_strip_reference_mentions(text)`：按句切分（。！？；换行），整句提到参考答案的直接丢掉，
  其余句子保留；全被丢光就返回空串。
- `_student_evaluation_view(rubric, feedback, score)`：统一构造学生版载荷
  `{score, summary, dimensions, fixes, strengths}`，其中 summary 优先用 `student_feedback`，
  没有（历史评价）就用过滤后的 `feedback`；过滤后不足 24 字则按「得分 + 首要修改项/最弱维度」重写一句。
- 接上过滤的接口：`GET /api/student/tasks`、`GET /api/student/tasks/{id}/feedback`、
  `GET /api/student/learning-profile`（作品列表 + 阶段报告里的任务反馈），以及
  阶段报告的 AI 生成提示词（要求不提参考答案）。
- 学生版载荷里不再出现 `rubric.reference`（任务号、文件名、相似度），教师版照旧保留。

### 三、展示顺序

学生端与教师端都改成同一阅读顺序：

```
本次得分 63 分（满分 100）
五维度评价      探究问题理解 ██████░░ 14/20 + 批注
                观察与证据   █████░░░ 11/20 + 批注
                ……
需要修改的地方   1. 任务四：…… → 这样改：……
                2. ……
查看总评（折叠）  学生端默认收起；教师端直接展开为「评语：……」
```

学生端 `renderEvaluation(t)`、教师端 `renderAdminEvaluation(s)`，都用页面上已有的 `plainMath()` 处理文本，
公式记号不会变成乱码。

## 兼容性

- 数据库结构未变，`student_feedback` 存在 `evaluations.rubric_json` 里。
- 历史评价不需要重新跑：44 条旧评价全部能生成学生版文案，0 条为空、0 条泄漏「参考答案」。
- 没上传参考答案的任务，行为与之前完全一致（只是多了 student_feedback 字段与新的展示顺序）。

## 验证

- `pytest tests/test_smoke.py`：42 项全通过，新增 2 项
  （`test_student_side_never_sees_the_reference_answer`、
  `test_review_pages_render_score_then_dimensions_then_fixes`）。
- 真实 DeepSeek 跑第 12 课（有参考答案）：一份只写了三行的学习单得 63 分，
  五个维度批注全部是「你写的是……，应为……」，学生版 `student_feedback` 无任何参考答案字样；
  学生端三个接口返回的 JSON 里「参考答案/评分基准/reference」计数均为 0。
- 前端实测：1180px 与 492px 视口下评价块无横向溢出（`evalOverflow=0`，五行 `scrollWidth` 差值为 0）。
