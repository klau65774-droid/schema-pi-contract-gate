import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

interface OpenApiDocument {
  paths: Record<string, Record<string, unknown>>;
  components?: {
    schemas?: Record<string, { properties?: Record<string, unknown> }>;
  };
}

describe('OpenAPI contract parity', () => {
  const openapiPath = resolve(process.cwd(), '../backend/docs/openapi.json');
  const spec = JSON.parse(readFileSync(openapiPath, 'utf-8')) as OpenApiDocument;

  it('exposes all 8 documented endpoints', () => {
    const expectedPaths = [
      '/health',
      '/api/system/telemetry',
      '/api/contracts',
      '/api/validate',
      '/api/validate/batch',
      '/api/redact',
      '/api/benchmarks/latest',
      '/api/audit/events',
    ];
    expect(Object.keys(spec.paths).sort()).toEqual(expectedPaths.sort());
  });

  it('defines matching request/response fields used by frontend types', () => {
    const schemas = spec.components?.schemas ?? {};
    expect(schemas.ValidateRequest?.properties).toHaveProperty('contract_schema');
    expect(schemas.ValidateRequest?.properties).toHaveProperty('payload_text');
    expect(schemas.ValidateResponse?.properties).toHaveProperty('rfc8259_admitted');
    expect(schemas.ValidateResponse?.properties).toHaveProperty('pickle_blocked');
    expect(schemas.TelemetryResponse?.properties).toHaveProperty('thermal_state');
    expect(schemas.TelemetryResponse?.properties).toHaveProperty('ram_cap_mb');
    expect(schemas.BenchmarksLatestResponse?.properties).toHaveProperty('provenance_verified');
  });
});
