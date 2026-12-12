import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Moon, ShieldCheck, Sun } from 'lucide-react';
import { useAnimatedNumber } from './hooks/useAnimatedNumber';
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

const TABS: readonly { key: TabKey; label: string }[] = [
  { key: 'validator', label: 'Validator' },
  { key: 'benchmarks', label: 'Benchmarks' },
  { key: 'redaction', label: 'Redaction' },
  { key: 'audit', label: 'Audit Log' },
];

function buildSyntheticRedactionSample(): string {
  const k1 = ['sk', 'proj', 'DemoPi4BConsoleKey9988776655'].join('-');
  const k2 = ['ghp', 'DemoPi4BToken1234567890AbCdEfGhIjKlMnOp'].join('_');
  const benign = 'uuid=550e8400-e29b-41d4-a716-446655440000 order=10049283741';
  return `Edge worker diagnostic: auth=${k1}; git=${k2}; ${benign}; note=Bearer documentation example`;
}

export function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('validator');
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    if (typeof document !== 'undefined' && document.documentElement.dataset.theme === 'dark') {
      return 'dark';
    }
    return 'light';
  });

  const [telemetry, setTelemetry] = useState<TelemetryResponse | null>(null);
  const [contracts, setContracts] = useState<ContractPreset[]>([]);
  const [selectedContractId, setSelectedContractId] = useState<string>('pi-telemetry-v1');
  const [mode, setMode] = useState<ValidationMode>('compare');
  const [payloadText, setPayloadText] = useState<string>('');
  const [schemaOpen, setSchemaOpen] = useState<boolean>(false);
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

  const updateGlider = useCallback(() => {
    const idx = TABS.findIndex((t) => t.key === activeTab);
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
  }, [updateGlider]);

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
        if (active) setValidationError('Contract presets are unavailable.');
      }
    }
    void bootstrap();
    return () => { active = false; };
  }, []);

  useLayoutEffect(() => {
    setValidationResult(null);
    setValidationError(null);
    setIsValidating(false);
    if (!payloadText.trim() || !selectedContractId) return;
    validateTimer.current = window.setTimeout(() => {
      void runValidation(selectedContractId, payloadText, mode);
    }, 260);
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
    }, 180);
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
    const currentIdx = TABS.findIndex((t) => t.key === activeTab);
    let nextIdx = currentIdx;
    if (e.key === 'ArrowRight') nextIdx = (currentIdx + 1) % TABS.length;
    else if (e.key === 'ArrowLeft') nextIdx = (currentIdx - 1 + TABS.length) % TABS.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = TABS.length - 1;
    else if (e.key === 'Escape') {
      setSchemaOpen(false);
      return;
    } else {
      return;
    }
    e.preventDefault();
    setActiveTab(TABS[nextIdx].key);
    tabRefs.current[nextIdx]?.focus();
  };

  const verified = benchmarks?.provenance_verified && !benchmarks.drift_detected &&
    benchmarks.ci_gates_passed === 10 && benchmarks.ci_gates_total === 10;
  const metrics = verified ? benchmarks.metrics : null;
  const p95Latency = metrics?.tier1_domain_validation?.hardened_p95_ms;
  const headroomMb = telemetry?.headroom_mb ?? 0;
  const thermalC = telemetry?.thermal_c ?? 0;
  const redactionRecall = metrics?.tier3_redaction_and_guards?.ood_recall_pct;

  const animP95 = useAnimatedNumber(p95Latency ?? 0);
  const animHeadroom = useAnimatedNumber(headroomMb);
  const animThermal = useAnimatedNumber(thermalC);
  const animRecall = useAnimatedNumber(redactionRecall ?? 0);

  const hardened = validationResult?.hardened;
  const hardenedPassed = hardened?.status === 'PASSED' && hardened.valid &&
    validationResult?.rfc8259_admitted && !validationResult.pickle_blocked;
  const baselineOutcome = validationResult?.baseline;
  const baselineIsHealthy =
    validationResult?.rfc8259_admitted && !validationResult.pickle_blocked &&
    (!hardened || hardenedPassed) && baselineOutcome != null && baselineOutcome.status === 'PASSED' && baselineOutcome.valid && !baselineOutcome.leaked_secrets;

  const baselineUnsafe = baselineOutcome?.leaked_secrets ||
    (baselineOutcome?.status === 'PASSED' && !baselineIsHealthy);
  const contractStatus = hardened?.status ?? baselineOutcome?.status;
  const contractPassed = hardened ? hardenedPassed : baselineIsHealthy;

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-inner">
          <div className="brand-group">
            <span className="brand-mark" aria-hidden="true">
              <ShieldCheck size={16} />
            </span>
            <h1 className="brand-title">Pi Schema Contract Gate</h1>
          </div>

          <div
            ref={tablistRef}
            className="segmented-control"
            role="tablist"
            aria-label="Console views"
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
            {TABS.map((tab, index) => (
              <button
                key={tab.key}
                ref={(el) => {
                  tabRefs.current[index] = el;
                }}
                type="button"
                role="tab"
                className="segment-tab"
                aria-selected={activeTab === tab.key}
                tabIndex={activeTab === tab.key ? 0 : -1}
                onClick={() => setActiveTab(tab.key)}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            className="theme-toggle"
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            onClick={toggleTheme}
          >
            {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
          </button>
        </div>
      </header>

      <main className="main-content">
        <section className="kpi-grid" aria-label="Runtime guardrails">
          <div className="kpi-card">
            <span className="kpi-label">P95 Latency</span>
            <span className="kpi-value">{p95Latency == null ? '—' : animP95.toFixed(3) + ' ms'}</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Pi 4B Headroom</span>
            <span className={`kpi-value ${!telemetry ? '' : telemetry.ram_within_cap ? 'is-pass' : 'is-fail'}`}>
              {telemetry ? Math.round(animHeadroom) + ' MB' : '—'}
            </span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Thermal Guard</span>
            <span
              className={`kpi-value ${
                !thermalC ? '' : telemetry?.thermal_state === 'TRIPPED'
                  ? 'is-fail'
                  : telemetry?.thermal_state === 'THROTTLED'
                    ? 'is-warn'
                    : 'is-pass'
              }`}
            >
              {thermalC ? animThermal.toFixed(1) + ' °C' : '—'}
            </span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Redaction Recall</span>
            <span className={'kpi-value ' + (redactionRecall == null ? '' : redactionRecall === 100 ? 'is-pass' : 'is-warn')}>
              {redactionRecall == null ? '—' : animRecall.toFixed(1) + '%'}
            </span>
          </div>
        </section>

        {activeTab === 'validator' && (
          <>
            <section className="pipeline-strip" aria-label="Validation pipeline">
              <div className="pipeline-step">
                <span className="pipeline-name">1. Pickle</span>
                <span className={`pipeline-state ${!validationResult ? '' : validationResult.pickle_blocked ? 'status-cell failed' : 'status-cell passed'}`}>
                  {!validationResult ? '—' : validationResult.pickle_blocked ? 'BLOCKED' : 'CLEAN'}
                </span>
              </div>
              <div className="pipeline-step">
                <span className="pipeline-name">2. RFC-8259</span>
                <span className={`pipeline-state ${!validationResult ? '' : validationResult.rfc8259_admitted ? 'status-cell passed' : 'status-cell failed'}`}>
                  {!validationResult ? '—' : validationResult.rfc8259_admitted ? 'ADMITTED' : 'REJECTED'}
                </span>
              </div>
              <div className="pipeline-step">
                <span className="pipeline-name">3. Contract</span>
                <span className={`pipeline-state ${!contractStatus ? '' : contractPassed ? 'status-cell passed' : 'status-cell failed'}`}>
                  {contractStatus === 'PASSED' && !contractPassed ? 'UNSAFE' : contractStatus ?? 'PENDING'}
                </span>
              </div>
              <div className="pipeline-step">
                <span className="pipeline-name">4. Redactor</span>
                <span className="pipeline-state">
                  {hardened ? hardened.redactions_count + ' masked' : '—'}
                </span>
              </div>
            </section>

            <section className="workspace-grid">
              <div className="panel">
                <div className="section-header">
                  <h2 className="section-title">Contract Input</h2>
                  <div className="toolbar-row">
                    <select
                      aria-label="Contract preset"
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
                      aria-label="Execution mode"
                      className="select-input"
                      value={mode}
                      onChange={(e) => setMode(e.target.value as ValidationMode)}
                    >
                      <option value="compare">Compare (Hardened vs Baseline)</option>
                      <option value="hardened">Hardened Only</option>
                      <option value="upstream_baseline">Upstream Baseline Only</option>
                    </select>
                  </div>
                </div>

                <textarea
                  aria-label="JSON payload input"
                  className="code-editor"
                  value={payloadText}
                  onChange={(e) => setPayloadText(e.target.value)}
                  spellCheck={false}
                />

                <div className="toolbar-row">
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => void runValidation(selectedContractId, payloadText, mode)}
                    disabled={isValidating || !payloadText.trim() || !selectedPreset}
                  >
                    {isValidating ? 'Validating...' : 'Validate Now'}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      if (selectedPreset) setPayloadText(selectedPreset.sample_payload);
                    }}
                  >
                    Healthy Sample
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      if (selectedPreset) setPayloadText(selectedPreset.adversarial_payload);
                    }}
                  >
                    Adversarial Probe
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    aria-expanded={schemaOpen}
                    onClick={() => setSchemaOpen((open) => !open)}
                  >
                    {schemaOpen ? 'Hide Schema' : 'Inspect Schema'}
                  </button>
                </div>

                <div className={`disclosure-panel ${schemaOpen ? 'is-open' : ''}`} inert={!schemaOpen}>
                  <div className="disclosure-inner">
                    <pre className="code-preview">
                      {selectedPreset ? JSON.stringify(selectedPreset.contract_schema, null, 2) : ''}
                    </pre>
                  </div>
                </div>

                {validationError && <div role="alert" className="inline-error">{validationError}</div>}
              </div>

              <div className="panel">
                <div className="section-header">
                  <h2 className="section-title">Verification Outcome</h2>
                  <span className="meta-line">
                    {validationResult ? `${validationResult.request_id} (${validationResult.thermal_state})` : 'Ready'}
                  </span>
                </div>

                <div className="compare-grid" aria-live="polite">
                  <div className="outcome-box">
                    <div className="outcome-head">
                      <span className="outcome-title">Hardened Gate</span>
                      <span
                        className={`status-cell ${
                          !hardened ? '' : hardenedPassed ? 'passed' : 'failed'
                        }`}
                      >
                        {hardened?.status === 'PASSED' && !hardenedPassed ? 'UNSAFE' : hardened?.status ?? 'IDLE'}
                      </span>
                    </div>
                    <div className="meta-line">
                      Latency: {validationResult?.hardened?.latency_ms.toFixed(3) ?? '0.000'} ms | Nodes:{' '}
                      {validationResult?.hardened?.nodes_visited ?? 0} | Depth:{' '}
                      {validationResult?.hardened?.max_depth_seen ?? 0}
                    </div>
                    <div className="meta-line">
                      Redacted secrets: {validationResult?.hardened?.redactions_count ?? 0}{' '}
                      {validationResult?.hardened?.redacted_classes.length
                        ? `(${validationResult.hardened.redacted_classes.join(', ')})`
                        : ''}
                    </div>
                    {validationResult?.hardened?.diagnostics.length ? (
                      <ul className="diagnostic-list">
                        {validationResult.hardened.diagnostics.map((diag, idx) => (
                          <li key={`h-diag-${idx}-${diag.code}`}>
                            <code>{diag.path}</code> [{diag.code}]: {diag.message}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <div className="meta-line">{hardenedPassed ? 'All contract rules satisfied.' : hardened ? 'Contract rejected.' : 'No hardened result.'}</div>
                    )}
                  </div>

                  <div className="outcome-box">
                    <div className="outcome-head">
                      <span className="outcome-title">Upstream Baseline</span>
                      <span className={`status-cell ${!baselineOutcome ? '' : baselineIsHealthy ? 'passed' : 'failed'}`}>
                        {baselineOutcome
                          ? baselineUnsafe
                            ? 'VULNERABLE'
                            : baselineOutcome.status
                          : 'SKIPPED'}
                      </span>
                    </div>
                    <div className="meta-line">
                      Latency: {baselineOutcome?.latency_ms.toFixed(3) ?? '0.000'} ms | Secret Leak:{' '}
                      {!baselineOutcome || baselineOutcome.status === 'SKIPPED' ? '—' : baselineOutcome.leaked_secrets ? 'Detected and masked' : 'No'}
                    </div>
                    {baselineOutcome?.diagnostics.length ? (
                      <ul className="diagnostic-list">
                        {baselineOutcome.diagnostics.map((msg, idx) => (
                          <li key={`b-diag-${idx}-${msg.slice(0, 16)}`}>{msg}</li>
                        ))}
                      </ul>
                    ) : (
                      <div className="meta-line">
                        {baselineOutcome ? 'No baseline diagnostics.' : 'Run compare mode to inspect upstream.'}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </section>
          </>
        )}

        {activeTab === 'benchmarks' && (
          <section className="panel">
            <div className="section-header">
              <h2 className="section-title">3-Tier Sealed External Blind Benchmarks</h2>
              <span className={`status-cell ${verified ? 'passed' : 'failed'}`}>
                {verified ? 'PROVENANCE VERIFIED (10/10 GATES)' : !benchmarks ? 'UNAVAILABLE' : benchmarks.drift_detected ? 'DRIFT DETECTED' : 'GATES FAILED'}
              </span>
            </div>

            {metrics && <div className="table-region" role="region" aria-label="Benchmark tier summary" tabIndex={0}>
              <table className="compact-table">
                <thead>
                  <tr>
                    <th>Suite / Metric</th>
                    <th>Hardened Gate</th>
                    <th>Upstream Baseline</th>
                    <th>Result</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Tier 1 · JSON-Schema-Test-Suite ({metrics.tier1_domain_validation?.draft7_total_cases ?? '—'} cases)</td>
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
                    <td>Tier 1 · Wide 220-Key O(1) Dispatch</td>
                    <td className="num-cell">
                      {metrics.tier1_domain_validation?.wide_key_220_hardened_ms ?? '—'} ms
                    </td>
                    <td className="num-cell">
                      {metrics.tier1_domain_validation?.wide_key_220_baseline_ms ?? '—'} ms
                    </td>
                    <td className="num-cell">
                      {metrics.tier1_domain_validation?.wide_key_speedup_x ?? '—'}x faster
                    </td>
                  </tr>
                  <tr>
                    <td>Tier 2 · Malformed JSON</td>
                    <td className="num-cell">
                      {metrics.tier2_adversarial_rfc8259?.json_test_suite_n_rejected ?? '—'} /{' '}
                      {metrics.tier2_adversarial_rfc8259?.json_test_suite_n_total ?? '—'}
                    </td>
                    <td className="num-cell">
                      —
                    </td>
                    <td className="num-cell">
                      {metrics.tier2_adversarial_rfc8259?.rfc8259_reject_rate_pct ?? '—'}% rejected
                    </td>
                  </tr>
                  <tr>
                    <td>Tier 2 · Adversarial probes</td>
                    <td className="num-cell">
                      {metrics.tier2_adversarial_rfc8259?.adversarial_blocked ?? '—'} /{' '}
                      {metrics.tier2_adversarial_rfc8259?.adversarial_total ?? '—'}
                    </td>
                    <td className="num-cell">
                      {metrics.tier2_adversarial_rfc8259?.baseline_crashes_or_unsafe_accepts ?? '—'} crashes or unsafe accepts
                    </td>
                    <td className="num-cell">
                      {metrics.tier2_adversarial_rfc8259?.adversarial_block_rate_pct ?? '—'}% blocked
                    </td>
                  </tr>
                  <tr>
                    <td>Tier 3 · 15-Class OOD Secret Redaction</td>
                    <td className="num-cell">
                      {metrics.tier3_redaction_and_guards?.ood_recall_pct ?? '—'}% recall
                    </td>
                    <td className="num-cell">
                      {metrics.tier3_redaction_and_guards?.baseline_diagnostic_leaked_secret
                        ? 'Leak detected'
                        : metrics.tier3_redaction_and_guards?.baseline_diagnostic_leaked_secret === false ? 'No leak detected' : '—'}
                    </td>
                    <td className="num-cell">
                      {metrics.tier3_redaction_and_guards?.benign_fpr_pct ?? '—'}% benign FPR
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>}
          </section>
        )}

        {activeTab === 'redaction' && (
          <section className="panel">
            <div className="section-header">
              <h2 className="section-title">15-Class OOD Credential Redactor</h2>
              <span className={'status-cell ' + (redactResult ? 'passed' : '')}>
                {redactResult ? redactResult.total_redactions + ' spans masked' : '—'}
              </span>
            </div>

            <textarea
              aria-label="Diagnostic text to redact"
              className="code-editor"
              value={redactInput}
              onChange={(e) => setRedactInput(e.target.value)}
              spellCheck={false}
            />

            <div className="toolbar-row">
              <button type="button" className="btn-primary" onClick={() => void runRedaction(redactInput)}>
                Run Redactor
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setRedactInput(buildSyntheticRedactionSample())}
              >
                Reset Synthetic Sample
              </button>
            </div>

            {redactError && <div role="alert" className="inline-error">{redactError}</div>}

            <pre className="code-preview">{redactResult?.redacted_text ?? ''}</pre>

            <div className="table-region" role="region" aria-label="Detected credential spans" tabIndex={0}>
              <table className="compact-table">
                <thead>
                  <tr>
                    <th>Secret Class</th>
                    <th>Start</th>
                    <th>End</th>
                    <th>Replacement</th>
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
                      <td colSpan={4}>{redactResult ? 'No credential spans matched.' : 'No redaction result.'}</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {activeTab === 'audit' && (
          <section className="panel">
            <div className="section-header">
              <h2 className="section-title">SQLite WAL (synchronous=FULL) Audit Trail</h2>
              <span className="meta-line">
                Journal: {auditEvents?.wal_mode ?? telemetry?.sqlite_wal_mode ?? '—'} | Sync:{' '}
                {auditEvents?.synchronous ?? telemetry?.sqlite_synchronous ?? '—'} | Total:{' '}
                {auditEvents?.total_events ?? '—'}
              </span>
            </div>

            <div className="table-region" role="region" aria-label="SQLite WAL audit events" tabIndex={0}>
              <table className="compact-table">
                <thead>
                  <tr>
                    <th>Request</th>
                    <th>Contract</th>
                    <th>Status</th>
                    <th>Time</th>
                    <th>Masked</th>
                  </tr>
                </thead>
                <tbody>
                  {auditEvents?.events.length ? (
                    auditEvents.events.map((ev, idx) => (
                      <tr key={`ev-${idx}-${ev.id}-${ev.request_id}`}>
                        <td>{ev.request_id}</td>
                        <td>{ev.contract_id}</td>
                        <td>
                          <span className={`status-cell ${ev.status === 'PASSED' ? 'passed' : 'failed'}`}>
                            {ev.status}
                          </span>
                        </td>
                        <td className="num-cell">{ev.latency_ms.toFixed(3)} ms</td>
                        <td className="num-cell">{ev.redactions_count}</td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={5}>{auditEvents ? 'No audit events recorded yet.' : 'Audit data unavailable.'}</td>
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
