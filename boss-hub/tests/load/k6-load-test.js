import http from 'k6/http';
import { check, sleep } from 'k6';

// Boss Hub Load Testing Script
// Usage: k6 run k6-load-test.js

export const options = {
  stages: [
    { duration: '30s', target: 10 },   // Ramp up to 10 users
    { duration: '1m', target: 10 },    // Stay at 10 users
    { duration: '30s', target: 50 },   // Ramp up to 50 users
    { duration: '1m', target: 50 },    // Stay at 50 users
    { duration: '30s', target: 0 },    // Ramp down
  ],
  thresholds: {
    http_req_duration: ['p(95)<2000'], // 95% of requests under 2s
    http_req_failed: ['rate<0.1'],     // Less than 10% errors
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';

export default function () {
  // Health check (lightweight, no auth)
  const healthRes = http.get(`${BASE_URL}/health`);
  check(healthRes, {
    'health status is 200': (r) => r.status === 200,
    'health response fast': (r) => r.timings.duration < 500,
  });

  // Status endpoint
  const statusRes = http.get(`${BASE_URL}/status`);
  check(statusRes, {
    'status is 200': (r) => r.status === 200,
  });

  // Chat endpoint (with API key)
  const chatPayload = JSON.stringify({
    message: 'Hello from load test',
    conversation_id: 'load-test',
    context: {}
  });

  const chatRes = http.post(`${BASE_URL}/v1/chat`, chatPayload, {
    headers: {
      'Content-Type': 'application/json',
      'X-API-Key': __ENV.API_KEY || 'test-key',
    },
  });

  check(chatRes, {
    'chat status is 200 or 429': (r) => r.status === 200 || r.status === 429,
  });

  // Metrics endpoint
  const metricsRes = http.get(`${BASE_URL}/metrics`);
  check(metricsRes, {
    'metrics is 200': (r) => r.status === 200,
    'metrics has prometheus data': (r) => r.body.includes('# HELP'),
  });

  sleep(1);
}
