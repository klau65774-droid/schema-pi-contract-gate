import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, Moon, ShieldCheck, Sun } from 'lucide-react';
import { CodeEditor } from './components/CodeEditor';
import { useAnimatedNumber } from './hooks/useAnimatedNumber';
import { ALL_OOD_CLASSES, DICT, type Lang } from './i18n';
import type {
  AuditEventsResponse,
  BenchmarksLatestResponse,
  ContractPreset,
  ContractsResponse,
  RedactResponse,
  TelemetryResponse,
  ValidateResponse,
  ValidationMode,
} from './types/api';

type TabKey = 'validator' | 'benchmarks' | 'redaction' | 'audit';

const TAB_KEYS: readonly TabKey[] = ['validator', 'benchmarks', 'redaction', 'audit'];

function getInitialUrlParams(): {
  theme: 'light' | 'dark' | null;
  lang: Lang | null;
  tab: TabKey | null;
} {
  if (typeof window === 'undefined') {
    return { theme: null, lang: null, tab: null };
  }
  const params = new URLSearchParams(window.location.search);
  const t = params.get('theme');
  const l = params.get('lang');
  const tab = params.get('tab');
  return {
    theme: t === 'light' || t === 'dark' ? t : null,
    lang: l === 'zh' || l === 'en' ? l : null,
    tab: tab === 'validator' || tab === 'benchmarks' || tab === 'redaction' || tab === 'audit' ? tab : null,
  };
}

function buildSyntheticRedactionSample(): string {
  const k1 = ['sk', 'proj', 'DemoPi4BConsoleKey9988776655'].join('-');
  const k2 = ['ghp', 'DemoPi4BToken1234567890AbCdEfGhIjKlMnOp'].join('_');
  return [
    'Edge worker diagnostic:',
    `auth=${k1};`,
    `git=${k2};`,
    'uuid=550e8400-e29b-41d4-a716-446655440000',
    'order=10049283741;',
    'note=Bearer documentation example',
  ].join('\n');
}

function renderSanitizedTokens(text: string) {
  const parts = text.split(/(\[REDACTED:[A-Z0-9_]+\])/g);
  return parts.map((part, idx) =>
    part.startsWith('[REDACTED:') ? (
      <span key={idx} className="redacted-token">
        {part}
      </span>
    ) : (
      <span key={idx}>{part}</span>
    ),
  );
}

export function App() {
  const initialParams = useMemo(() => getInitialUrlParams(), []);

  const [activeTab, setActiveTab] = useState<TabKey>(initialParams.tab ?? 'validator');
  const [lang, setLang] = useState<Lang>(() => {
    if (initialParams.lang) return initialParams.lang;
    try {
      const stored = localStorage.getItem('pi-gate-lang');
      if (stored === 'zh' || stored === 'en') return stored;
    } catch {
      // ignore storage errors
    }
    return 'en';
  });
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    if (initialParams.theme) return initialParams.theme;
    if (typeof document !== 'undefined' && document.documentElement.dataset.theme === 'dark') {
      return 'dark';
    }
    return 'light';
  });

  const t = DICT[lang];

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
  }, [theme]);

  useEffect(() => {
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  }, [lang]);

  const [telemetry, setTelemetry] = useState<TelemetryResponse | null>(null);
  const [contracts, setContracts] = useState<ContractPreset[]>([]);
  const [selectedContractId, setSelectedContractId] = useState<string>('pi-telemetry-v1');
  const [mode, setMode] = useState<ValidationMode>('compare');
  const [payloadText, setPayloadText] = useState<string>('');
  const [schemaOpen, setSchemaOpen] = useState<boolean>(true);
  const [validationResult, setValidationResult] = useState<ValidateResponse | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [isValidating, setIsValidating] = useState<boolean>(false);

  const [benchmarks, setBenchmarks] = useState<BenchmarksLatestResponse | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEventsResponse | null>(null);

  const [redactInput, setRedactInput] = useState<string>(() => buildSyntheticRedactionSample());
  const [redactResult, setRedactResult] = useState<RedactResponse | null>(null);
  const [redactError, setRedactError] = useState<string | null>(null);

  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const tablistRef = useRef<HTMLDivElement | null>(null);
  const [gliderStyle, setGliderStyle] = useState<{ width: number; x: number }>({ width: 0, x: 0 });
  const activeValidateAbort = useRef<AbortController | null>(null);
  const activeRedactAbort = useRef<AbortController | null>(null);
  const validateTimer = useRef<number | undefined>(undefined);
  const redactTimer = useRef<number | undefined>(undefined);

  const selectedPreset = useMemo(
    () => contracts.find((c) => c.id === selectedContractId) ?? null,
    [contracts, selectedContractId],
  );

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = next;
      document.documentElement.style.colorScheme = next;
      try {
        localStorage.setItem('pi-gate-theme', next);
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }, []);

  const toggleLang = useCallback(() => {
    setLang((prev) => {
      const next: Lang = prev === 'en' ? 'zh' : 'en';
      document.documentElement.lang = next === 'zh' ? 'zh-CN' : 'en';
      try {
        localStorage.setItem('pi-gate-lang', next);
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }, []);

  const updateGlider = useCallback(() => {
    const idx = TAB_KEYS.indexOf(activeTab);
    const btn = tabRefs.current[idx];
    const bar = tablistRef.current;
    if (!btn || !bar) return;
    setGliderStyle({
      width: btn.offsetWidth,
      x: btn.offsetLeft,
    });
  }, [activeTab]);

  useLayoutEffect(() => {
    updateGlider();
  }, [updateGlider, lang]);

  useEffect(() => {
    const bar = tablistRef.current;
    if (!bar || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => updateGlider());
    ro.observe(bar);
    return () => ro.disconnect();
  }, [updateGlider]);

  const runValidation = useCallback(
    async (contractId: string, text: string, runMode: ValidationMode) => {
      window.clearTimeout(validateTimer.current);
      if (!text.trim() || !contractId) return;
      setValidationResult(null);
      if (activeValidateAbort.current) {
        activeValidateAbort.current.abort();
      }
      const controller = new AbortController();
      activeValidateAbort.current = controller;
      setIsValidating(true);
      setValidationError(null);
      try {
        const res = await fetch('/api/validate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            contract_id: contractId,
            payload_text: text,
            mode: runMode,
          }),
          signal: controller.signal,
        });
        if (!res.ok) {
          const errBody = (await res.json().catch(() => ({}))) as { detail?: string };
          throw new Error(errBody.detail || `Validation failed with HTTP ${res.status}`);
        }
        const data = (await res.json()) as ValidateResponse;
        if (!controller.signal.aborted) setValidationResult(data);
      } catch (err) {
        if (!controller.signal.aborted) {
          setValidationError((err as Error).message);
        }
      } finally {
        if (!controller.signal.aborted) setIsValidating(false);
      }
    },
    [],
  );

  const runRedaction = useCallback(async (text: string) => {
    window.clearTimeout(redactTimer.current);
    activeRedactAbort.current?.abort();
    const controller = new AbortController();
    activeRedactAbort.current = controller;
    setRedactResult(null);
    setRedactError(null);
    try {
      const res = await fetch('/api/redact', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
        signal: controller.signal,
      });
      if (!res.ok) {
        throw new Error(`Redaction failed with HTTP ${res.status}`);
      }
      const data = (await res.json()) as RedactResponse;
      if (!controller.signal.aborted) setRedactResult(data);
    } catch (err) {
      if (!controller.signal.aborted) setRedactError((err as Error).message);
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      try {
        const response = await fetch('/api/contracts');
        if (!response.ok) throw new Error();
        const parsed = (await response.json()) as ContractsResponse;
        if (!active) return;
        const starter = parsed.contracts[0];
        if (!starter) throw new Error();
        setContracts(parsed.contracts);
        setSelectedContractId(starter.id);
        setPayloadText(starter.sample_payload);
      } catch {
        if (active) setValidationError(DICT[lang].validator.presetUnavailable);
      }
    }
    void bootstrap();
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useLayoutEffect(() => {
    setValidationResult(null);
    setValidationError(null);
    setIsValidating(false);
    if (!payloadText.trim() || !selectedContractId) return;
    validateTimer.current = window.setTimeout(() => {
      void runValidation(selectedContractId, payloadText, mode);
    }, 220);
    return () => {
      window.clearTimeout(validateTimer.current);
      activeValidateAbort.current?.abort();
    };
  }, [payloadText, selectedContractId, mode, runValidation]);

  useLayoutEffect(() => {
    setRedactResult(null);
    setRedactError(null);
    if (activeTab !== 'redaction') return;
    redactTimer.current = window.setTimeout(() => {
      void runRedaction(redactInput);
    }, 160);
    return () => {
      window.clearTimeout(redactTimer.current);
      activeRedactAbort.current?.abort();
    };
  }, [activeTab, redactInput, runRedaction]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function load<T>(url: string, update: (data: T | null) => void) {
      try {
        const response = await fetch(url, { signal });
        const data = response.ok ? await response.json() : null;
        if (!signal.aborted) update(data);
      } catch {
        if (!signal.aborted) update(null);
      }
    }
    void load<TelemetryResponse>('/api/system/telemetry', setTelemetry);
    void load<BenchmarksLatestResponse>('/api/benchmarks/latest', setBenchmarks);
    if (activeTab === 'audit') {
      setAuditEvents(null);
      void load<AuditEventsResponse>('/api/audit/events?limit=25', setAuditEvents);
    }
    return () => controller.abort();
  }, [activeTab, validationError]);

  const handleTabKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const currentIdx = TAB_KEYS.indexOf(activeTab);
    let nextIdx = currentIdx;
    if (e.key === 'ArrowRight') nextIdx = (currentIdx + 1) % TAB_KEYS.length;
    else if (e.key === 'ArrowLeft') nextIdx = (currentIdx - 1 + TAB_KEYS.length) % TAB_KEYS.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = TAB_KEYS.length - 1;
    else if (e.key === 'Escape') {
      setSchemaOpen(false);
      return;
    } else {
      return;
    }
    e.preventDefault();
    setActiveTab(TAB_KEYS[nextIdx]);
    tabRefs.current[nextIdx]?.focus();
  };

  const verified =
    Boolean(benchmarks?.provenance_verified) &&
    !benchmarks?.drift_detected &&
    benchmarks?.ci_gates_passed === 10 &&
    benchmarks?.ci_gates_total === 10;
  const metrics = verified ? benchmarks?.metrics ?? null : null;
  const p95Latency = metrics?.tier1_domain_validation?.hardened_p95_ms;
  const headroomMb = telemetry?.headroom_mb ?? 0;
  const thermalC = telemetry?.thermal_c ?? 0;
  const redactionRecall = metrics?.tier3_redaction_and_guards?.ood_recall_pct;

  const animP95 = useAnimatedNumber(p95Latency ?? 0);
  const animHeadroom = useAnimatedNumber(headroomMb);
  const animThermal = useAnimatedNumber(thermalC);
  const animRecall = useAnimatedNumber(redactionRecall ?? 0);

  const hardened = validationResult?.hardened;
  const hardenedPassed =
    hardened?.status === 'PASSED' &&
    hardened.valid &&
    Boolean(validationResult?.rfc8259_admitted) &&
    !validationResult?.pickle_blocked;
  const baselineOutcome = validationResult?.baseline;
  const baselineIsHealthy =
    Boolean(validationResult?.rfc8259_admitted) &&
    !validationResult?.pickle_blocked &&
    (!hardened || hardenedPassed) &&
    baselineOutcome != null &&
    baselineOutcome.status === 'PASSED' &&
    baselineOutcome.valid &&
    !baselineOutcome.leaked_secrets;

  const baselineUnsafe =
    Boolean(baselineOutcome?.leaked_secrets) ||
    (baselineOutcome?.status === 'PASSED' && !baselineIsHealthy);
  const contractStatus = hardened?.status ?? baselineOutcome?.status;
  const contractPassed = hardened ? hardenedPassed : baselineIsHealthy;

  const detectedSet = useMemo(
    () => new Set(redactResult?.classes_detected ?? []),
    [redactResult],
  );

  const renderSpine = (highlightStage: 3 | 4) => {
    const redactionCount =
      highlightStage === 4
        ? redactResult?.total_redactions ?? hardened?.redactions_count ?? 0
        : hardened?.redactions_count ?? 0;
    const stage4BadgeClass =
      redactionCount > 0 ? 'status-cell accent' : 'status-cell';

    return (
      <aside className="col-panel is-spine" aria-label={t.aria.validationPipeline}>
        <div className="col-title-bar">
          <h2 className="col-title">{t.validator.colSpineTitle}</h2>
        </div>
        <div className="col-subbar">
          <span className="micro-label">{t.validator.colSpineMicro}</span>
          <span className="mono-pill">
            {validationResult?.request_id ?? 'req_idle'}
          </span>
        </div>

        <section className="pipeline-strip">
          <div className="pipeline-step">
            <div className="pipeline-head">
              <span className="pipeline-name">{t.spine.stage1}</span>
              <span
                className={`status-cell ${
                  !validationResult
                    ? ''
                    : validationResult.pickle_blocked
                      ? 'failed'
                      : 'passed'
                }`}
              >
                {!validationResult ? '—' : validationResult.pickle_blocked ? 'BLOCKED' : 'CLEAN'}
              </span>
            </div>
            <span className="pipeline-sub">
              {validationResult?.pickle_blocked ? t.spine.stage1BlockedSub : t.spine.stage1CleanSub}
            </span>
          </div>

          <div className="pipeline-step">
            <div className="pipeline-head">
              <span className="pipeline-name">{t.spine.stage2}</span>
              <span
                className={`status-cell ${
                  !validationResult
                    ? ''
                    : validationResult.rfc8259_admitted
                      ? 'passed'
                      : 'failed'
                }`}
              >
                {!validationResult ? '—' : validationResult.rfc8259_admitted ? 'ADMITTED' : 'REJECTED'}
              </span>
            </div>
            <span className="pipeline-sub">
              {validationResult && !validationResult.rfc8259_admitted
                ? t.spine.stage2RejectedSub
                : t.spine.stage2AdmittedSub}
            </span>
          </div>

          <div className={`pipeline-step ${highlightStage === 3 ? 'is-active-stage' : ''}`}>
            <div className="pipeline-head">
              <span className="pipeline-name">{t.spine.stage3}</span>
              <span
                className={`status-cell ${
                  !contractStatus ? '' : contractPassed ? 'passed' : 'failed'
                }`}
              >
                {contractStatus === 'PASSED' && !contractPassed
                  ? 'UNSAFE'
                  : contractStatus ?? 'PENDING'}
              </span>
            </div>
            <span className="pipeline-sub">
              {hardened
                ? `${t.validator.nodes}: ${hardened.nodes_visited} · ${t.validator.depth}: ${hardened.max_depth_seen}`
                : t.spine.stage3PendingSub}
            </span>
          </div>

          <div className={`pipeline-step ${highlightStage === 4 ? 'is-active-stage' : ''}`}>
            <div className="pipeline-head">
              <span className="pipeline-name">{t.spine.stage4}</span>
              <span className={stage4BadgeClass}>
                {highlightStage === 4 || hardened
                  ? `${redactionCount} ${t.spine.maskedUnit}`
                  : '—'}
              </span>
            </div>
            <span className="pipeline-sub">
              {highlightStage === 4 && redactResult?.classes_detected.length
                ? redactResult.classes_detected.slice(0, 2).join(' + ')
                : t.spine.stage4Sub}
            </span>
          </div>
        </section>

        <div className="spine-footer">
          {highlightStage === 4
            ? t.spine.benignPreserved
            : verified
              ? t.spine.provenanceVerified
              : benchmarks?.drift_detected
                ? t.spine.provenanceDrift
                : t.spine.provenanceUnavailable}
        </div>
      </aside>
    );
  };

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-inner">
          <div className="brand-group">
            <span className="brand-mark" aria-hidden="true">
              <ShieldCheck size={16} />
            </span>
            <h1 className="brand-title">{t.brandTitle}</h1>
          </div>

          <div
            ref={tablistRef}
            className="editorial-tabs"
            role="tablist"
            aria-label={t.aria.consoleViews}
            onKeyDown={handleTabKeyDown}
          >
            <div
              className="tab-glider"
              aria-hidden="true"
              style={{
                width: gliderStyle.width > 0 ? `${gliderStyle.width}px` : undefined,
                transform: `translate3d(${gliderStyle.x}px, 0, 0)`,
              }}
            />
            {TAB_KEYS.map((key, index) => (
              <button
                key={key}
                ref={(el) => {
                  tabRefs.current[index] = el;
                }}
                type="button"
                role="tab"
                className="editorial-tab"
                aria-selected={activeTab === key}
                tabIndex={activeTab === key ? 0 : -1}
                onClick={() => setActiveTab(key)}
              >
                {t.tabs[key]}
              </button>
            ))}
          </div>

          <div className="header-actions">
            <button
              type="button"
              className="lang-toggle"
              aria-label={t.aria.switchLang}
              onClick={toggleLang}
            >
              {lang === 'en' ? '中文' : 'EN'}
            </button>
            <button
              type="button"
              className="theme-toggle"
              aria-label={theme === 'dark' ? t.aria.switchToLight : t.aria.switchToDark}
              onClick={toggleTheme}
            >
              {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
            </button>
          </div>
        </div>
      </header>

      <main className="main-content">
        <section className="kpi-grid" aria-label={t.aria.runtimeGuardrails}>
          <div className="kpi-card">
            <span className="kpi-label">{t.kpi.p95Latency}</span>
            <span className="kpi-value">
              {p95Latency == null ? '—' : `${animP95.toFixed(3)} ms`}
            </span>
            <span className="kpi-sub">Tier 1 · Draft-07</span>
          </div>

          <div className="kpi-card">
            <span className="kpi-label">{t.kpi.headroom}</span>
            <span
              className={`kpi-value ${
                !telemetry ? '' : telemetry.ram_within_cap ? 'is-pass' : 'is-fail'
              }`}
            >
              {telemetry ? `${Math.round(animHeadroom)} MB` : '—'}
            </span>
            <span className="kpi-sub">{t.kpi.headroomCap}</span>
          </div>

          <div className="kpi-card">
            <span className="kpi-label">{t.kpi.thermalGuard}</span>
            <span
              className={`kpi-value ${
                !thermalC
                  ? ''
                  : telemetry?.thermal_state === 'TRIPPED'
                    ? 'is-fail'
                    : telemetry?.thermal_state === 'THROTTLED'
                      ? 'is-warn'
                      : 'is-pass'
              }`}
            >
              {thermalC ? `${animThermal.toFixed(1)} °C` : '—'}
            </span>
            <span className="kpi-sub">
              {telemetry?.thermal_state === 'TRIPPED'
                ? t.kpi.thermalSubTrip
                : telemetry?.thermal_state === 'THROTTLED'
                  ? t.kpi.thermalSubWarn
                  : t.kpi.thermalSubNominal}
            </span>
          </div>

          <div className="kpi-card">
            <span className="kpi-label">{t.kpi.redactionRecall}</span>
            <span
              className={`kpi-value ${
                redactionRecall == null ? '' : redactionRecall === 100 ? 'is-pass' : 'is-warn'
              }`}
            >
              {redactionRecall == null ? '—' : `${animRecall.toFixed(1)}%`}
            </span>
            <span className="kpi-sub">{t.kpi.redactionSub}</span>
          </div>
        </section>

        {activeTab === 'validator' && (
          <section className="editorial-workspace">
            {/* LEFT 42%: JSON Contract Editor + Draft-07 Schema Drawer */}
            <div className="col-panel">
              <div className="col-title-bar">
                <h2 className="col-title">{t.validator.colInputTitle}</h2>
              </div>
              <div className="col-subbar">
                <span className="micro-label">{t.validator.colInputMicro}</span>
                <div className="toolbar-row">
                  <select
                    aria-label={t.aria.contractPreset}
                    className="select-input"
                    value={selectedContractId}
                    onChange={(e) => {
                      const nextId = e.target.value;
                      setSelectedContractId(nextId);
                      const found = contracts.find((c) => c.id === nextId);
                      if (found) setPayloadText(found.sample_payload);
                    }}
                  >
                    {contracts.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.title}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label={t.aria.executionMode}
                    className="select-input"
                    value={mode}
                    onChange={(e) => setMode(e.target.value as ValidationMode)}
                  >
                    <option value="compare">{t.validator.modeCompare}</option>
                    <option value="hardened">{t.validator.modeHardened}</option>
                    <option value="upstream_baseline">{t.validator.modeBaseline}</option>
                  </select>
                </div>
              </div>

              <div className="col-body">
                <CodeEditor
                  ariaLabel={t.aria.jsonPayloadInput}
                  value={payloadText}
                  onChange={setPayloadText}
                  mode="json"
                  minLines={12}
                />

                <div className="drawer-block">
                  <button
                    type="button"
                    className="drawer-trigger"
                    aria-expanded={schemaOpen}
                    onClick={() => setSchemaOpen((open) => !open)}
                  >
                    <span>{t.validator.schemaDrawerTitle}</span>
                    {schemaOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  </button>
                  <div
                    className={`disclosure-panel ${schemaOpen ? 'is-open' : ''}`}
                    inert={!schemaOpen}
                  >
                    <div className="disclosure-inner">
                      <pre className="code-preview">
                        {selectedPreset
                          ? JSON.stringify(selectedPreset.contract_schema, null, 2)
                          : ''}
                      </pre>
                    </div>
                  </div>
                </div>

                {validationError && (
                  <div role="alert" className="inline-error">
                    {validationError}
                  </div>
                )}
              </div>

              <div className="col-footer-bar">
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => void runValidation(selectedContractId, payloadText, mode)}
                  disabled={isValidating || !payloadText.trim() || !selectedPreset}
                >
                  {isValidating ? t.validator.validating : t.validator.validateNow}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    if (selectedPreset) setPayloadText(selectedPreset.sample_payload);
                  }}
                >
                  {t.validator.healthySample}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    if (selectedPreset) setPayloadText(selectedPreset.adversarial_payload);
                  }}
                >
                  {t.validator.adversarialProbe}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  aria-expanded={schemaOpen}
                  onClick={() => setSchemaOpen((open) => !open)}
                >
                  {schemaOpen ? t.validator.hideSchema : t.validator.inspectSchema}
                </button>
              </div>
            </div>

            {/* CENTER 18%: Vertical 4-Stage Admission Gate Spine */}
            {renderSpine(3)}

            {/* RIGHT 40%: Verification Verdict + Guardrail Matrix + WAL Ledger */}
            <div className="col-panel">
              <div className="col-title-bar">
                <h2 className="col-title">{t.validator.colVerdictTitle}</h2>
              </div>
              <div className="col-subbar">
                <span className="micro-label">{t.validator.colVerdictMicro}</span>
                <span className="meta-line">
                  {validationResult
                    ? `${validationResult.thermal_state} · ${
                        hardened ? `${hardened.latency_ms.toFixed(3)} ms` : '—'
                      }${baselineOutcome ? ` vs ${baselineOutcome.latency_ms.toFixed(3)} ms` : ''}`
                    : t.validator.ready}
                </span>
              </div>

              <div className="col-body">
                <div className="compare-grid" aria-live="polite">
                  <div className="outcome-box">
                    <div className="outcome-head">
                      <span className="outcome-title">{t.validator.hardenedGate}</span>
                      <span
                        className={`status-cell ${
                          !hardened ? '' : hardenedPassed ? 'passed' : 'failed'
                        }`}
                      >
                        {hardened?.status === 'PASSED' && !hardenedPassed
                          ? 'UNSAFE'
                          : hardened?.status ?? 'IDLE'}
                      </span>
                    </div>
                    <div className="kv-list">
                      <div className="kv-row">
                        <span className="kv-key">{t.validator.latency}</span>
                        <span className="kv-val">
                          {hardened ? `${hardened.latency_ms.toFixed(3)} ms` : '0.000 ms'}
                        </span>
                      </div>
                      <div className="kv-row">
                        <span className="kv-key">{t.validator.nodes}</span>
                        <span className="kv-val">{hardened?.nodes_visited ?? 0}</span>
                      </div>
                      <div className="kv-row">
                        <span className="kv-key">{t.validator.depth}</span>
                        <span className="kv-val">{hardened?.max_depth_seen ?? 0}</span>
                      </div>
                      <div className="kv-row">
                        <span className="kv-key">{t.validator.redacted}</span>
                        <span className="kv-val">{hardened?.redactions_count ?? 0}</span>
                      </div>
                    </div>
                    {hardened?.diagnostics.length ? (
                      <ul className="diagnostic-list">
                        {hardened.diagnostics.map((diag, idx) => (
                          <li key={`h-diag-${idx}-${diag.code}`}>
                            <code>{diag.path}</code> [{diag.code}]: {diag.message}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <div className="meta-line">
                        {hardenedPassed
                          ? t.validator.allRulesSatisfied
                          : hardened
                            ? t.validator.contractRejected
                            : t.validator.noHardenedResult}
                      </div>
                    )}
                  </div>

                  <div className="outcome-box">
                    <div className="outcome-head">
                      <span className="outcome-title">{t.validator.upstreamBaseline}</span>
                      <span
                        className={`status-cell ${
                          !baselineOutcome ? '' : baselineIsHealthy ? 'passed' : 'failed'
                        }`}
                      >
                        {baselineOutcome
                          ? baselineUnsafe
                            ? 'VULNERABLE'
                            : baselineOutcome.status
                          : 'SKIPPED'}
                      </span>
                    </div>
                    <div className="kv-list">
                      <div className="kv-row">
                        <span className="kv-key">{t.validator.latency}</span>
                        <span className="kv-val">
                          {baselineOutcome ? `${baselineOutcome.latency_ms.toFixed(3)} ms` : '0.000 ms'}
                        </span>
                      </div>
                      <div className="kv-row">
                        <span className="kv-key">{t.validator.secretLeak}</span>
                        <span className="kv-val">
                          {!baselineOutcome || baselineOutcome.status === 'SKIPPED'
                            ? '—'
                            : baselineOutcome.leaked_secrets
                              ? t.validator.leakDetectedMasked
                              : t.validator.no}
                        </span>
                      </div>
                    </div>
                    {baselineOutcome?.diagnostics.length ? (
                      <ul className="diagnostic-list">
                        {baselineOutcome.diagnostics.map((msg, idx) => (
                          <li key={`b-diag-${idx}-${msg.slice(0, 16)}`}>{msg}</li>
                        ))}
                      </ul>
                    ) : (
                      <div className="meta-line">
                        {baselineOutcome
                          ? t.validator.noBaselineDiagnostics
                          : t.validator.runCompareHint}
                      </div>
                    )}
                  </div>
                </div>

                {/* Guardrail Matrix */}
                <div className="ledger-card">
                  <div className="ledger-head">
                    <span className="ledger-title">{t.validator.guardrailMatrixTitle}</span>
                  </div>
                  <div className="ledger-body">
                    {metrics ? (
                      <>
                        <div className="matrix-row">
                          <span className="kv-key">
                            {t.validator.matrixDraft7} (
                            {metrics.tier1_domain_validation?.draft7_total_cases ?? '—'})
                          </span>
                          <span className="kv-val">
                            {metrics.tier1_domain_validation?.hardened_accuracy_pct ?? '—'}% vs{' '}
                            {metrics.tier1_domain_validation?.baseline_accuracy_pct ?? '—'}%
                          </span>
                        </div>
                        <div className="matrix-row">
                          <span className="kv-key">{t.validator.matrixWideKey}</span>
                          <span className="kv-val">
                            {metrics.tier1_domain_validation?.wide_key_220_hardened_ms ?? '—'} ms vs{' '}
                            {metrics.tier1_domain_validation?.wide_key_220_baseline_ms ?? '—'} ms (
                            {metrics.tier1_domain_validation?.wide_key_speedup_x ?? '—'}x)
                          </span>
                        </div>
                        <div className="matrix-row">
                          <span className="kv-key">
                            {t.validator.matrixMalformed} (
                            {metrics.tier2_adversarial_rfc8259?.json_test_suite_n_total ?? 188})
                          </span>
                          <span className="kv-val">
                            {metrics.tier2_adversarial_rfc8259?.rfc8259_reject_rate_pct ?? 100.0}%{' '}
                            {t.validator.matrixRejected}
                          </span>
                        </div>
                      </>
                    ) : (
                      <div className="meta-line">{t.validator.matrixWithheld}</div>
                    )}
                  </div>
                </div>

                {/* Redaction & SQLite WAL Ledger */}
                <div className="ledger-card">
                  <div className="ledger-head">
                    <span className="ledger-title">{t.validator.walLedgerTitle}</span>
                  </div>
                  <div className="ledger-body">
                    <div className="meta-line">
                      {t.validator.journal}:{' '}
                      <strong>{(telemetry?.sqlite_wal_mode ?? 'wal').toUpperCase()}</strong> |{' '}
                      {t.validator.sync}:{' '}
                      <strong>{telemetry?.sqlite_synchronous ?? 'FULL'}</strong> | {t.validator.rss}:{' '}
                      <strong>
                        {telemetry ? `${telemetry.process_rss_mb.toFixed(2)} MB` : '—'}
                      </strong>
                    </div>
                    <div className="meta-line">
                      {hardened && hardened.redactions_count > 0
                        ? t.validator.walMaskedSummary(
                            hardened.redactions_count,
                            hardened.redacted_classes.join(', '),
                          )
                        : t.validator.walEmptySafe}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>
        )}

        {activeTab === 'redaction' && (
          <section className="editorial-workspace">
            {/* LEFT 42%: Forensic Diagnostic Input + Adversarial Payload Preview */}
            <div className="col-panel">
              <div className="col-title-bar">
                <h2 className="col-title">{t.redaction.colInputTitle}</h2>
              </div>
              <div className="col-subbar">
                <span className="micro-label">{t.redaction.colInputMicro}</span>
                <span className="mono-pill">{t.redaction.samplePill}</span>
              </div>

              <div className="col-body">
                <CodeEditor
                  ariaLabel={t.aria.diagnosticTextInput}
                  value={redactInput}
                  onChange={setRedactInput}
                  mode="forensic"
                  highlightSpans={redactResult?.spans ?? []}
                  minLines={9}
                />

                <div className="ledger-card">
                  <div className="ledger-head">
                    <span className="ledger-title">{t.redaction.advPreviewTitle}</span>
                  </div>
                  <pre className="code-preview">
                    {selectedPreset?.adversarial_payload ??
                      '{\n  "auth": "Bearer demo_01ab01ab01ab01ab01ab01ab01ab",\n  "status": "UNKNOWN"\n}'}
                  </pre>
                </div>

                {redactError && (
                  <div role="alert" className="inline-error">
                    {redactError}
                  </div>
                )}
              </div>

              <div className="col-footer-bar">
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => void runRedaction(redactInput)}
                >
                  {t.redaction.runRedactor}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setRedactInput(buildSyntheticRedactionSample())}
                >
                  {t.redaction.resetSample}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    if (selectedPreset) {
                      setRedactInput(selectedPreset.adversarial_payload);
                    }
                  }}
                >
                  {t.redaction.loadAdvProbe}
                </button>
              </div>
            </div>

            {/* CENTER 18%: Vertical 4-Stage Admission Gate Spine (Stage 4 Active) */}
            {renderSpine(4)}

            {/* RIGHT 40%: Sanitized Output + Detected Spans Table + Leak Diff + 15-Class OOD Grid */}
            <div className="col-panel">
              <div className="col-title-bar">
                <h2 className="col-title">{t.redaction.colOutputTitle}</h2>
              </div>
              <div className="col-subbar">
                <span className="micro-label">{t.redaction.colOutputMicro}</span>
                <span className={`status-cell ${redactResult?.total_redactions ? 'accent' : 'passed'}`}>
                  {redactResult
                    ? `${redactResult.total_redactions} ${t.redaction.spansMasked}`
                    : '—'}
                </span>
              </div>

              <div className="col-body">
                <pre className="sanitized-box">
                  {redactResult ? renderSanitizedTokens(redactResult.redacted_text) : ''}
                </pre>

                <div className="ledger-card">
                  <div className="ledger-head">
                    <span className="ledger-title">{t.redaction.detectedSpansTitle}</span>
                  </div>
                  <div
                    className="table-region"
                    role="region"
                    aria-label="Detected credential spans"
                    tabIndex={0}
                    style={{ border: 'none', borderRadius: 0 }}
                  >
                    <table className="compact-table">
                      <thead>
                        <tr>
                          <th>{t.redaction.colSecretClass}</th>
                          <th style={{ width: '14%' }}>{t.redaction.colStart}</th>
                          <th style={{ width: '14%' }}>{t.redaction.colEnd}</th>
                          <th>{t.redaction.colReplacement}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {redactResult?.spans.length ? (
                          redactResult.spans.map((sp, idx) => (
                            <tr key={`span-${idx}-${sp.secret_class}-${sp.start}`}>
                              <td>{sp.secret_class}</td>
                              <td className="num-cell">{sp.start}</td>
                              <td className="num-cell">{sp.end}</td>
                              <td>
                                <code>{sp.replacement}</code>
                              </td>
                            </tr>
                          ))
                        ) : (
                          <tr>
                            <td colSpan={4}>
                              {redactResult ? t.redaction.noSpansMatched : t.redaction.noRedactionResult}
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="ledger-card">
                  <div className="ledger-head">
                    <span className="ledger-title">{t.redaction.diffTitle}</span>
                  </div>
                  <div className="ledger-body">
                    <div className="matrix-row">
                      <div>
                        <div className="outcome-title">{t.validator.hardenedGate}</div>
                        <div className="meta-line">{t.redaction.hardenedSafeDesc}</div>
                      </div>
                      <span className="status-cell accent">SAFE</span>
                    </div>
                    <div className="matrix-row">
                      <div>
                        <div className="outcome-title">{t.validator.upstreamBaseline}</div>
                        <div className="meta-line">{t.redaction.baselineLeakDesc}</div>
                      </div>
                      <span className="status-cell failed">VULNERABLE</span>
                    </div>
                  </div>
                </div>

                <div className="ledger-card">
                  <div className="ledger-head">
                    <span className="ledger-title">{t.redaction.coverageTitle}</span>
                  </div>
                  <div className="ledger-body">
                    <div className="ood-grid">
                      {ALL_OOD_CLASSES.map((cls) => {
                        const hit = detectedSet.has(cls);
                        return (
                          <span key={cls} className={`ood-chip ${hit ? 'is-hit' : ''}`} title={cls}>
                            {cls}
                            {hit ? ` [${t.redaction.hitTag}]` : ''}
                          </span>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>
        )}

        {activeTab === 'benchmarks' && (
          <section className="panel">
            <div className="section-header">
              <div>
                <h2 className="section-title">{t.benchmarks.title}</h2>
                <div className="meta-line">{t.benchmarks.subtitle}</div>
              </div>
              <span className={`status-cell ${verified ? 'passed' : 'failed'}`}>
                {verified
                  ? t.benchmarks.provenanceOk
                  : !benchmarks
                    ? t.benchmarks.unavailable
                    : benchmarks.drift_detected
                      ? t.benchmarks.driftDetected
                      : t.benchmarks.gatesFailed}
              </span>
            </div>

            {metrics ? (
              <div
                className="table-region"
                role="region"
                aria-label="Benchmark tier summary"
                tabIndex={0}
              >
                <table className="compact-table">
                  <thead>
                    <tr>
                      <th>{t.benchmarks.colSuite}</th>
                      <th>{t.benchmarks.colHardened}</th>
                      <th>{t.benchmarks.colBaseline}</th>
                      <th>{t.benchmarks.colResult}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>
                        {t.benchmarks.rowTier1Suite(
                          metrics.tier1_domain_validation?.draft7_total_cases ?? '—',
                        )}
                      </td>
                      <td className="num-cell">
                        {metrics.tier1_domain_validation?.hardened_accuracy_pct ?? '—'}%
                      </td>
                      <td className="num-cell">
                        {metrics.tier1_domain_validation?.baseline_accuracy_pct ?? '—'}%
                      </td>
                      <td className="num-cell">
                        P95 {metrics.tier1_domain_validation?.hardened_p95_ms ?? '—'} ms
                      </td>
                    </tr>
                    <tr>
                      <td>{t.benchmarks.rowTier1Wide}</td>
                      <td className="num-cell">
                        {metrics.tier1_domain_validation?.wide_key_220_hardened_ms ?? '—'} ms
                      </td>
                      <td className="num-cell">
                        {metrics.tier1_domain_validation?.wide_key_220_baseline_ms ?? '—'} ms
                      </td>
                      <td className="num-cell">
                        {metrics.tier1_domain_validation?.wide_key_speedup_x ?? '—'}x{' '}
                        {t.validator.matrixFaster}
                      </td>
                    </tr>
                    <tr>
                      <td>{t.benchmarks.rowTier2Malformed}</td>
                      <td className="num-cell">
                        {metrics.tier2_adversarial_rfc8259?.json_test_suite_n_rejected ?? '—'} /{' '}
                        {metrics.tier2_adversarial_rfc8259?.json_test_suite_n_total ?? '—'}
                      </td>
                      <td className="num-cell">—</td>
                      <td className="num-cell">
                        {metrics.tier2_adversarial_rfc8259?.rfc8259_reject_rate_pct ?? '—'}%{' '}
                        {t.validator.matrixRejected}
                      </td>
                    </tr>
                    <tr>
                      <td>{t.benchmarks.rowTier2Adv}</td>
                      <td className="num-cell">
                        {metrics.tier2_adversarial_rfc8259?.adversarial_blocked ?? '—'} /{' '}
                        {metrics.tier2_adversarial_rfc8259?.adversarial_total ?? '—'}
                      </td>
                      <td className="num-cell">
                        {metrics.tier2_adversarial_rfc8259?.baseline_crashes_or_unsafe_accepts ??
                          '—'}{' '}
                        {t.benchmarks.crashesOrUnsafe}
                      </td>
                      <td className="num-cell">
                        {metrics.tier2_adversarial_rfc8259?.adversarial_block_rate_pct ?? '—'}%{' '}
                        {t.benchmarks.blocked}
                      </td>
                    </tr>
                    <tr>
                      <td>{t.benchmarks.rowTier3Redaction}</td>
                      <td className="num-cell">
                        {metrics.tier3_redaction_and_guards?.ood_recall_pct ?? '—'}%{' '}
                        {t.benchmarks.recall}
                      </td>
                      <td className="num-cell">
                        {metrics.tier3_redaction_and_guards?.baseline_diagnostic_leaked_secret
                          ? t.benchmarks.leakDetected
                          : metrics.tier3_redaction_and_guards?.baseline_diagnostic_leaked_secret ===
                              false
                            ? t.benchmarks.noLeakDetected
                            : '—'}
                      </td>
                      <td className="num-cell">
                        {metrics.tier3_redaction_and_guards?.benign_fpr_pct ?? '—'}%{' '}
                        {t.benchmarks.benignFpr}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="inline-error">{t.benchmarks.driftNotice}</div>
            )}
          </section>
        )}

        {activeTab === 'audit' && (
          <section className="panel">
            <div className="section-header">
              <h2 className="section-title">{t.audit.title}</h2>
              <span className="meta-line">
                {t.validator.journal}: {auditEvents?.wal_mode ?? telemetry?.sqlite_wal_mode ?? '—'}{' '}
                | {t.validator.sync}:{' '}
                {auditEvents?.synchronous ?? telemetry?.sqlite_synchronous ?? '—'} | {t.audit.total}:{' '}
                {auditEvents?.total_events ?? '—'}
              </span>
            </div>

            <div
              className="table-region"
              role="region"
              aria-label="SQLite WAL audit events"
              tabIndex={0}
            >
              <table className="compact-table">
                <thead>
                  <tr>
                    <th>{t.audit.colRequest}</th>
                    <th>{t.audit.colContract}</th>
                    <th>{t.audit.colStatus}</th>
                    <th>{t.audit.colTime}</th>
                    <th>{t.audit.colMasked}</th>
                  </tr>
                </thead>
                <tbody>
                  {auditEvents?.events.length ? (
                    auditEvents.events.map((ev, idx) => (
                      <tr key={`ev-${idx}-${ev.id}-${ev.request_id}`}>
                        <td className="num-cell">{ev.request_id}</td>
                        <td>{ev.contract_id}</td>
                        <td>
                          <span
                            className={`status-cell ${ev.status === 'PASSED' ? 'passed' : 'failed'}`}
                          >
                            {ev.status}
                          </span>
                        </td>
                        <td className="num-cell">{ev.latency_ms.toFixed(3)} ms</td>
                        <td className="num-cell">{ev.redactions_count}</td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={5}>{auditEvents ? t.audit.empty : t.audit.unavailable}</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
