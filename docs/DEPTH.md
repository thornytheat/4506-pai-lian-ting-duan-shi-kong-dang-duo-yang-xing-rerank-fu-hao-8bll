# 排练厅短时空档多样性重排运行约束

AI/ML - 搜索与推荐。档期世代与占用信号 → 排练室筛选 → 时间区间和运营方重排 → 短名单。

## 功能模块

| 职责 | 执行动作 | 对外入口 | 源码 | 单元测试 |
|---|---|---|---|---|
| M1 排练需求理解 | 解释查询并核对词语范围 | `词典变更与查询` | `src/rehearsaldesk/booking_intent/contracts.py` `src/rehearsaldesk/booking_intent/phrases.py` `src/rehearsaldesk/booking_intent/service.py` | `tests/test_booking_intent.py` |
| M2 房间空档目录 | 审核更正与索引条目 | `目录变更与回滚` | `src/rehearsaldesk/studio_slots/contracts.py` `src/rehearsaldesk/studio_slots/postings.py` `src/rehearsaldesk/studio_slots/service.py` | `tests/test_studio_slots.py` |
| M3 使用核验 | 核对权限与生效窗 | `限制变更与查询` | `src/rehearsaldesk/use_clearance/contracts.py` `src/rehearsaldesk/use_clearance/eligibility.py` `src/rehearsaldesk/use_clearance/service.py` | `tests/test_use_clearance.py` |
| M4 排练场候选检索 | 读取匹配与候选来源 | `rank-studios` | `src/rehearsaldesk/rehearsal_recall/contracts.py` `src/rehearsaldesk/rehearsal_recall/matching.py` `src/rehearsaldesk/rehearsal_recall/service.py` | `tests/test_rehearsal_recall.py` |
| M5 实时占用 | 核对可见的站点观测 | `观测变更与查询` | `src/rehearsaldesk/room_occupancy/contracts.py` `src/rehearsaldesk/room_occupancy/history.py` `src/rehearsaldesk/room_occupancy/service.py` | `tests/test_room_occupancy.py` |
| M6 首屏档段编排 | 输出可执行的业务结果 | `rank-studios` | `src/rehearsaldesk/session_slate/contracts.py` `src/rehearsaldesk/session_slate/selection.py` `src/rehearsaldesk/session_slate/service.py` | `tests/test_session_slate.py` |
| M7 排期记录 | 写入并回读版本凭据 | `GET /api/receipt/{id}` | `src/rehearsaldesk/booking_trace/contracts.py` `src/rehearsaldesk/booking_trace/audit.py` `src/rehearsaldesk/booking_trace/service.py` | `tests/test_booking_trace.py` |

## 已知边界与回归

| 登记号 | 条件 | 系统处理 | 实现 | 用例 |
|---|---|---|---|---|
| TRAP-19 | 同短语的候选规则竞争 | 按明确优先级与稳定标识选择 | `src/rehearsaldesk/booking_intent/phrases.py` | `tests/test_booking_intent.py::TestQueryUnderstanding::test_overlapping_dictionary_priority_is_deterministic` |
| TRAP-23 | 邻接窗口共用一个时点 | 开始计入且结束排除 | `src/rehearsaldesk/use_clearance/eligibility.py` | `tests/test_use_clearance.py::TestEligibilityRules::test_adjacent_window_does_not_block` |
| TRAP-26 | 两个草稿基于同一世代同时签发 | 按事务内的世代比较拦截迟到提交 | `src/rehearsaldesk/operations.py` | `tests/test_register_workflow.py::TestRegisterWorkflow::test_two_prepared_changes_do_not_overwrite_each_other` |
| TRAP-35 | 授权条件过滤后没有可用条目 | 空集合不计排名与关联词 | `src/rehearsaldesk/rehearsal_recall/service.py` | `tests/test_rehearsal_recall.py::TestCandidateDiscovery::test_empty_acl_mask_produces_no_rank_scores` |
| TRAP-42 | 已采样数据在请求完成后才到达 | 同时检查时间窗与观测可见时点 | `src/rehearsaldesk/room_occupancy/history.py` | `tests/test_room_occupancy.py::TestObservations::test_excludes_future_and_late_observation` |
| TRAP-43 | 没有相关词项时计算权重 | 空召回给明确结果 | `src/rehearsaldesk/rehearsal_recall/matching.py` | `tests/test_rehearsal_recall.py::TestCandidateDiscovery::test_no_relevant_token_yields_empty_lexical_index` |
| TRAP-45 | 全角字符和组合重音混排 | 存储到原文字符区间的映射 | `src/rehearsaldesk/booking_intent/phrases.py` | `tests/test_booking_intent.py::TestQueryUnderstanding::test_normalized_phrase_keeps_original_unicode_span` |
| TRAP-50 | 通道的原始得分尺度不同 | 按名次归并保留来源 | `src/rehearsaldesk/rehearsal_recall/matching.py` | `tests/test_rehearsal_recall.py::TestCandidateDiscovery::test_lane_scale_invariant_and_derived_from_ranks` |
| TRAP-53 | 长短查询混跑导致上下文串扰 | 每次检索单独处理请求的候选与上下文 | `src/rehearsaldesk/rehearsal_recall/service.py` | `tests/test_rehearsal_recall.py::TestCandidateDiscovery::test_mixed_query_sequence_does_not_poison_the_recall` |
| TRAP-54 | 授权窗口或上游版本变化 | 拒绝旧回执的回读与复用 | `src/rehearsaldesk/booking_trace/audit.py` | `tests/test_booking_trace.py::TestReceiptGuard::test_reverification_rejects_changed_document_window` |
