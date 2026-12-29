"""每会话任务状态机（纯内存 / Python 3.9 标准库 / 不触网不读状态库）。

设计口径：
- 12 个任务状态 + 1 个回合状态 empty；合法迁移由 TRANSITIONS 显式给出，
  非法迁移抛 ValueError，绝不静默改写状态。
- 终态（completed/partial/unsupported/failed）无出边：继续做要开启新任务。
- 同状态视为字段更新（update），不触发迁移校验；改状态必须走 transition。
- derive_turn_status 的优先级表 PRIORITY 是唯一判定顺序，空任务返回 empty。

本模块不被既有入口导入，供上层任务调度方按需使用。
"""

STATUSES = (
    'recognized', 'evidence_planned', 'evidence_ready', 'diagnosed',
    'action_planned', 'waiting_for_consent', 'running', 'completed',
    'partial', 'unsupported', 'failed', 'uncertain',
)

# 合法迁移表（frozenset 值 = 允许的目标状态）。未列出 = 非法。
TRANSITIONS = {
    'recognized': frozenset({'evidence_planned', 'diagnosed', 'uncertain', 'unsupported', 'failed'}),
    'evidence_planned': frozenset({'evidence_ready', 'uncertain', 'unsupported', 'failed'}),
    'evidence_ready': frozenset({'diagnosed', 'uncertain', 'unsupported', 'failed'}),
    'diagnosed': frozenset({'action_planned', 'completed', 'partial', 'uncertain', 'unsupported', 'failed'}),
    'action_planned': frozenset({'waiting_for_consent', 'completed', 'partial', 'uncertain', 'unsupported', 'failed'}),
    'waiting_for_consent': frozenset({'running', 'action_planned', 'partial', 'uncertain', 'unsupported', 'failed'}),
    'running': frozenset({'completed', 'partial', 'uncertain', 'failed'}),
    'uncertain': frozenset({'evidence_planned', 'diagnosed', 'unsupported', 'failed'}),
    'completed': frozenset(),
    'partial': frozenset(),
    'unsupported': frozenset(),
    'failed': frozenset(),
}

TERMINAL = frozenset({'completed', 'partial', 'unsupported', 'failed'})

# 回合状态优先级（高 -> 低）。前 6 项按规格固定；后 6 项为本实现的明确补充：
# 已诊断/待动作/证据就绪/证据计划/已识别 属于「本轮仍在推进」，unsupported 兜底最低。
PRIORITY = (
    'failed', 'waiting_for_consent', 'running', 'uncertain', 'partial', 'completed',
    'diagnosed', 'action_planned', 'evidence_ready', 'evidence_planned', 'recognized',
    'unsupported',
)

FIELDS = ('id', 'goal', 'object', 'status', 'area', 'rule',
          'evidence_refs', 'action_plan_ref', 'needs', 'updated_turn')
LIST_FIELDS = ('evidence_refs', 'needs')
NULLABLE_STR = ('object', 'area', 'rule', 'action_plan_ref', 'updated_turn')


def legal_transition(source, target):
    """source -> target 是否合法。未知状态一律 False（不抛错，供调用方预判）。"""
    return source in TRANSITIONS and target in TRANSITIONS[source]


def is_terminal(status):
    return status in TERMINAL


def _need_str(value, field, nullable, non_empty=False):
    if value is None:
        if not nullable:
            raise ValueError('任务字段 %s 不接受 null' % field)
        return
    if not isinstance(value, str):
        raise ValueError('任务字段 %s 必须是字符串' % field)
    if non_empty and not value.strip():
        raise ValueError('任务字段 %s 不得为空' % field)


def _need_str_list(value, field):
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise ValueError('任务字段 %s 必须是字符串数组' % field)


class Task:
    """一个会话内的一项任务。每会话只维护一个 goal='undetermined' 的任务。"""

    def __init__(self, id, goal='undetermined', object=None, status='recognized',
                 area=None, rule=None, evidence_refs=None, action_plan_ref=None,
                 needs=None, updated_turn=None):
        # 先校验类型再拷贝：list('abc') 会把字符串拆成字符数组，必须 fail-closed 拒绝。
        _need_str_list(evidence_refs if evidence_refs is not None else [], 'evidence_refs')
        _need_str_list(needs if needs is not None else [], 'needs')
        self.id = id
        self.goal = goal
        self.object = object
        self.status = status
        self.area = area
        self.rule = rule
        self.evidence_refs = list(evidence_refs) if evidence_refs is not None else []
        self.action_plan_ref = action_plan_ref
        self.needs = list(needs) if needs is not None else []
        self.updated_turn = updated_turn
        self._validate()

    def _validate(self):
        _need_str(self.id, 'id', nullable=False, non_empty=True)
        _need_str(self.goal, 'goal', nullable=False, non_empty=True)
        _need_str(self.status, 'status', nullable=False)
        if self.status not in STATUSES:
            raise ValueError('未知任务状态: %r' % (self.status,))
        for field in NULLABLE_STR:
            _need_str(getattr(self, field), field, nullable=True)
        for field in LIST_FIELDS:
            _need_str_list(getattr(self, field), field)

    def to_dict(self):
        out = {}
        for field in FIELDS:
            value = getattr(self, field)
            out[field] = list(value) if field in LIST_FIELDS else value
        return out

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError('任务必须是 JSON 对象')
        unknown = set(data) - set(FIELDS)
        if unknown:
            raise ValueError('任务含未登记字段: %s' % ', '.join(sorted(str(key) for key in unknown)))
        missing = set(FIELDS) - set(data)
        if missing:
            raise ValueError('任务缺少字段: %s' % ', '.join(sorted(missing)))
        return cls(**{field: data[field] for field in FIELDS})

    def transition(self, target, updated_turn=None):
        """合法迁移；非法迁移抛 ValueError，原状态保持不变。"""
        if target not in STATUSES:
            raise ValueError('未知目标状态: %r' % (target,))
        if target not in TRANSITIONS[self.status]:
            raise ValueError('非法任务迁移: %s -> %s' % (self.status, target))
        self.status = target
        if updated_turn is not None:
            _need_str(updated_turn, 'updated_turn', nullable=False, non_empty=True)
            self.updated_turn = updated_turn
        return self

    def update(self, updated_turn=None, **fields):
        """只改非状态字段（同状态刷新）。改状态必须走 transition。"""
        if 'status' in fields:
            raise ValueError('update 不接受 status；请用 transition')
        if 'id' in fields:
            raise ValueError('update 不接受 id；任务标识不可变')
        unknown = set(fields) - set(FIELDS)
        if unknown:
            raise ValueError('任务含未登记字段: %s' % ', '.join(sorted(unknown)))
        for field, value in fields.items():
            if field in LIST_FIELDS:
                _need_str_list(value, field)
                setattr(self, field, list(value))
            elif field in NULLABLE_STR:
                _need_str(value, field, nullable=True)
                setattr(self, field, value)
            else:
                _need_str(value, field, nullable=False, non_empty=True)
                setattr(self, field, value)
        if updated_turn is not None:
            _need_str(updated_turn, 'updated_turn', nullable=False, non_empty=True)
            self.updated_turn = updated_turn
        return self


def derive_turn_status(tasks):
    """按 PRIORITY 判定本轮状态。空任务返回 'empty'；未知状态抛 ValueError。"""
    items = list(tasks) if tasks is not None else []
    if not items:
        return 'empty'
    present = set()
    for item in items:
        if isinstance(item, Task):
            status = item.status
        elif isinstance(item, dict):
            status = item.get('status')
        else:
            raise ValueError('任务必须是 Task 或对象')
        if status not in STATUSES:
            raise ValueError('未知任务状态: %r' % (status,))
        present.add(status)
    for status in PRIORITY:
        if status in present:
            return status
    raise ValueError('优先级表未覆盖状态: %s' % ', '.join(sorted(present)))
