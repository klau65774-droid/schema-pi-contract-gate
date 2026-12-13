import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App';

function mockApiResponses() {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes('/api/system/telemetry')) {
      return new Response(
        JSON.stringify({
          ram_cap_mb: 4096,
          process_rss_mb: 48.0,
          system_used_mb: 1200.0,
          system_total_mb: 4096.0,
          headroom_mb: 2896.0,
          ram_within_cap: true,
          thermal_c: 51.2,
          thermal_warn_c: 75.0,
          thermal_trip_c: 80.0,
          thermal_state: 'NOMINAL',
          sqlite_wal_mode: 'wal',
          sqlite_synchronous: 'FULL',
          upstream_baseline_verified: true,
          upstream_meta_sha256: 'abc123',
        }),
        { status: 200 },
      );
    }
    if (url.includes('/api/contracts')) {
      return new Response(
        JSON.stringify({
          contracts: [
            {
              id: 'pi-telemetry-v1',
              title: 'Pi 4B Edge Telemetry Envelope',
              description: 'Telemetry contract',
              format: 'json_schema',
              contract_schema: { type: 'object' },
              sample_payload: '{"device_id":"pi4b-edge-01"}',
              adversarial_payload: '{"device_id":"pi4b-edge-01","temp_c":NaN}',
            },
          ],
        }),
        { status: 200 },
      );
    }
    if (url.includes('/api/validate')) {
      return new Response(
        JSON.stringify({
          request_id: 'req_test_01',
          contract_id: 'pi-telemetry-v1',
          mode: 'compare',
          rfc8259_admitted: true,
          pickle_blocked: false,
          thermal_state: 'NOMINAL',
          hardened: {
            status: 'PASSED',
            valid: true,
            latency_ms: 0.14,
            nodes_visited: 4,
            max_depth_seen: 2,
            redactions_count: 0,
            redacted_classes: [],
            error_code: null,
            diagnostics: [],
            normalized_payload: { device_id: 'pi4b-edge-01' },
          },
          baseline: {
            status: 'FAILED',
            valid: false,
            latency_ms: 0.31,
            leaked_secrets: true,
            error_code: 'BASELINE_REJECTED',
            diagnostics: ['Wrong key leaked token'],
          },
        }),
        { status: 200 },
      );
    }
    if (url.includes('/api/benchmarks/latest')) {
      return new Response(
        JSON.stringify({
          provenance_verified: true,
          drift_detected: false,
          drifted_files: [],
          ci_gates_passed: 10,
          ci_gates_total: 10,
          metrics: {
            tier1_domain_validation: {
              draft7_total_cases: 707,
              hardened_accuracy_pct: 96.89,
              baseline_accuracy_pct: 46.68,
              hardened_p50_ms: 0.018,
              hardened_p95_ms: 0.049,
              hardened_p99_ms: 0.075,
              schemastore_cases: 24,
              schemastore_hardened_pass: 23,
              schemastore_baseline_pass: 18,
              wide_key_220_hardened_ms: 0.26,
              wide_key_220_baseline_ms: 72.72,
              wide_key_speedup_x: 275.89,
            },
            tier3_redaction_and_guards: {
              ood_recall_pct: 100.0,
              benign_fpr_pct: 0.0,
            },
          },
        }),
        { status: 200 },
      );
    }
    if (url.includes('/api/audit/events')) {
      return new Response(
        JSON.stringify({ wal_mode: 'wal', synchronous: 'FULL', total_events: 0, events: [] }),
        { status: 200 },
      );
    }
    if (url.includes('/api/redact')) {
      return new Response(
        JSON.stringify({
          redacted_text: 'Edge worker diagnostic: auth=[REDACTED:OPENAI_API_KEY]',
          total_redactions: 1,
          classes_detected: ['OPENAI_API_KEY'],
          spans: [
            {
              secret_class: 'OPENAI_API_KEY',
              start: 29,
              end: 65,
              length: 36,
              replacement: '[REDACTED:OPENAI_API_KEY]',
            },
          ],
        }),
        { status: 200 },
      );
    }
    return new Response('{}', { status: 404 });
  });
}

describe('Pi Schema Contract Gate App', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', mockApiResponses());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders 4 tabs without aria-controls and enforces No False Greens for vulnerable baseline', async () => {
    render(<App />);
    const tabs = screen.getAllByRole('tab');
    expect(tabs).toHaveLength(4);
    for (const tab of tabs) {
      expect(tab).not.toHaveAttribute('aria-controls');
    }

    await waitFor(() => {
      expect(screen.getByText('VULNERABLE')).toBeInTheDocument();
    });
    expect(screen.getAllByText('PASSED').length).toBeGreaterThanOrEqual(1);
  });

  it('supports keyboard tab switching and toggles theme cleanly', async () => {
    render(<App />);
    const firstTab = screen.getByRole('tab', { name: 'Validator' });
    fireEvent.keyDown(firstTab.parentElement!, { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: 'Benchmarks' })).toHaveAttribute('aria-selected', 'true');

    await waitFor(() => {
      expect(screen.getByText('PROVENANCE VERIFIED (10/10 GATES)')).toBeInTheDocument();
    });

    const themeBtn = screen.getByRole('button', { name: /Switch to/i });
    const initial = document.documentElement.dataset.theme;
    fireEvent.click(themeBtn);
    expect(document.documentElement.dataset.theme).not.toBe(initial);
  });
  it('clears pending and failed validations and ignores late responses', async () => {
    const mock = mockApiResponses();
    let finish: ((response: Response) => void) | undefined;
    let count = 0;
    vi.stubGlobal('fetch', vi.fn(async (url: RequestInfo | URL) => {
      if (url === '/api/validate') {
        count++;
        if (count === 2) return new Promise<Response>((resolve) => { finish = resolve; });
        if (count > 2) return new Response(JSON.stringify({ detail: 'Guard tripped' }), { status: 503 });
      }
      return mock(url);
    }));
    const { container } = render(<App />);
    await screen.findByText('VULNERABLE');
    expect(screen.getByText('VULNERABLE')).toHaveClass('failed');
    const input = screen.getByLabelText('JSON payload input');
    fireEvent.change(input, { target: { value: '[]' } });
    expect(container.querySelector('.compare-grid .passed')).toBeNull();
    expect(screen.queryByText('All contract rules satisfied.')).toBeNull();
    await waitFor(() => expect(finish).toBeDefined());
    fireEvent.change(input, { target: { value: '{}' } });
    await screen.findByRole('alert');
    finish!(await mock('/api/validate'));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Guard tripped'));
    fireEvent.change(input, { target: { value: '' } });
    expect(container.querySelector('.pipeline-strip .passed')).toBeNull();
    expect(screen.queryByText('VULNERABLE')).toBeNull();
    expect(screen.getByText('Validate Now')).toBeDisabled();
    expect(count).toBe(3);
  });

  it.each(['FAILED', 'CRASHED', 'SKIPPED', 'PASSED'])('never paints an unsafe %s baseline green', async (status) => {
    const mock = mockApiResponses();
    vi.stubGlobal('fetch', async (url: RequestInfo | URL) => {
      const response = await mock(url);
      if (url !== '/api/validate') return response;
      const body = await response.json();
      Object.assign(body.baseline, { status, valid: status === 'PASSED', leaked_secrets: false });
      Object.assign(body.hardened, { valid: false, status: 'FAILED' });
      return new Response(JSON.stringify(body));
    });
    const { container } = render(<App />);
    await screen.findByText('Contract rejected.');
    expect(container.querySelector('.compare-grid .passed')).toBeNull();
    expect(container.querySelector('.outcome-box:last-child .status-cell')).toHaveClass('failed');
    if (status === 'PASSED') expect(screen.getByText('VULNERABLE')).toBeVisible();
  });

  it('keeps the glider and all three labelled table regions keyboard accessible', async () => {
    const { container } = render(<App />);
    expect(container.querySelector('.tab-glider')).toHaveAttribute('aria-hidden', 'true');
    for (const [name, region] of [
      ['Benchmarks', 'Benchmark tier summary'],
      ['Redaction', 'Detected credential spans'],
      ['Audit Log', 'SQLite WAL audit events'],
    ]) {
      fireEvent.click(screen.getByRole('tab', { name }));
      const wrapper = await screen.findByRole('region', { name: region });
      expect(wrapper.tabIndex).toBe(0);
      expect(wrapper.querySelector('table')).toBeInTheDocument();
    }
  });

  it('withholds green metrics and stale numbers on source drift', async () => {
    const mock = mockApiResponses();
    vi.stubGlobal('fetch', async (url: RequestInfo | URL) => {
      const response = await mock(url);
      if (url !== '/api/benchmarks/latest') return response;
      const body = await response.json();
      body.drift_detected = true;
      return new Response(JSON.stringify(body));
    });
    const { container } = render(<App />);
    fireEvent.click(screen.getByRole('tab', { name: 'Benchmarks' }));
    expect(await screen.findByText('DRIFT DETECTED')).toHaveClass('failed');
    expect(screen.queryByText('96.89%')).toBeNull();
    expect(container.querySelector('.kpi-card:last-child .is-pass')).toBeNull();
  });

  it('switches UI chrome cleanly between English and Chinese via EN / 中文 toggle', async () => {
    localStorage.removeItem('pi-gate-lang');
    render(<App />);
    expect(screen.getByRole('tab', { name: 'Validator' })).toBeInTheDocument();
    const langBtn = screen.getByRole('button', { name: /Switch language/i });
    fireEvent.click(langBtn);

    expect(document.documentElement.lang).toBe('zh-CN');
    expect(screen.getByRole('tab', { name: '契约校验' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: '凭证脱敏' })).toBeInTheDocument();
    expect(screen.getByText('立即校验')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /切换语言/i }));
    expect(document.documentElement.lang).toBe('en');
    expect(screen.getByRole('tab', { name: 'Validator' })).toBeInTheDocument();
  });
});
