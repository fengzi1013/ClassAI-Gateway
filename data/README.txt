运行时数据目录（内容不入库）
==============================

此目录由程序自动创建，存放真实教学数据，已被 .gitignore 排除。

  classai.db                  SQLite 数据库（学生、课程、对话、作品、评价）
  task_uploads/               学生提交的图片作品
  teaching_resources/         教师上传的教材原件
  simulated_worksheets/       模拟脚本生成的学习单（tools/ 使用）
  answer_keys/                答案库 JSON（tools/ 模拟填空使用）

备份请整个目录一起复制，或先停服务再做在线备份。
不要把本目录的任何内容提交到公开仓库。
