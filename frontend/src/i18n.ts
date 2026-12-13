export type Lang = 'en' | 'zh';

export interface I18nDict {
  brandTitle: string;
  tabs: {
    validator: string;
    benchmarks: string;
    redaction: string;
    audit: string;
  };
  aria: {
    consoleViews: string;
    runtimeGuardrails: string;
    validationPipeline: string;
    contractPreset: string;
    executionMode: string;
    jsonPayloadInput: string;
    diagnosticTextInput: string;
    switchToLight: string;
    switchToDark: string;
    switchLang: string;
  };
  kpi: {
    p95Latency: string;
    headroom: string;
    headroomCap: string;
    thermalGuard: string;
    thermalSubNominal: string;
    thermalSubWarn: string;
    thermalSubTrip: string;
    redactionRecall: string;
    redactionSub: string;
  };
  validator: {
    colInputTitle: string;
    colInputMicro: string;
    colSpineTitle: string;
    colSpineMicro: string;
    colVerdictTitle: string;
    colVerdictMicro: string;
    modeCompare: string;
    modeHardened: string;
    modeBaseline: string;
    schemaDrawerTitle: string;
    validateNow: string;
    validating: string;
    healthySample: string;
    adversarialProbe: string;
    inspectSchema: string;
    hideSchema: string;
    presetUnavailable: string;
    ready: string;
    hardenedGate: string;
    upstreamBaseline: string;
    latency: string;
    nodes: string;
    depth: string;
    redacted: string;
    secretLeak: string;
    leakDetectedMasked: string;
    no: string;
    allRulesSatisfied: string;
    contractRejected: string;
    noHardenedResult: string;
    noBaselineDiagnostics: string;
    runCompareHint: string;
    guardrailMatrixTitle: string;
    matrixDraft7: string;
    matrixWideKey: string;
    matrixMalformed: string;
    matrixRejected: string;
    matrixFaster: string;
    matrixWithheld: string;
    walLedgerTitle: string;
    journal: string;
    sync: string;
    rss: string;
    walEmptySafe: string;
    walMaskedSummary: (count: number, classes: string) => string;
  };
  spine: {
    stage1: string;
    stage1CleanSub: string;
    stage1BlockedSub: string;
    stage2: string;
    stage2AdmittedSub: string;
    stage2RejectedSub: string;
    stage3: string;
    stage3PendingSub: string;
    stage4: string;
    stage4Sub: string;
    maskedUnit: string;
    provenanceVerified: string;
    provenanceDrift: string;
    provenanceUnavailable: string;
    benignPreserved: string;
  };
  redaction: {
    colInputTitle: string;
    colInputMicro: string;
    samplePill: string;
    advPreviewTitle: string;
    runRedactor: string;
    resetSample: string;
    loadAdvProbe: string;
    colOutputTitle: string;
    colOutputMicro: string;
    spansMasked: string;
    detectedSpansTitle: string;
    colSecretClass: string;
    colStart: string;
    colEnd: string;
    colReplacement: string;
    noSpansMatched: string;
    noRedactionResult: string;
    diffTitle: string;
    hardenedSafeDesc: string;
    baselineLeakDesc: string;
    coverageTitle: string;
    hitTag: string;
  };
  benchmarks: {
    title: string;
    subtitle: string;
    provenanceOk: string;
    unavailable: string;
    driftDetected: string;
    gatesFailed: string;
    colSuite: string;
    colHardened: string;
    colBaseline: string;
    colResult: string;
    rowTier1Suite: (cases: string | number) => string;
    rowTier1Wide: string;
    rowTier2Malformed: string;
    rowTier2Adv: string;
    rowTier3Redaction: string;
    crashesOrUnsafe: string;
    blocked: string;
    recall: string;
    leakDetected: string;
    noLeakDetected: string;
    benignFpr: string;
    driftNotice: string;
  };
  audit: {
    title: string;
    total: string;
    colRequest: string;
    colContract: string;
    colStatus: string;
    colTime: string;
    colMasked: string;
    empty: string;
    unavailable: string;
  };
}

export const DICT: Record<Lang, I18nDict> = {
  en: {
    brandTitle: 'Pi Schema Contract Gate',
    tabs: {
      validator: 'Validator',
      benchmarks: 'Benchmarks',
      redaction: 'Redaction',
      audit: 'Audit Log',
    },
    aria: {
      consoleViews: 'Console views',
      runtimeGuardrails: 'Runtime guardrails',
      validationPipeline: 'Validation pipeline',
      contractPreset: 'Contract preset',
      executionMode: 'Execution mode',
      jsonPayloadInput: 'JSON payload input',
      diagnosticTextInput: 'Diagnostic text to redact',
      switchToLight: 'Switch to light theme',
      switchToDark: 'Switch to dark theme',
      switchLang: 'Switch language to Chinese',
    },
    kpi: {
      p95Latency: 'P95 Latency',
      headroom: 'Pi 4B Headroom',
      headroomCap: '/ 4096 MB cap',
      thermalGuard: 'Thermal Guard',
      thermalSubNominal: 'NOMINAL · 80°C trip',
      thermalSubWarn: 'THROTTLED · 75°C warn',
      thermalSubTrip: 'TRIPPED · 80°C fail-closed',
      redactionRecall: 'Redaction Recall',
      redactionSub: '15/15 OOD · 0.0% FPR',
    },
    validator: {
      colInputTitle: 'Contract Input',
      colInputMicro: 'CONTRACT INPUT',
      colSpineTitle: '4-Stage Admission Gate Spine',
      colSpineMicro: 'ADMISSION SPINE',
      colVerdictTitle: 'Verification Verdict & Diff Ledger',
      colVerdictMicro: 'VERIFICATION VERDICT',
      modeCompare: 'Compare (Hardened vs Baseline)',
      modeHardened: 'Hardened Only',
      modeBaseline: 'Upstream Baseline Only',
      schemaDrawerTitle: 'Contract Schema (Draft-07)',
      validateNow: 'Validate Now',
      validating: 'Validating...',
      healthySample: 'Healthy Sample',
      adversarialProbe: 'Adversarial Probe',
      inspectSchema: 'Inspect Schema',
      hideSchema: 'Hide Schema',
      presetUnavailable: 'Contract presets are unavailable.',
      ready: 'Ready',
      hardenedGate: 'Hardened Gate',
      upstreamBaseline: 'Upstream Baseline',
      latency: 'Latency',
      nodes: 'Nodes',
      depth: 'Depth',
      redacted: 'Redacted',
      secretLeak: 'Secret Leak',
      leakDetectedMasked: 'Detected and masked',
      no: 'No',
      allRulesSatisfied: 'All contract rules satisfied.',
      contractRejected: 'Contract rejected.',
      noHardenedResult: 'No hardened result.',
      noBaselineDiagnostics: 'No baseline diagnostics.',
      runCompareHint: 'Run compare mode to inspect upstream.',
      guardrailMatrixTitle: 'Baseline-vs-Hardened Guardrail Matrix',
      matrixDraft7: 'Draft-07 Accuracy',
      matrixWideKey: 'Wide 220-Key Dispatch',
      matrixMalformed: 'Malformed JSON',
      matrixRejected: 'rejected',
      matrixFaster: 'faster',
      matrixWithheld: 'Metrics withheld until provenance passes 10/10 CI gates.',
      walLedgerTitle: 'Redaction & SQLite WAL Ledger',
      journal: 'Journal',
      sync: 'Sync',
      rss: 'RSS',
      walEmptySafe: '0 credential spans matched across 15 OOD classes — safe for audit persistence.',
      walMaskedSummary: (count, classes) =>
        `${count} credential span${count === 1 ? '' : 's'} masked before WAL write (${classes}).`,
    },
    spine: {
      stage1: '01 · Pickle Guard',
      stage1CleanSub: '0 binary opcodes',
      stage1BlockedSub: 'Binary opcode blocked',
      stage2: '02 · RFC-8259 Parser',
      stage2AdmittedSub: 'Strict UTF-8 · No dup keys',
      stage2RejectedSub: 'Malformed JSON rejected',
      stage3: '03 · Contract Engine',
      stage3PendingSub: 'Awaiting payload',
      stage4: '04 · OOD Redactor',
      stage4Sub: '15 classes scanned',
      maskedUnit: 'masked',
      provenanceVerified: 'PROVENANCE VERIFIED · 10/10 CI GATES',
      provenanceDrift: 'PROVENANCE DRIFT DETECTED',
      provenanceUnavailable: 'BENCHMARK PROVENANCE UNAVAILABLE',
      benignPreserved: 'BENIGN DECOYS PRESERVED · 18/18',
    },
    redaction: {
      colInputTitle: 'Adversarial Probe & Raw Diagnostic Input',
      colInputMicro: 'FORENSIC INPUT · 15-CLASS OOD',
      samplePill: 'Synthetic Worker Diagnostic + Adversarial Probe',
      advPreviewTitle: 'Adversarial Contract Payload (pi-telemetry-v1)',
      runRedactor: 'Run Redactor',
      resetSample: 'Reset Synthetic Sample',
      loadAdvProbe: 'Load Adversarial Probe',
      colOutputTitle: 'Redacted Output, Span Ledger & Baseline Leak Diff',
      colOutputMicro: 'SANITIZED OUTPUT & FORENSIC LEDGER',
      spansMasked: 'spans masked',
      detectedSpansTitle: 'Detected Credential Spans',
      colSecretClass: 'Secret Class',
      colStart: 'Start',
      colEnd: 'End',
      colReplacement: 'Replacement',
      noSpansMatched: 'No credential spans matched.',
      noRedactionResult: 'No redaction result.',
      diffTitle: 'Hardened Gate vs Upstream Baseline',
      hardenedSafeDesc: 'Diagnostic redacted before WAL write | Secret Leak: No',
      baselineLeakDesc: 'Secret Leak: Detected in raw exception',
      coverageTitle: '15-Class OOD Coverage',
      hitTag: 'hit',
    },
    benchmarks: {
      title: '3-Tier Sealed External Blind Benchmarks',
      subtitle: 'Pi 4B (4 GB RAM, Cortex-A72) CPU-only sealed dataset provenance',
      provenanceOk: 'PROVENANCE VERIFIED (10/10 GATES)',
      unavailable: 'UNAVAILABLE',
      driftDetected: 'DRIFT DETECTED',
      gatesFailed: 'GATES FAILED',
      colSuite: 'Suite / Metric',
      colHardened: 'Hardened Gate',
      colBaseline: 'Upstream Baseline',
      colResult: 'Result',
      rowTier1Suite: (cases) => `Tier 1 · JSON-Schema-Test-Suite (${cases} cases)`,
      rowTier1Wide: 'Tier 1 · Wide 220-Key O(1) Dispatch',
      rowTier2Malformed: 'Tier 2 · Malformed JSON',
      rowTier2Adv: 'Tier 2 · Adversarial probes',
      rowTier3Redaction: 'Tier 3 · 15-Class OOD Secret Redaction',
      crashesOrUnsafe: 'crashes or unsafe accepts',
      blocked: 'blocked',
      recall: 'recall',
      leakDetected: 'Leak detected',
      noLeakDetected: 'No leak detected',
      benignFpr: 'benign FPR',
      driftNotice: 'Source drift or gate failure detected — benchmark numbers are withheld fail-closed.',
    },
    audit: {
      title: 'SQLite WAL (synchronous=FULL) Audit Trail',
      total: 'Total',
      colRequest: 'Request',
      colContract: 'Contract',
      colStatus: 'Status',
      colTime: 'Time',
      colMasked: 'Masked',
      empty: 'No audit events recorded yet.',
      unavailable: 'Audit data unavailable.',
    },
  },
  zh: {
    brandTitle: 'Pi Schema 契约准入闸门',
    tabs: {
      validator: '契约校验',
      benchmarks: '基准评测',
      redaction: '凭证脱敏',
      audit: '审计日志',
    },
    aria: {
      consoleViews: '控制台视图',
      runtimeGuardrails: '运行时护栏指标',
      validationPipeline: '四级准入流水线',
      contractPreset: '契约预设',
      executionMode: '执行模式',
      jsonPayloadInput: 'JSON 载荷输入',
      diagnosticTextInput: '待脱敏诊断文本',
      switchToLight: '切换到浅色主题',
      switchToDark: '切换到深色主题',
      switchLang: '切换语言为英文',
    },
    kpi: {
      p95Latency: 'P95 延迟',
      headroom: 'Pi 4B 内存余量',
      headroomCap: '/ 4096 MB 上限',
      thermalGuard: '温控守卫',
      thermalSubNominal: '正常 · 80°C 熔断',
      thermalSubWarn: '降频警戒 · 75°C',
      thermalSubTrip: '熔断拦截 · 80°C',
      redactionRecall: '脱敏召回率',
      redactionSub: '15/15 OOD · 0.0% 误报',
    },
    validator: {
      colInputTitle: '契约输入工作台',
      colInputMicro: '契约输入 · JSON 载荷',
      colSpineTitle: '4 级准入闸门脊柱',
      colSpineMicro: '准入脊柱',
      colVerdictTitle: '校验裁决与差异账本',
      colVerdictMicro: '校验裁决',
      modeCompare: '双引擎对比（硬化 vs 基线）',
      modeHardened: '仅硬化引擎',
      modeBaseline: '仅上游基线',
      schemaDrawerTitle: '契约模式定义（Draft-07）',
      validateNow: '立即校验',
      validating: '校验中...',
      healthySample: '健康样例',
      adversarialProbe: '对抗探测',
      inspectSchema: '查看 Schema',
      hideSchema: '收起 Schema',
      presetUnavailable: '契约预设加载失败。',
      ready: '就绪',
      hardenedGate: '硬化闸门引擎',
      upstreamBaseline: '上游锁定基线',
      latency: '耗时',
      nodes: '节点数',
      depth: '嵌套深度',
      redacted: '脱敏数',
      secretLeak: '凭据泄露',
      leakDetectedMasked: '已检出并脱敏',
      no: '无',
      allRulesSatisfied: '全部契约规则均已满足。',
      contractRejected: '契约校验已拒绝。',
      noHardenedResult: '暂无硬化引擎结果。',
      noBaselineDiagnostics: '无基线诊断信息。',
      runCompareHint: '切换至双引擎对比以查看上游结果。',
      guardrailMatrixTitle: '基线 vs 硬化护栏矩阵',
      matrixDraft7: 'Draft-07 准确率',
      matrixWideKey: '220 宽键 O(1) 分派',
      matrixMalformed: '畸形 JSON 拒绝率',
      matrixRejected: '已拒绝',
      matrixFaster: '加速',
      matrixWithheld: '溯源未通过 10/10 CI 门禁，基准数据已失效闭合隐藏。',
      walLedgerTitle: '脱敏与 SQLite WAL 持久化账本',
      journal: '日志模式',
      sync: '同步级别',
      rss: '进程 RSS',
      walEmptySafe: '15 类 OOD 规则命中 0 处凭据跨度 — 可安全写入审计库。',
      walMaskedSummary: (count, classes) =>
        `写入 WAL 前已脱敏 ${count} 处凭据跨度（${classes}）。`,
    },
    spine: {
      stage1: '01 · 反 Pickle 守卫',
      stage1CleanSub: '0 个二进制操作码',
      stage1BlockedSub: '已拦截二进制操作码',
      stage2: '02 · RFC-8259 解析器',
      stage2AdmittedSub: '严格 UTF-8 · 禁止重复键',
      stage2RejectedSub: '畸形 JSON 已拒收',
      stage3: '03 · 契约校验引擎',
      stage3PendingSub: '等待输入载荷',
      stage4: '04 · OOD 凭据脱敏器',
      stage4Sub: '已扫描 15 类凭据',
      maskedUnit: '处脱敏',
      provenanceVerified: '溯源已验证 · 10/10 CI 门禁通过',
      provenanceDrift: '检测到源码漂移',
      provenanceUnavailable: '基准溯源暂不可用',
      benignPreserved: '良性诱饵零误杀 · 18/18 保留',
    },
    redaction: {
      colInputTitle: '对抗探测与原始诊断输入',
      colInputMicro: '取证输入 · 15 类 OOD',
      samplePill: '合成边缘诊断日志 + 对抗载荷',
      advPreviewTitle: '对抗契约载荷样本（pi-telemetry-v1）',
      runRedactor: '执行脱敏扫描',
      resetSample: '重置合成样本',
      loadAdvProbe: '载入对抗载荷',
      colOutputTitle: '脱敏输出、跨度账本与基线泄露对比',
      colOutputMicro: '脱敏净输出与取证账本',
      spansMasked: '处跨度已脱敏',
      detectedSpansTitle: '已检出凭据跨度明细',
      colSecretClass: '凭据类别',
      colStart: '起始',
      colEnd: '结束',
      colReplacement: '脱敏替换标记',
      noSpansMatched: '未命中任何凭据跨度。',
      noRedactionResult: '暂无脱敏结果。',
      diffTitle: '硬化闸门 vs 上游基线泄露对比',
      hardenedSafeDesc: '写入 WAL 前已完成脱敏 | 凭据泄露：无',
      baselineLeakDesc: '凭据泄露：原始异常堆栈直接暴露明文',
      coverageTitle: '15 类 OOD 凭据覆盖矩阵',
      hitTag: '命中',
    },
    benchmarks: {
      title: '三层密封外部盲测基准结果',
      subtitle: 'Pi 4B（4 GB RAM，Cortex-A72）纯 CPU 本地密封数据集溯源验证',
      provenanceOk: '溯源已验证（10/10 门禁通过）',
      unavailable: '暂不可用',
      driftDetected: '检测到漂移',
      gatesFailed: '门禁未通过',
      colSuite: '评测套件 / 指标',
      colHardened: '硬化闸门引擎',
      colBaseline: '上游锁定基线',
      colResult: '评测结论',
      rowTier1Suite: (cases) => `Tier 1 · JSON-Schema-Test-Suite（${cases} 用例）`,
      rowTier1Wide: 'Tier 1 · 220 宽键 O(1) 哈希分派',
      rowTier2Malformed: 'Tier 2 · 畸形 JSON 拒收',
      rowTier2Adv: 'Tier 2 · 对抗安全探测',
      rowTier3Redaction: 'Tier 3 · 15 类 OOD 凭据脱敏',
      crashesOrUnsafe: '次崩溃或不安全放行',
      blocked: '拦截率',
      recall: '召回率',
      leakDetected: '检出明文泄露',
      noLeakDetected: '未检出泄露',
      benignFpr: '良性误报率',
      driftNotice: '检测到源码漂移或门禁失败 — 基准数据已按失效闭合策略隐藏。',
    },
    audit: {
      title: 'SQLite WAL（synchronous=FULL）审计轨迹',
      total: '总事件数',
      colRequest: '请求 ID',
      colContract: '契约 ID',
      colStatus: '状态',
      colTime: '耗时',
      colMasked: '脱敏数',
      empty: '尚无审计记录。',
      unavailable: '审计数据暂不可用。',
    },
  },
};

export const ALL_OOD_CLASSES: readonly string[] = [
  'PEM_PRIVATE_KEY',
  'ANTHROPIC_API_KEY',
  'OPENAI_API_KEY',
  'GOOGLE_API_KEY',
  'GITHUB_PAT',
  'AWS_ACCESS_KEY',
  'SLACK_TOKEN',
  'STRIPE_KEY',
  'JWT_TOKEN',
  'DB_CONNECTION_URI',
  'SENDGRID_TWILIO_KEY',
  'HF_NPM_TOKEN',
  'AZURE_SAS_KEY',
  'HTTP_BEARER_CREDENTIAL',
  'BASIC_AUTH_HEADER',
];
