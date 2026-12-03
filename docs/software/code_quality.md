# SonarQube 代码质量检查与重构报告

交付状态更新（2026-12-03）：用户已授权将报告、修复代码与测试提交并推送。下文“未提交 / 未推送”描述的是 2026-11-26 检查时的状态；本次重新验证后端 111 项测试、前端 2 项测试与构建通过，远端工作流结果需以推送后的实际运行记录为准。



本次结果：五组问题共 11 条扫描记录全部修复；传统指标 Bug **9 → 0**、Code Smell **1 → 0**、Vulnerability **1 → 0**。总复杂度没有下降，覆盖率也没有提高，具体数据见下表。

## 1. 环境、范围与可比性

| 项目               | 实际配置                                                                                        |
| ---------------- | ------------------------------------------------------------------------------------------- |
| 基础提交             | `faf49a96e01c8d7d7001a9ed8d4f4e3f34e181ad`                                                  |
| 扫描项目             | `ai-puzzle-mate-faf49a9`，与此前本机评估项目分开                                                        |
| 本机报告             | [SonarQube 总览](http://127.0.0.1:9000/summary/overall?id=ai-puzzle-mate-faf49a9)（需要本机服务仍在运行） |
| Server / Scanner | Community Build `26.11.0.134175` / CLI `8.4.0.16527`                                        |
| 本地验证环境           | Python `3.14.10` / Node `26.13.0`；CI 配置仍为 Python 3.11 / Node 22，未冒充本地已验证该组合                 |
| Java             | Temurin JDK `21.0.13.1+2`                                                                   |
| 扫描模式             | MQR Mode，沿用既有实例设置，前后没有切换模式                                                                  |
| 规则配置             | 内置 Sonar way core；Python 232、JavaScript 200、CSS 30、HTML 36 条活动规则                            |
| 质量门禁             | 内置 Sonar way，前后没有关闭或降低规则                                                                    |
| 前测 / 后测          | `before-faf49a9` / `after-faf49a9`                                                          |
| 分析时间             | 2026-11-26 10:21:43 / 10:34:07（UTC+8）                                                       |
| 源码范围             | `code` 与 `scripts`，由根目录 `sonar-project.properties` 固定                                       |
| 测试范围             | 当前架构测试 `tests/architecture` 与前端 `e2e`；前端 API 单元测试另由 `npm test` 运行                           |

扫描不包含 `legacy`、宣传视频、文档、运行数据库、依赖、构建产物、缓存和测试报告；测试代码不作为生产代码计算问题密度。`tests/unit` 是依赖已删除模块 `puzzle_generator` 的旧测试，不属于当前 CI 收集范围。没有删除或跳过现行测试来改善结果。

前测在业务代码修改前进行，已包含本次新增的扫描配置和证据导出脚本。后测是尚未提交的工作区，因此两次报告中的 Git revision 都是基础提交；不能把它解释为两个已提交的版本。分别保存的 [前测源码 SHA-256](evidence/code_quality/before-sources.json) 与 [后测源码 SHA-256](evidence/code_quality/after-sources.json) 标识实际文件内容。

邮箱兼容性复核后另执行一次后测，本文采用最后一次后测结果；中间分析仍保留在 Sonar 历史中。

两次规则快照仅 `lastUsed` 时间变化，规则 key、活动规则数和规则更新时间一致：[前测](evidence/code_quality/before-profiles.json)、[后测](evidence/code_quality/after-profiles.json)。

## 2. 重构前后的实际指标

以下为相同项目、相同扫描范围下的 **Overall Code** 指标，不是仅对新增代码的统计。

| 指标 | 重构前 | 重构后 | 变化 |
| --- | ---: | ---: | ---: |
| Bug（`bugs`） | 9 | 0 | -9 |
| Code Smell（`code_smells`） | 1 | 0 | -1 |
| Vulnerability（`vulnerabilities`） | 1 | 0 | -1 |
| 未关闭问题总数 | 11 | 0 | -11 |
| 圈复杂度总和（`complexity`） | 569 | 574 | +5 |
| 认知复杂度总和（`cognitive_complexity`） | 485 | 488 | +3 |
| 重复行比例（`duplicated_lines_density`） | 0.0% | 0.0% | 无变化 |
| Sonar 总覆盖率（`coverage`） | 69.2% | 68.9% | -0.3 个百分点 |
| 非注释代码行（`ncloc`） | 2178 | 2184 | +6 |
| 扫描生产文件数（`files`） | 43 | 43 | 无变化 |
| 技术债估计（`sqale_index`） | 20 分钟 | 0 分钟 | -20 分钟 |
| 默认门禁状态 | OK | OK | 两次均通过，见下方限制 |

原始数据：[前测指标](evidence/code_quality/before-measures.json)、[后测指标](evidence/code_quality/after-measures.json)、[前测问题](evidence/code_quality/before-issues.json)、[后测问题](evidence/code_quality/after-issues.json)。

**MQR 与作业分类的差异：** 页面前测显示 Security 1、Reliability 10、Maintainability 0；上表采用 API 仍提供的传统 Bug / Code Smell / Vulnerability 分类。邮箱正则问题在 MQR 中影响 Reliability，在传统分类中属于 Code Smell，因此页面上的 Reliability 10 不等于 Bug 9。报告没有把两种分类相加。

**复杂度增加原因：** 邮箱正则被替换成有显式长度、空白、分隔符检查的线性解析函数，新增的分支计入复杂度。用更可控的运行时间换取了少量显式分支，本次没有完成全项目复杂度治理。

**覆盖率限制：** 前后使用相同的 `.coveragerc`，只采集 `code` 下的 Python 代码；`scripts/create_admin.py` 虽由新增测试执行，但脚本不在该覆盖率采集范围内。新辅助函数增加了 Sonar 的待覆盖行数（1499 → 1505），没有获得相应导入覆盖记录。前端没有导入 JS/Vue 覆盖率，因而 Sonar 的多语言总覆盖率也不等于 coverage.py 的后端约 90%。后续若扩展采集范围，必须重新建立可比较的前后基线。

**默认门禁不能代替完整验收：** [后测门禁 JSON](evidence/code_quality/after-gate.json) 中 `ignoredConditions=true`，新增覆盖率实际值为 **20.0%**，低于门禁设置的 80%。小规模变更的部分条件被 Sonar 忽略，所以绿色 Passed 不能解释为覆盖率已达标。本报告明确保留这一不足。

## 3. 真实扫描截图

### 3.1 重构前总览

在业务代码修改前保存，可见 `before-faf49a9`、Security 1、Reliability 10、覆盖率 69.2%。

![重构前 SonarQube 实际总览](evidence/code_quality/before-overview.png)

### 3.2 重构前问题列表

原始页面可见 **11 issues**、随机数规则以及表单按钮问题。完整的 11 条记录保存在问题 JSON 中，截图只展示当时视口中的部分列表。

![重构前 SonarQube 实际问题列表](evidence/code_quality/before-issues.png)

### 3.3 重构后总览

可见 `after-faf49a9`、Security 0、Reliability 0。页面上的警告没有被裁除或隐藏。

![重构后 SonarQube 实际总览](evidence/code_quality/after-overview.png)

同一最终分析的覆盖率为 68.9%，重复率为 0.0%，在页面向下滚动后直接截取：

![最终 SonarQube 覆盖率与重复率](evidence/code_quality/after-metrics.png)

### 3.4 重构后未关闭问题

已清除软件质量过滤条件，只保留 OPEN / CONFIRMED 状态；页面显示没有未关闭问题。

![重构后 SonarQube 实际零问题页面](evidence/code_quality/after-issues.png)

### 3.5 分析历史

原始历史页面直接记录 `-11 Issues` 和 `-0.3% Coverage`，与本报告数据一致。

![SonarQube 实际分析历史](evidence/code_quality/after-history.png)

## 4. Top 5 问题与逐项修复

所有扫描记录都是传统 MAJOR / MQR Medium，没有检出 Blocker 或 High。为避免把同一类按钮告警当作多个独立改造任务，按“规则 + 文件/同一修复目的”归为五组，共覆盖全部 11 条记录。优先处理安全项，再处理运行时间和交互可维护性问题。这里的 Top 5 是五个修复单元，不是声称只有五条告警。

| 排序 | 规则、原始位置与数量 | 评估与修复 | 先补测试、再验证 |
| --- | --- | --- | --- |
| Q1 | `python:S2245`；`code/module3_host/api/service.py:82`；1 条 | 将 `random.choice` 换成 `secrets.choice`；保留避开上一题及单题库回退逻辑。该场景并非密钥生成，未把扫描提示夸大为已证实可利用的漏洞 | `test_quality_regressions.py:21`：单题库、多题库、连续换题、三队友与汤底隐藏；修改前后均通过 |
| Q2 | `python:S8786`；`scripts/create_admin.py:25`；1 条 | 移除可能回溯的邮箱正则；先限制长度，再用 `partition` 与空白检查解析；保留 CLI 原有邮箱接受语法，不宣称实现完整 RFC 邮箱校验 | `test_quality_regressions.py:43,55`：非法邮箱、过长邮箱在密码提示前被拒绝；有效邮箱规范化并实际建立管理员，口令不输出 |
| Q3 | `javascript:S9011`；`App.vue:102,107,113,125,133,134`；6 条 | 六处实际用于提交表单的按钮显式设置 `type="submit"`，保持原来通过 form submit 触发的交互。原行为已默认提交，本次使意图明确，未声称此前六处都不能使用 | `quality.spec.js:12`：登录、资料、密码、开局、提问及评分按钮；新增断言在修改前失败，修改后实际提问、队友轮转和评分通过 |
| Q4 | `javascript:S9011`；`AdminUsers.vue:42`；1 条 | 管理员搜索按钮显式设置 `type="submit"`，保留搜索表单事件 | `admin.spec.js:9` 增加搜索类型断言；修改前失败，修改后搜索、修改昵称、禁用/启用流程通过 |
| Q5 | `css:S4649`；`roundtable.css:8,34`；2 条 | 两处 Georgia 字体声明补充通用 `serif` 回退，避免依赖某个操作系统安装的字体 | `quality.spec.js:31`：真实浏览器检查 `.table-mark`、`.soup-bowl` 的计算字体及可见性；修改前失败，修改后通过 |

表中的源文件行号是前测行号，便于与 Sonar 原始记录核对。后测由服务端自动将全部 11 条标记为 **CLOSED / FIXED**，没有通过人工接受、误报标记或规则抑制来消除问题：[关闭记录](evidence/code_quality/after-resolved.json)。

## 5. 测试顺序与实际结果

| 检查 | 实际结果 | 证据 |
| --- | --- | --- |
| 原业务基线后端测试 | 94 passed，17 warnings | [前测日志](evidence/code_quality/before-tests.txt) |
| 新增后端行为测试，业务修改前运行 | 11 passed，17 warnings | [重构前回归](evidence/code_quality/pre-refactor-regressions.txt) |
| 新增/加强的浏览器测试，业务修改前运行 | 3 failed，分别是搜索按钮、主界面按钮及字体回退断言 | [重构前失败日志](evidence/code_quality/pre-refactor-browser.txt) |
| 邮箱兼容性复核 | 6 项边界测试中先有 3 failed / 3 passed，修正后全部通过；覆盖旧语法及 254/255 字符边界 | [修正前记录](evidence/code_quality/email-compatibility-before.txt) |
| 修改后完整后端测试 | 111 passed，17 warnings | [后测日志](evidence/code_quality/after-tests.txt)、[JUnit](evidence/code_quality/after-tests.xml) |
| 修改后前端 API 单元测试 | 2 passed | [Node 日志](evidence/code_quality/after-frontend-tests.txt) |
| 修改后前端生产构建 | 通过 | [构建日志](evidence/code_quality/after-build.txt) |
| 修改后完整 Chrome 浏览器回归 | 7 passed，0 failed、0 skipped | [浏览器日志](evidence/code_quality/after-browser.txt) |
| Python 语法编译 | `compileall -q` 退出 0 | 对当前 Python 模块与 scripts 实际执行 |
| OpenAPI 快照 | 重新生成后与仓库快照无差异 | `scripts/export_openapi.py` + `git diff --exit-code` |
| 演示模式队友评估 | 无失败项；2 局、8 次队友回合、重复率 0 | [评估 JSON](evidence/code_quality/after-teammates.json)；不代表真实模型效果 |

17 条警告来自当前 Python 3.14 环境下第三方 langsmith 使用已弃用的 `asyncio.iscoroutinefunction`。Node/Playwright 日志还包含颜色环境变量警告。没有将这些警告隐藏后写成“零警告”。

浏览器测试报告真实截图：

![Playwright 实际报告：7 passed](evidence/code_quality/after-playwright.png)

## 6. 本地复现与 CI

在根目录安装锁定依赖，然后按同样顺序运行。扫描前需启动 SonarQube 并从环境变量提供已有的项目分析令牌；本仓库不存储令牌。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m coverage run -m pytest tests/architecture
.\.venv\Scripts\python.exe -m coverage xml
npm --prefix code/module4_frontend ci
npm --prefix code/module4_frontend test
npm --prefix code/module4_frontend run build
npm --prefix code/module4_frontend run test:e2e

# SONAR_TOKEN 由本机安全环境提供；不要把令牌写进此文件或命令历史。
$env:SONAR_HOST_URL = 'http://127.0.0.1:9000'
& 'data/sonarqube/sonar-scanner-8.4.0.16527-windows-x64/bin/sonar-scanner.bat' `
  '-Dsonar.scanner.skipJreProvisioning=true' `
  "-Dsonar.scanner.javaExePath=$PWD/data/sonarqube/jdk-21.0.13.1+2/bin/java.exe" `
  '-Dsonar.projectVersion=verification' '-Dsonar.qualitygate.wait=true'
.\.venv\Scripts\python.exe scripts/sonar_evidence.py after --output test-results/sonarqube-verification
```

上面的工具路径是本机现存的忽略目录，不随 Git 分发。其他机器需自行安装同版本 Server/Scanner/JDK，并将 Scanner 路径替换为安装位置。导出脚本默认写本次证据目录；复现示例显式写入新的目录，避免覆盖本次原始记录。

`.github/workflows/ci.yml` 已加入后端 coverage XML 生成、产物上传，以及可配置的 SonarQube 扫描任务。该任务仅在仓库变量 `SONAR_HOST_URL` 非空且不是 PR 事件时启用，还需设置 Secret `SONAR_TOKEN`，并在目标实例中建立同名项目。GitHub 托管 runner 无法访问开发者电脑的 `127.0.0.1`，需使用 runner 可访问的服务地址；本次没有修改服务器对外访问权限，也没有写入 GitHub Secrets。

**CI 配置已经写入，本次未推送、未运行 GitHub Actions。** 本地检查通过不能冒充线上工作流已经通过。

## 7. 尚存问题与后续建议

1. `tests/unit` 的四个文件依赖已不存在的 `puzzle_generator`，实际收集产生 4 个错误：[原始记录](evidence/code_quality/legacy-unit-collection.txt)。应明确归档旧测试或迁移到现行模块，不能将本次 111 passed 描述为所有目录都通过。
2. 新增覆盖率 20.0% 未达到 80%。后续应在统一基线下采集 scripts 与 JS/Vue 覆盖率，完成前后对比；本次没有通过改排除项掩盖低覆盖率。
3. Scanner 对未提交/新文件报告缺少 blame 信息：[后测扫描日志](evidence/code_quality/after-scanner.log)。本次未提交，所以未宣称逐行归属和新增代码识别完全可靠。
4. 未执行全仓严格类型检查、独立依赖漏洞扫描及生产真实模型验证；Sonar way core 的零未关闭问题不代表没有全部类型的缺陷。
5. 本机嵌入式数据库只用于本次评估，不作为生产 SonarQube 部署方案。

## 8. 证据与参考

证据目录：[code_quality](evidence/code_quality/)。截图、JSON、日志与源码摘要均保存在仓库文档路径；本机服务关闭后静态证据仍可查看。

[证据清单](evidence/code_quality/manifest.json) 记录各文件 SHA-256、保存时间，以及八张原始截图对应的页面地址，便于核验文件完整性。

- [CodeQualitySkill 参考说明](https://github.com/bettermorn/ACMWDevHubPPT/blob/master/Methodology/CodeQualitySkill.md)：采用其先测试再修复、记录证据和如实评审的流程。
- [SonarQube 指标定义](https://docs.sonarsource.com/sonarqube-server/user-guide/code-metrics/metrics-definition)：用于区分复杂度、重复率和覆盖率。
- [SonarQube 模式说明](https://docs.sonarsource.com/sonarqube-community-build/user-guide/code-metrics/changing-modes)：用于说明 MQR 与传统问题分类的差异。
- [官方扫描 Action](https://github.com/SonarSource/sonarqube-scan-action/tree/v8.3.0)：CI 配置依据。
