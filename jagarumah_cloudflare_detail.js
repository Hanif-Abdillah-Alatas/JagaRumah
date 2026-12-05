import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend } from 'k6/metrics';

const dashboardTime = new Trend('dashboard_page_duration');
const healthTime = new Trend('health_api_duration');
const apiTime = new Trend('dashboard_api_duration');

export const options = {
  stages: [
    { duration: '10s', target: 5 },
    { duration: '20s', target: 10 },
    { duration: '10s', target: 0 },
  ],
  summaryTrendStats: [
    'avg', 'min', 'med', 'max', 'p(90)', 'p(95)'
  ],
};

const BASE_URL = 'https://jagarumah.tifrombel2.workers.dev';

export default function () {
  let response;

  response = http.get(`${BASE_URL}/`);
  dashboardTime.add(response.timings.duration);
  check(response, {
    'Dashboard status 200': (r) => r.status === 200,
  });

  response = http.get(`${BASE_URL}/api/health`);
  healthTime.add(response.timings.duration);
  check(response, {
    'Health status 200': (r) => r.status === 200,
  });

  response = http.get(`${BASE_URL}/api/dashboard`);
  apiTime.add(response.timings.duration);
  check(response, {
    'Dashboard API status 200': (r) => r.status === 200,
  });

  sleep(1);
}
