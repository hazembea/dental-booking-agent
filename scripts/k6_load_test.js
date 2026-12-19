/**
 * k6 load test for Dental Booking Agent
 * Free, open-source load testing.
 *
 * Usage:
 *   k6 run scripts/k6_load_test.js
 *
 * Targets the FastAPI admin dashboard health + dashboard endpoints.
 */

import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 10 },   // ramp up to 10 users
    { duration: '1m', target: 10 },    // stay at 10 users
    { duration: '30s', target: 30 },   // ramp up to 30 users
    { duration: '1m', target: 30 },    // stay at 30 users
    { duration: '30s', target: 0 },    // ramp down
  ],
  thresholds: {
    http_req_duration: ['p(95)<800'],   // 95% of requests under 800ms
    http_req_failed: ['rate<0.05'],     // error rate under 5%
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';

export default function () {
  // Health check
  let res = http.get(`${BASE_URL}/healthz`);
  check(res, {
    'healthz status is 200': (r) => r.status === 200,
    'healthz duration < 200ms': (r) => r.timings.duration < 200,
  });

  // Readiness check
  res = http.get(`${BASE_URL}/readyz`);
  check(res, {
    'readyz status is 200 or 503': (r) => r.status === 200 || r.status === 503,
  });

  // Dashboard page
  res = http.get(`${BASE_URL}/`);
  check(res, {
    'dashboard status is 200': (r) => r.status === 200,
    'dashboard contains Arabic title': (r) => r.body.includes('لوحة حجوزات العيادة'),
  });

  // Metrics endpoint
  res = http.get(`${BASE_URL}/metrics`);
  check(res, {
    'metrics status is 200': (r) => r.status === 200,
  });

  sleep(1);
}
