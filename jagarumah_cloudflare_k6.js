import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '10s', target: 5 },
    { duration: '20s', target: 10 },
    { duration: '10s', target: 0 },
  ],

  summaryTrendStats: [
    'avg',
    'min',
    'med',
    'max',
    'p(90)',
    'p(95)',
  ],
};

const BASE_URL = 'https://jagarumah.tifrombel2.workers.dev';

export default function () {
  const endpoints = [
    {
      name: 'dashboard_page',
      url: `${BASE_URL}/`,
    },
    {
      name: 'health_api',
      url: `${BASE_URL}/api/health`,
    },
    {
      name: 'dashboard_api',
      url: `${BASE_URL}/api/dashboard`,
    },
  ];

  for (const endpoint of endpoints) {
    const response = http.get(endpoint.url, {
      tags: { endpoint: endpoint.name },
      timeout: '30s',
    });

    check(response, {
      [`${endpoint.name}: status 200`]: (r) =>
        r.status === 200,
    });
  }

  sleep(1);
}
