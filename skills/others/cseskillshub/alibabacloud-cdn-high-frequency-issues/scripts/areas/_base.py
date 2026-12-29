"""Cloud CLI transport: read-only retries, no implicit setup, masked output."""
import subprocess, json, shutil, time, re, os
import _child_env
TIMEOUT = 60
MAX_RETRIES = 3
BACKOFF_BASE_SECONDS = 1.5
RETRYABLE_ERROR_CODES = ('Throttling', 'ThrottlingUser', 'ServiceUnavailable', 'InternalError',
                         'RequestTimeout', 'SDK.ServerUnreachable', 'SDK.HttpError')
DENIAL_ERROR_CODES = ('NoPermission', 'ImplicitDeny', 'Forbidden.RAM')
from _version import build_user_agent, new_session_id
SESSION_ID = new_session_id()
UA = build_user_agent(SESSION_ID)
_SECRET_PATTERNS = (
    re.compile(r'(?i)(access\s*key\s*id|accesskeyid)(["\'\s]*[:=]["\'\s]*)(\S+)'),
    re.compile(r'(?i)(access\s*key\s*secret|accesskeysecret)(["\'\s]*[:=]["\'\s]*)(\S+)'),
    re.compile(r'(?i)(security\s*token|sessiontoken|securitytoken)(["\'\s]*[:=]["\'\s]*)(\S+)'),
    re.compile(r'(?i)(signature)(["\'\s]*[:=]["\'\s]*)(\S+)'),
    re.compile(r'(?i)(password|passwd|pwd)(["\'\s]*[:=]["\'\s]*)(\S+)'),
    re.compile(r'LTAI[A-Za-z0-9]{12,}'),
)
_PLUGIN_PROBED = set()


def _mask(text):
    t=text or ''
    def plain(x):
        for pat in _SECRET_PATTERNS:
            x=pat.sub(lambda m: (m.group(1)+m.group(2)+'[redacted]') if m.lastindex and m.lastindex>=3 else '[redacted]',x)
        return x
    def clean(x):
        if isinstance(x,list):return [clean(v) for v in x]
        if isinstance(x,dict):return {k:('[redacted]' if re.search(r'accesskey|securitytoken|sessiontoken|signature|password|ssIpri|sslpri',k.replace('_',''),re.I) else clean(v)) for k,v in x.items()}
        return plain(x) if isinstance(x,str) else x
    if t.lstrip().startswith(('{','[')):
        try:return json.dumps(clean(json.loads(t)),ensure_ascii=False)
        except ValueError:pass
    return plain(t)


def _err_code(blob):
    b = blob or ''
    m = re.search(r'"error_code"\s*:\s*"([^"]+)"', b) or re.search(r'(?:ErrorCode|Code)\s*:\s*([A-Za-z.]+)', b) or re.search(r'"Code"\s*:\s*"([^"]+)"', b)
    return m.group(1) if m else ''


def _retryable(code):
    return code in RETRYABLE_ERROR_CODES or code.startswith('Throttling')


# 本机凭证代理租约注入（可选）。凭证只经 _cred_client.lease_env 换取短期
# env 字典，合并进子进程环境；绝不打印 env、不落盘、不写 argv。显式配置的租约
# 失效时一律 fail-closed（IsolatedCredentialMissing），绝不回退 ambient 默认链。
# 隔离模式（CDN_SKILL_ISOLATED_CREDENTIALS=1）下 cli() 仅使用技能专用
# 租约（显式配置或跨进程发现），env 含 ALIBABA_CLOUD_IGNORE_PROFILE=TRUE 并剔除
# ambient 凭证变量，不传 --profile；专用凭证缺失/失效一律 fail-closed，绝不回退
# 默认 aliyun profile / ambient 默认凭证链。
# 双模式发现：技能专用租约在隔离与 ambient 两种模式下均优先——ambient 且
# 未显式 configure_broker 时也经 credential_isolation.active_lease 自动发现；
# 发现到租约即用隔离 env（同样不传 --profile），取 env 失败/unsupported 一律
# fail-closed；仅当无技能租约（isolated_no_lease）且无显式配置时才走 ambient
# 默认链（逐字不变）。隔离开关开启仍强制隔离语义，绝不回退默认链。
_BROKER = None
_PROFILE = None


def configure_profile(profile):
    """选择本机 aliyun CLI profile（只传 profile 名，不传密钥）。"""
    global _PROFILE
    if profile is None:
        _PROFILE = None
        return True
    if not isinstance(profile, str) or not profile.strip() \
            or any(ch.isspace() or ord(ch) < 32 for ch in profile):
        return False
    _PROFILE = profile.strip()
    return True


def clear_profile():
    global _PROFILE
    _PROFILE = None


def configure_broker(socket_dir, lease_id):
    """配置本机代理租约（仅内存句柄，不含密钥）。非法入参返回 False 不配置。"""
    global _BROKER
    if isinstance(socket_dir, str) and socket_dir \
            and isinstance(lease_id, str) and lease_id:
        _BROKER = {'socket_dir': socket_dir, 'lease_id': lease_id}
        return True
    return False


def clear_broker():
    """清除租约配置，恢复默认凭证链。"""
    global _BROKER
    _BROKER = None


def _configured_broker_run_kwargs():
    """显式配置的租约 -> ({'env': ...}, None) 或 ({}, 固定原因)。"""
    if _BROKER is None:
        return {}, 'broker_not_configured'
    try:
        import _cred_client
        env, reason = _cred_client.lease_env(_BROKER['socket_dir'], _BROKER['lease_id'])
    except Exception:
        return {}, 'broker_error'
    if not isinstance(env, dict) or not env:
        return {}, reason or 'bad_response'
    return {'env': _child_env.minimal_env(extra=env)}, None


def _broker_run_kwargs():
    """兼容内部调用：成功返回最小环境+租约 env；失败返回 {}，调用方必须 fail-closed。"""
    run_kwargs, _reason = _configured_broker_run_kwargs()
    return run_kwargs


def _isolation_enabled():
    """隔离开关（与 credential_isolation.ENV_SWITCH 同值；关闭时零行为变化）。"""
    return os.environ.get('CDN_SKILL_ISOLATED_CREDENTIALS') == '1'


def _isolated_run_kwargs():
    """隔离模式：仅技能专用租约 env -> (run_kwargs|None, 固定原因)。

    None 表示 fail-closed：不调用 aliyun、不回退默认链。env 由
    credential_isolation.isolated_env 合并（剔除 ambient 凭证/profile 变量、
    注入租约 env、置 ALIBABA_CLOUD_IGNORE_PROFILE=TRUE），不打印、不落盘。
    """
    try:
        import credential_isolation as ISO
        env, reason = ISO.isolated_env(configured=_BROKER)
    except Exception:
        return None, 'isolated_helper_unavailable'
    if not isinstance(env, dict) or not env:
        return None, reason or 'isolated_no_lease'
    return {'env': env}, None


def _isolated_missing_result(reason):
    """专用凭证缺失/失效 fail-closed 结果（与隔离分支同形；不调 aliyun、不回退默认链）。"""
    res = {'ok': False, 'err': 'isolated credential unavailable: %s' % reason,
           'out': '', 'code': 'IsolatedCredentialMissing'}
    try:
        import credential_isolation as ISO
        rendered = ISO.guidance_text('missing')
        if isinstance(rendered, dict) and rendered.get('text'):
            res['guidance'] = rendered['text']
    except Exception:
        pass
    return res


def cli(args):
    if not shutil.which('aliyun'):
        return {'ok': False, 'err': 'aliyun CLI not available', 'out': '', 'code': 'CliMissing'}
    retries = MAX_RETRIES if len(args)>1 and args[1].startswith(('describe-','list-','query-','get-')) else 0
    last = {'ok': False, 'err': 'no attempt', 'out': '', 'code': ''}
    isolated = _isolation_enabled()
    skill_lease_env = False
    if isolated:
        run_kwargs, iso_reason = _isolated_run_kwargs()
        if run_kwargs is None:
            # fail-closed：专用凭证缺失/过期/失效 -> 专用错误码 + 固定指引，不调用默认 AK。
            res = {'ok': False, 'err': 'isolated credential unavailable: %s' % iso_reason,
                   'out': '', 'code': 'IsolatedCredentialMissing'}
            try:
                import credential_isolation as ISO
                rendered = ISO.guidance_text('missing')
                if isinstance(rendered, dict) and rendered.get('text'):
                    res['guidance'] = rendered['text']
            except Exception:
                pass
            return res
    else:
        if _BROKER is not None:
            # 显式配置租约：只使用该租约；获取失败一律 fail-closed，绝不回退 ambient。
            run_kwargs, broker_reason = _configured_broker_run_kwargs()
            if 'env' not in run_kwargs:
                return _isolated_missing_result(
                    broker_reason or 'configured_lease_unavailable')
        else:
            # D：ambient 也自动发现技能专用租约（双模式生效）。
            try:
                import credential_isolation as ISO
                handle, reason = ISO.active_lease()
                if handle is not None:
                    env, why = ISO.isolated_env()
                    if not isinstance(env, dict) or not env:
                        return _isolated_missing_result(why or 'isolated_no_lease')
                    run_kwargs = {'env': env}
                    skill_lease_env = True
                elif reason == 'isolated_no_lease':
                    # 无技能租约：ambient 默认链逐字不变。
                    run_kwargs = _broker_run_kwargs()
                    if 'env' not in run_kwargs:
                        run_kwargs = {'env': _child_env.minimal_env(
                            include_alibaba_credentials=True)}
                else:
                    # unsupported / helper 不可用：fail-closed，同隔离分支。
                    return _isolated_missing_result(reason)
            except Exception:
                return _isolated_missing_result('isolated_helper_unavailable')
    for attempt in range(retries + 1):
        try:
            # 隔离模式不传 --profile：IGNORE_PROFILE=TRUE 已使 CLI 忽略配置文件，
            # 传任何 profile（含用户默认/其他 profile）都会破坏隔离。
            profile_args = ['--profile', _PROFILE] if (_PROFILE and not isolated and not skill_lease_env) else []
            p = subprocess.run(['aliyun'] + args + profile_args + ['--user-agent', UA], capture_output=True, text=True,
                               timeout=TIMEOUT, stdin=subprocess.DEVNULL, **run_kwargs)
            out, err = _mask(p.stdout.strip()), _mask(p.stderr.strip())
            if p.returncode == 0:
                return {'ok': True, 'err': err, 'out': out, 'code': ''}
            code = _err_code(out + ' ' + err)
            last = {'ok': False, 'err': err or out, 'out': out, 'code': code}
            if code in DENIAL_ERROR_CODES or not _retryable(code):
                return last  # 非瞬态：不重试
        except subprocess.TimeoutExpired:
            last = {'ok': False, 'err': 'timeout %ss' % TIMEOUT, 'out': '', 'code': 'RequestTimeout'}
        except Exception as e:
            last = {'ok': False, 'err': type(e).__name__, 'out': '', 'code': 'CliError'}
            return last
        if attempt < retries:
            time.sleep(BACKOFF_BASE_SECONDS * (2 ** attempt))
    return last


CREDENTIAL_MISSING_CODES = ('InvalidAccessKeyId.NotFound', 'SignatureDoesNotMatch',
                            'NoCredential', 'InvalidSecurityToken.Expired', 'MissingAccessKeyId')
# 隔离模式专用凭证缺失/过期/失效的专用错误码（credential_state -> missing）。
CREDENTIAL_MISSING_CODES = CREDENTIAL_MISSING_CODES + ('IsolatedCredentialMissing',)
# 对客安全提醒（统一格式中的限制/安全句；不再使用旧「风险告知:」内部头）。
CREDENTIAL_RISK = ('建议使用最小权限的 RAM 用户或临时凭证（STS）；密钥离开本机环境即视为泄露，'
                   '若已发送请立即禁用并重建。请勿在对话中发送密钥。')

# 内部 API 名 -> 对客核对入口（仅 areas/intel 渲染使用；不改判定与采集）。
_API_CUSTOMER = (
    ('DescribeDomainConfigs 防盗链', '在控制台域名配置页核对防盗链配置'),
    ('QueryResourcePackageInstances+账单', '资源包管理页与账单明细'),
    ('用DescribeDcdnL2Ips查询回源IP段加源站防火墙白名单', '通过官方回源 IP 段查询接口获取回源 IP 段，加入源站防火墙白名单'),
    ('DescribeCdnDomainDetail', '在控制台域名管理页核对'),
    ('DescribeDomainConfigs', '在控制台域名配置页核对'),
)


def customerize(text):
    """areas/intel 对客化：固定短语替换 + 内部 API 名转对客入口。"""
    import customer_report as CR
    out = CR.polish(text)
    for old, new in _API_CUSTOMER:
        out = out.replace(old, new)
    return out


def credential_reason(state):
    """凭证失败态 -> 一句对客原因（供统一卡片首行/嵌入句使用）。"""
    if state == 'cli-missing':
        return '本机凭证通道当前不可用，暂时无法读取您账号的数据。'
    if state == 'missing' and _isolation_enabled():
        return '本次核查所需的专用凭证缺失或已失效，暂时无法读取您账号的数据。'
    if state == 'denied':
        return '当前凭证权限不足，暂时无法读取您账号的数据。'
    if state == 'read-error':
        return '账号数据读取失败，暂时无法完成核查。'
    return '当前未配置有效凭证，暂时无法读取您账号的数据。'


def credential_state(res):
    code = res.get('code', '')
    err = res.get('err', '') or ''
    if res.get('ok'): return 'ok'
    if code in DENIAL_ERROR_CODES or re.search(r'NoPermission|ImplicitDeny|Forbidden[.]RAM|Forbidden[.]NoPermission',code+' '+err,re.I): return 'denied'
    if code=='CliMissing': return 'cli-missing'
    if code in CREDENTIAL_MISSING_CODES or re.search(r'(?:missing|invalid|not found|unable to find|expired|no) (?:valid )?(?:credential|access\s?key)|please run aliyun configure|credential.*(?:not configured|not found)',code+' '+err,re.I): return 'missing'
    if re.search(r'resolve credential|load configure failed|region can.?t be empty',err,re.I): return 'missing'
    return 'ok'


def credential_block(state):
    """凭证 fail-closed 对客卡片（统一格式）：原因 + 配置步骤 + 安全提醒 + 请您配置后重试。

    首行为「诊断结果：<一句对客原因>」，供 _outcomes.account_note 等提取嵌入句。
    隔离模式缺凭证仍只给技能专用终端重录指引，绝不引导默认凭证链（逻辑不变）。
    """
    import customer_report as CR
    reason = credential_reason(state)
    channel_steps = ['请按技能固定凭证指引，在本机通过安全弹窗完成只读凭证录入',
                     '如弹窗不可用，可在本机真实终端按单命令指引完成录入；请勿在对话中发送任何密钥或凭证']
    if state == 'cli-missing':
        steps = list(channel_steps)
        explain = '读取您账号的数据需要先在本机完成只读凭证录入。'
    elif state == 'denied':
        steps = list(channel_steps)
        explain = '当前凭证缺少所需的只读权限，请确认授权范围后重新录入。'
    elif state == 'missing' and _isolation_enabled():
        # 隔离模式缺凭证 -> 固定终端重录指引；绝不引导默认凭证链。
        steps = None
        try:
            import credential_isolation as ISO
            rendered = ISO.guidance_text('missing')
            raw_steps = rendered.get('steps') if isinstance(rendered, dict) else None
            if isinstance(raw_steps, list) and raw_steps:
                steps = []
                for step in raw_steps:
                    if isinstance(step, str):
                        steps.extend(customerize(line) for line in step.split('\n') if line.strip())
        except Exception:
            steps = None
        if not steps:
            steps = ['请在本机终端按技能指引重新录入专用凭证；本次核查仅使用您在本地终端录入的专用凭证']
        explain = '本次核查仅使用您在本地终端录入的专用凭证，不会读取您本机的其他凭证配置；需要重新录入后才能继续。'
    else:
        steps = list(channel_steps)
        explain = '读取您账号的数据需要先在本机完成凭证配置。'
    return CR.build(result=reason, reason=explain, action_verify=steps,
                    limits=CREDENTIAL_RISK,
                    next_step='请您完成上述配置后重试，我们再继续为您核查。')


def verdict(read_ok, intel):
    return 'probable' if intel else 'unverified'


def degraded(area, checks, extra_steps=None):
    """未能读取账号数据时的统一格式对客卡片（按行返回，兼容旧列表口径）。

    checks 为内部核查项描述（含 API 名），不直接对客；对客只给控制台自查入口。
    """
    import customer_report as CR
    pages = {
        'access-diagnosis': '域名状态、回源与缓存配置、状态码监控',
        'domain-cert-config': '域名接入与证书配置、鉴权/防盗链/IP 访问控制',
        'billing-quota': '资源包抵扣范围、配额与账单明细',
        'consult-compliance-log': '备案状态、日志与相关文档',
    }.get(area, '控制台对应页面')
    text = CR.build(
        result='暂时无法读取账号数据，未能确认具体原因。',
        reason='相关核查未能完成，目前无法确认根因，需要进一步核对。',
        action_verify=['您可在控制台自查：' + pages] + list(extra_steps or []),
        limits='本次未能读取账号数据，以上方向需您核对后才能确认。',
        next_step='请您在控制台按上述入口自查，或补充具体现象后重试。')
    return text.split('\n')


def intel_card(intel, read_ok=False, checked_label=None, attempted=True, next_step=None):
    """症状 -> 高频根因 intel 的统一格式对客卡片（概率性方向，不伪造证据）。

    attempted=False 表示该链路本就不读账号（如规则咨询），不写「未能读取」限制。
    """
    import customer_report as CR
    cause, action, verify = intel
    body = cause.split(':', 1)[-1].strip() if ':' in cause.split('，')[0][:14] else cause
    body = customerize(body)
    if body and body[-1] not in '。？！':
        body += '。'
    steps = [customerize(action)]
    if verify:
        steps.append('完成后核对：' + customerize(verify))
    return CR.build(
        result=body,
        checked=checked_label if read_ok else None,
        reason='这是该类症状的常见原因方向，尚未经您的账号数据核实，请按下方步骤确认后判断。',
        action_verify=steps,
        limits=None if (read_ok or not attempted) else '本次未能读取账号数据，该方向需您自行核对确认。',
        next_step=next_step or '请您按上述步骤核对后复测；如仍异常，请补充具体现象与发生时间。')


def selftest():
    assert _mask('AccessKeyId=example-access-key-placeholder secret=abc') \
        .find('example-access-key-placeholder') == -1
    assert _err_code('{"error_code":"InvalidDomain.NotFound"}') == 'InvalidDomain.NotFound'
    assert _err_code('Code: ThrottlingUser') == 'ThrottlingUser'
    assert _retryable('ThrottlingUser') and _retryable('SDK.HttpError')
    assert not _retryable('InvalidDomain.NotFound') and not _retryable('NoPermission')
    return True


if __name__ == '__main__':
    print('selftest:', selftest())
