# 代码评审记录

交付状态更新（2026-12-03）：用户已授权提交并推送本次修改。下文关于未提交 / 未推送的记录为 2026-11-26 检查时的历史状态；提交交付不会自动关闭覆盖率、遗留测试或独立人工评审事项。

## 0. 评审范围与方法

日期：2026-11-26；基础版本：`faf49a96e01c8d7d7001a9ed8d4f4e3f34e181ad`。

本次评审覆盖 SonarQube 扫描的五组修复、对应测试、扫描配置与 CI 接入，并抽查相关调用链。依据 [CodeQualitySkill](https://github.com/bettermorn/ACMWDevHubPPT/blob/master/Methodology/CodeQualitySkill.md) 的检查维度，按现有项目情况编写本记录；仓库未提供独立的评审模板文件，本表是项目适配版。

**评审结论：Top 5 修复已验证；全仓严格质量验收暂不通过。** 原因是新增覆盖率尚未达标、旧测试不能收集、类型与依赖安全检查尚未完成。不能用 Sonar 页面绿色 Passed 替代这些检查。

## 1. 变更说明

| 范围 | 内容与目的 |
| --- | --- |
| 后端服务 | `code/module3_host/api/service.py`：更换随机选择实现，保持选题及回合规则 |
| 管理员 CLI | `scripts/create_admin.py`：以线性解析替换邮箱正则，保留账号创建行为 |
| Vue 主界面 | `code/module4_frontend/src/App.vue`：六个提交按钮显式声明用途 |
| 管理界面 | `code/module4_frontend/src/components/AdminUsers.vue`：搜索按钮显式声明提交用途 |
| 圆桌样式 | `code/module4_frontend/src/components/roundtable.css`：补齐两处通用字体回退 |
| 测试 | 新增 `test_quality_regressions.py`、`quality.spec.js`，加强 `admin.spec.js` |
| 检查与证据 | `sonar-project.properties`、`.coveragerc`、`scripts/sonar_evidence.py`、CI、开发依赖及两份文档 |

五个生产文件为本次修复主体；额外一个 Python 脚本负责导出证据，三个测试文件验证修复。业务修复规模较小，证据文件不作为业务重构行数计算。

## 2. 自动检查记录

| 检查维度 | 结果 | 证据及边界 |
| --- | --- | --- |
| Python 语法是否可编译 | 通过 | 当前模块与 scripts 的 `compileall -q` 退出 0；不是静态类型检查 |
| 前端是否可生产构建 | 通过 | [Vite 实际输出](evidence/code_quality/after-build.txt) |
| 当前后端测试是否通过 | 通过 | [111 passed](evidence/code_quality/after-tests.txt)，包含新增 17 项 |
| 前端 API 测试是否通过 | 通过 | [2 passed](evidence/code_quality/after-frontend-tests.txt) |
| 浏览器流程是否通过 | 通过 | [7 passed](evidence/code_quality/after-browser.txt)，含移动端与三队友失败恢复 |
| 所有测试目录是否可收集 | 不通过 | R6：旧 `tests/unit` 出现 [4 个收集错误](evidence/code_quality/legacy-unit-collection.txt) |
| 是否无工具警告 | 不通过 | R7：pytest 17 条第三方弃用警告；Scanner 有缺失 blame 警告 |
| Sonar 是否仍有未关闭问题 | 通过 | [0 条](evidence/code_quality/after-issues.json)，原 11 条自动 FIXED |
| 新增代码覆盖率是否达到 80% | 不通过 | R8：[门禁数据](evidence/code_quality/after-gate.json) 为 20.0%，部分条件被忽略 |
| 全仓严格类型检查 | 未验证 | R9：未运行 mypy/等效 Vue 严格类型检查 |
| 独立依赖漏洞与密钥扫描 | 未验证 | R10：未运行 pip-audit/npm audit/gitleaks；Sonar 分析不能替代所有工具 |
| 新文件是否已有提交记录 | 不通过 | R11：本次修改与新文件留在工作区，尚未提交；没有代替用户提交或推送 |
| GitHub Actions 是否已在线验证 | 未验证 | R12：仅完成配置，本次未推送；还需可访问的 Sonar 服务与仓库变量/Secret |
| 接口快照是否兼容 | 通过 | 重新导出 OpenAPI 后无差异 |

## 3. 设计与行为核查

| 评审点 | 判断 | 依据 |
| --- | --- | --- |
| 修复是否对应扫描发现 | 通过 | R1–R5 对应原始 11 条扫描记录，未混入新的业务功能 |
| 模块职责是否清楚 | 通过（变更范围） | 服务仍负责编排，管理员 CLI 仍负责交互；未把数据库逻辑搬入前端 |
| 算法开销是否可控 | 通过（邮箱解析） | `scripts/create_admin.py:15` 先检查长度，再进行有限次数线性字符串遍历 |
| 是否引入不必要的抽象 | 未发现 | 只增加一个校验函数，未引入第三方邮箱解析库或新的模式层 |
| 是否遵循现有架构文档 | 通过（抽查） | 未改变 [架构约定](architecture.md)、HTTP 路径、消息及队友契约 |
| 能否声称全仓结构都达标 | 不能确认 | 本次未逐函数验证全部长度/复杂度阈值；总圈复杂度反而增加 5 |

## 4. 代码质量核查

### 可读性与接口

| 评审点 | 判断 | 证据 |
| --- | --- | --- |
| 按钮用途是否明确 | 通过 | `App.vue:102,107,113,125,133,134` 与 `AdminUsers.vue:42` 显式提交；没有把提交按钮改成普通点击按钮 |
| 新校验函数是否表达意图 | 通过 | `scripts/create_admin.py:15` 的 `valid_email` 只返回布尔值，错误提示仍由 CLI 边界负责 |
| 前端视觉是否有字体回退 | 通过 | `roundtable.css:8,34`；浏览器读取计算样式，而不是只匹配源文件字符串 |
| 是否增加无关格式化 | 未发现 | 五个业务文件仅有对应规则修复 |

### 输入、安全与资源

| 评审点 | 判断 | 证据与限制 |
| --- | --- | --- |
| 邮箱边界是否先于密码提示检查 | 通过 | `test_quality_regressions.py:43`：非法与过长邮箱直接退出，未创建数据库 |
| 原有可接受邮箱语法是否保持 | 通过（测试范围） | 有效账号规范化写入数据库；仍要求一个 `@` 和域名中的分隔点，不承诺 RFC 全量支持 |
| 随机选择是否避免依赖普通 PRNG | 通过 | `service.py:1,82` 使用 `secrets`；不是已证明原代码存在可利用的密码学漏洞 |
| 是否泄露题目私有答案 | 通过（回归范围） | `test_quality_regressions.py:21` 检查进行中没有 `solution`；既有 API 与队友测试继续通过 |
| 管理员权限边界是否保留 | 通过（抽查） | `api/app.py:177,185` 继续要求 admin，现有用户测试及 admin 浏览器回归通过 |
| SQL 是否采用参数绑定 | 通过（抽查相关路径） | `storage/repository.py:253,254,260` 等使用占位符和参数元组；不是全仓注入审计结论 |
| 数据库连接是否按作用域释放 | 通过（抽查） | `storage/repository.py:81` 的 context manager 在 finally 关闭连接 |
| 是否改变并发写控制 | 未改变且回归通过 | `storage/repository.py:258` 保存时校验版本；未增加锁或共享状态 |
| 是否已证明生产环境无资源泄漏或死锁 | 未验证 | 现有测试不足以证明生产长时间运行性质 |

### 错误、测试与重复代码

| 评审点 | 判断 | 证据与限制 |
| --- | --- | --- |
| 是否通过吞异常使扫描通过 | 未发现 | 本次没有新增 catch/except、空返回或规则抑制 |
| 密码是否出现在 CLI 成功输出中 | 未发现 | `test_quality_regressions.py:55` 验证输出不含测试口令，数据库存储的是哈希 |
| 测试是否验证可观察行为 | 通过 | 真实 SQLite 管理员记录、未重复选题、真实浏览器提问/评分及计算样式均有断言；未 mock 被测函数本身 |
| 是否保留现有测试 | 通过 | 未删除现行测试；旧测试失败单独列为 R6 |
| 是否消除了所有重复代码 | 无此结论 | Sonar 重复行比例仍为 0.0%，表示本次扫描口径下未报告重复；不是人工证明全仓无重复 |
| 是否已审查所有依赖风险 | 未验证 | R10；本次只新增固定版本 coverage 开发依赖 |

## 5. 问题清单与处置

以下行号为前测原始位置；R1–R5 的完整 issue key、规则与问题描述保存在 [前测问题 JSON](evidence/code_quality/before-issues.json)，后测关闭记录保存在 [resolved JSON](evidence/code_quality/after-resolved.json)。

| 编号 | 文件与行号 | 发现 | 状态 |
| --- | --- | --- | --- |
| R1 | `code/module3_host/api/service.py:82` | MAJOR / Security Medium；`python:S2245`，普通伪随机选择需要确认适用性 | 已修复并自动 FIXED；不夸大为已证实漏洞 |
| R2 | `scripts/create_admin.py:25` | MAJOR / Reliability Medium；`python:S8786`，邮箱正则存在回溯风险 | 已改为线性解析并自动 FIXED |
| R3 | `code/module4_frontend/src/App.vue:102,107,113,125,133,134` | MAJOR / Reliability Medium；`javascript:S9011`，六处按钮提交意图隐含 | 六处全部修复并自动 FIXED |
| R4 | `code/module4_frontend/src/components/AdminUsers.vue:42` | MAJOR / Reliability Medium；`javascript:S9011`，搜索按钮类型隐含 | 已修复并自动 FIXED |
| R5 | `code/module4_frontend/src/components/roundtable.css:8,34` | MAJOR / Reliability Medium；`css:S4649`，缺少通用字体回退 | 两处全部修复并自动 FIXED |
| R6 | `tests/unit/test_puzzle_config_cli.py:10`、`test_puzzle_model_client.py:8`、`test_puzzle_service.py:8`、`test_puzzle_skill.py:8` | 项目遗留：旧模块不存在，四个测试文件不能收集 | 待迁移或明确归档；本次保留原文件 |
| R7 | `.venv/Lib/site-packages/langsmith/_internal/_beta_decorator.py:92`；`sonar_evidence.py:1` 等未提交文件 | 验证限制：依赖弃用警告与 Git blame 不完整 | 已记录；待兼容依赖更新与提交后复核 |
| R8 | `.coveragerc:3`、`scripts/create_admin.py:15`、前端源码 | 验收不足：scripts/前端覆盖率未完整采集，新增覆盖率仅 20.0% | 待统一采集范围后重建基线；未标为达标 |
| R9 | `pyproject.toml:14`、`code/module4_frontend/package.json:6` | 验证不足：尚无本次严格类型检查结果 | 后续配置与运行，不能填写已通过 |
| R10 | `requirements-dev.lock:1`、`code/module4_frontend/package-lock.json:1` | 验证不足：未运行独立依赖漏洞扫描 | 后续核查，无“依赖无高危漏洞”的结论 |
| R11 | `scripts/sonar_evidence.py:1`、`tests/architecture/test_quality_regressions.py:1`、`code/module4_frontend/e2e/quality.spec.js:1` | 交付状态：新增源码/测试仍在工作区，没有提交记录 | 待用户审阅提交；源码摘要已留存 |
| R12 | `.github/workflows/ci.yml:67` | 验证不足：Sonar job 尚未在 GitHub 执行，远端配置未提供 | 配置已实现；待可达服务地址和 Secret 后在线验证 |

R1–R5 共 11 条扫描问题；R6–R12 是人工自审发现的项目遗留或验证缺口，不伪装成 Sonar 扫描新增问题，也没有擅自给它们生成远端 Issue 编号。

## 6. 复查结论与跟踪

| 结论项 | 结果 | 说明 |
| --- | --- | --- |
| 本次五组问题的修复是否完成 | 是 | 全部 11 条由服务端标记 FIXED；111 项后端、2 项前端单元、7 项浏览器测试通过 |
| 修改后是否重新扫描并回归 | 是 | 两次真实扫描、前后指标、测试日志与截图全部留存 |
| 能否判定全仓严格质量验收通过 | 否 | R6–R12 尚未关闭；特别是新增覆盖率不足与旧测试收集失败 |
| 是否已有人类评审通过 | 否 | 只有 AI 自审，本文件不代替人工签字 |
| 是否已提交或推送 | 否 | 所有变更保留在工作区供审阅 |



实际复扫截图：

![SonarQube 实际复扫结果](evidence/code_quality/after-overview.png)

实际浏览器回归截图：

![Playwright 实际 7 项通过报告](evidence/code_quality/after-playwright.png)

详细指标、复现命令与截图说明见 [代码质量报告](code_quality.md)。
